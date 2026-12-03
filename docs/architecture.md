# KavuSalama architecture

## Components

| Component | Technology | Responsibility |
|---|---|---|
| Web app | Next.js 15 (App Router), React 19, TypeScript, Tailwind v4, Radix/shadcn-style UI, TanStack Query, React Hook Form + Zod, Recharts, Dexie | UI for farmers, officers, administrators; offline cache and outbox; PWA |
| API | FastAPI, SQLAlchemy 2, Alembic, Pydantic 2, psycopg 3, structlog | Auth, RBAC, batches, devices, telemetry ingestion, rules engine, alerts, reports |
| Database | PostgreSQL 16 (ECS container or Huawei Cloud RDS) | System of record |
| Monitor job | asyncio task inside the API (Postgres advisory lock) | Device-offline and stale-data checks every `KS_MONITOR_INTERVAL_SECONDS` |
| IoTDA adapter | `app/integrations/huawei_iotda` | Verifies IoTDA push signature, normalises `device.property/report` messages |
| Simulator | Python stdlib script | Labelled simulated telemetry through the device API |
| Firmware | ESP32 + Arduino (PlatformIO) | Sensing, flash buffering, HTTPS or IoTDA MQTT; LEDs/buzzer/OLED driven by `/telemetry/device-status` |
| Notification outbox | `notifications` table + `app/services/notifications.py` | Alert SMS through Huawei Cloud Message & SMS (or console in dev), retried, status shown on the alert |
| Insights model | `app/integrations/ai/drying_model.py` (in-process or Huawei ModelArts real-time service) | Equilibrium moisture of the store air and drying-time estimate; advisory only |
| Assistant (optional) | Huawei ModelArts Studio (MaaS), `app/services/assistant.py` | Plain-language explanation grounded on the batch's data; guardrailed; off by default |

The browser only talks to its own origin (`/api/v1/...`); Nginx (production) or the Next.js
rewrite (development) forwards `/api` to FastAPI. This keeps the session cookie first-party.

## Data model

```
users ─1:1─ farmer_profiles
users ─1:n─ grain_batches ─1:n─ measurements
                          ─1:n─ device_assignments ─n:1─ devices
                          ─1:n─ batch_shares (officer access)
                          ─1:n─ inspections
                          ─1:n─ alerts ─1:n─ alert_actions
crop_criteria (per crop, cited source, version, validated flag)
audit_logs, password_reset_tokens
```

Highlights (see `services/api/app/models`, migration `alembic/versions/*_0001_initial_schema.py`):

* UUID primary keys; foreign keys with explicit `ON DELETE` behaviour (batches `RESTRICT` on
  owner deletion; children `CASCADE`; actor references `SET NULL`).
* `measurements.event_id` is unique → idempotent ingestion and offline replay.
  Temperature, humidity and grain moisture are each nullable (a row needs at least one);
  physical bounds enforced by check constraints. `source` (DEVICE / IOTDA / MANUAL /
  SIMULATOR), `moisture_method` (calibrated_meter / device_probe / manual_entry / simulated),
  `quality_status` (VALID / SUSPECT / INVALID), `measured_at` vs `received_at`,
  `is_simulated`.
* Partial unique indexes: one *active* assignment per device and per batch
  (`unassigned_at IS NULL`); one *unresolved* alert per rule/batch(/device) (`dedup_key`).
* `crop_criteria` has ordering check constraints (`valid_min < max_storage < valid_max`).

## API (`/api/v1`, OpenAPI at `/api/docs`)

| Area | Endpoints |
|---|---|
| Auth | `POST /auth/register`, `POST /auth/login`, `POST /auth/logout`, `GET/PATCH /auth/me`, `POST /auth/change-password`, `POST /auth/forgot-password`, `POST /auth/reset-password` |
| Dashboard | `GET /dashboard` |
| Batches | `GET/POST /batches`, `GET/PATCH/DELETE /batches/{id}` (PATCH accepts `expected_updated_at` → 409 `edit_conflict`), `GET /batches/{id}/measurements`, `POST /batches/{id}/measurements/manual` (single value or 2–10 `samples` from a handheld meter), `GET /batches/{id}/insights`, `POST /batches/{id}/assistant`, `POST /batches/{id}/shares`, `DELETE /batches/{id}/shares/{officer_id}`, `GET/POST /batches/{id}/inspections` |
| Alerts | `GET /alerts`, `GET /alerts/{id}`, `PATCH /alerts/{id}/acknowledge`, `PATCH /alerts/{id}/resolve`, `POST /alerts/{id}/actions` |
| Devices | `GET/POST /devices`, `GET/PATCH /devices/{id}`, `POST /devices/{id}/assign`, `POST /devices/{id}/credentials`, `GET /devices/{id}/measurements`, `GET /devices/{id}/indicator` |
| Notifications | `GET /notifications/channels` |
| Reports | `GET /reports/batches/{id}`, `GET /reports/batches/{id}/export` (CSV) |
| Telemetry | `POST /telemetry/measurements`, `GET /telemetry/device-status` (both `X-Device-Key`), `POST /integrations/huawei-iotda/push` (IoTDA token signature) |
| Admin | `GET/POST /admin/users`, `PATCH /admin/users/{id}`, `POST /admin/users/{id}/reset-token`, `GET /crop-criteria`, `PATCH /admin/crop-criteria/{id}`, `GET /admin/audit-logs`, `POST /admin/monitor/run` |
| Ops | `GET /health`, `GET /health/ready`, `GET /ai/status` |

Errors are always `{"error": {"code", "message", "details?"}}`. Records belonging to someone
else return **404** (not 403) so their existence is not revealed.

## Roles and authorization

Enforced in `app/repositories/access.py` and route dependencies (never only in the UI):

| | Farmer | Officer | Admin |
|---|---|---|---|
| Batches | own: create/edit/close/delete-if-empty | read batches **shared with them** | all |
| Measurements | own batches; manual entry | read (shared) | all |
| Alerts | own: acknowledge / resolve / notes | read + notes (shared) | all |
| Inspections | read | create (shared) | create |
| Devices | view own, pair own device ↔ own batch | – | register, credentials, assign, edit |
| Users, criteria, audit log | – | – | ✓ |

## Telemetry ingestion pipeline

`app/services/telemetry.py` – one path for device, IoTDA, simulator and manual readings:

1. Authenticate (device key hash lookup / IoTDA signature / user session + CSRF).
2. Validate device (active; simulator allowed?) and payload (`TelemetryIn`: bounds, timezone-aware time, at least one value).
3. Record heartbeat (`last_seen_at`, battery, RSSI, firmware) – even if the reading is then rejected.
4. Duplicate `event_id` → `200 duplicate` (same source) or `409 event_id_conflict`.
5. Verify the **active** device→batch assignment; reject readings older than the assignment.
6. Reject future timestamps (beyond clock-skew tolerance) and >90-day-old backfill; closed batches → 409.
7. Quality assessment against crop criteria (implausible values stored as `SUSPECT`).
8. Store; evaluate rules; raise/update/clear alerts; commit.

Out-of-order readings (offline backfill) never override a newer moisture evaluation.

## Rules engine (`app/rules/engine.py`)

Pure functions, versioned (`RULE_VERSION`), returning `RuleResult(status, severity,
triggering_condition, title{sw,en}, explanation{sw,en}, recommended_action{sw,en},
rule_version)`.

| Rule | Condition | Outcome |
|---|---|---|
| `MOISTURE_INVALID` | moisture outside plausible meter range | remeasure; check calibration |
| `MOISTURE_ABOVE_CRITERION` | moisture > crop criterion | continue drying and remeasure |
| `MOISTURE_UNEVEN` | handheld-meter samples spread more than `moisture_sample_spread_pct` (default 2.0 points), or the mean meets the criterion while a sample does not | turn and mix, dry the wettest part, re-sample |
| `MOISTURE_CRITERION_MET` (no alert) | moisture ≤ criterion | "criterion met — other storage requirements still need checking"; never "safe" |
| `HUMIDITY_PROLONGED` | RH continuously above threshold for ≥ N h (gaps > 90 min break continuity; only VALID readings) | ventilation / remeasure |
| `TEMPERATURE_ABOVE_CRITERION` | optional, only if configured | inspect store |
| `SENSOR_READING_INVALID` | implausible temperature/RH | check sensor |
| `DATA_STALE` (monitor) | no measurement for `stale_after_minutes` | check device / record manually |
| `DEVICE_OFFLINE` (monitor) | no contact for `KS_DEVICE_OFFLINE_MINUTES` | check power/network |

Alerts are deduplicated per rule and batch; repeats increase `occurrence_count`. When the
condition disappears, `condition_cleared_at` is set but a person still resolves the alert.
Batch status is **never** changed automatically.

Dashboard status (`overall_batch_status`, most conservative first): device offline →
inspection required → continue drying → measurement unavailable → *criterion met, proceed
with further checks*.

## Device feedback (LEDs, buzzer, OLED)

`app/services/indicator.py` turns the device's batch state into what the node shows: **red**
(an open critical alert; the buzzer sounds until someone acknowledges it), **yellow**
(warnings, or acknowledged critical alerts whose condition persists), **green** (no active
condition), **off** (not assigned). Alerts whose condition has already cleared do not count.
The same object is shown in the app (Devices, Monitoring) as a live preview, so a farmer sees
exactly what the box in the store shows.

**When the cloud is unreachable** the node keeps warning on its own: the status response
carries `local_rules` (humidity limit and hours, optional temperature limit, the 90-minute gap
that restarts the count, criteria version), which the firmware stores in flash. Offline it
counts continuous hours above the humidity limit with its uptime clock (no NTP needed) and,
once reached, blinks the yellow LED, beeps once and shows e.g. `HEWA UNYEVU MWINGI` / `Fungua
hewa ghala`. The same logic is unit-tested on the host (`firmware/esp32/test`).

## Alert SMS (Huawei Cloud Message & SMS)

When a new alert at or above `KS_SMS_MIN_SEVERITY` is raised, one `notifications` row per
opted-in recipient (owner with a phone number and the SMS preference on) is written in the
same transaction (outbox pattern). After the response is sent, a background task delivers
pending rows through `batchSendSms` (WSSE `PasswordDigest = Base64(SHA256(nonce + created +
app_secret))`), retrying network errors up to 3 times; the monitor job picks up anything left
over. Simulator data does not trigger SMS unless `KS_SMS_INCLUDE_SIMULATED=true`. Phone numbers
are stored masked in the outbox. The alert detail page shows delivery status.

## Two-way SMS for basic phones

Farmers without a smartphone or mobile data text short commands; `app/services/sms_commands.py`
handles them and `app/api/v1/routes/sms.py` adapts each provider's webhook into one
`Inbound(provider, message_id, sender, text, received_at)`: Africa's Talking
(`/sms/inbound/africastalking`, the Tanzanian shortcode route), a generic signed webhook
(`/sms/inbound`) and Huawei uplink (`/sms/inbound/huawei`). Replies go out through
`KS_SMS_PROVIDER`: Africa's Talking sends the reply as one plain-text SMS from the shortcode;
Huawei uses a three-variable reply template. A shared shortcode's keyword
(`KS_SMS_INBOUND_KEYWORD`) is dropped when a command follows it.

| Command (sw / en) | Effect | Example reply |
|---|---|---|
| `KAVU <batch> <v1> [v2 …]` / `DRY` | stores the readings (mean of 2–10 samples) as a manual measurement through the normal ingestion path, so rules, alerts, the device LEDs and history stay consistent; with one active batch the code may be left out; decimal commas accepted | `MZ-1: unyevu 14.93% (wastani wa 3) uko juu ya kigezo 13.5%. Endelea kukausha, kisha pima tena.` |
| `HALI [batch]` / `STATUS` | latest moisture, time (EAT), status and open alerts of one or up to three active batches | `MZ-1: unyevu 13.2% (03/12 14:05) - Kigezo kimefikiwa` |
| `SAWA [batch]` / `OK`, `ACK` | acknowledges the farmer's open alerts (idempotent per SMS) | `Tahadhari 2 zimepokelewa (MZ-1). …` |
| `MSAADA` / `HELP`, anything else | list of commands | |

* The reply language follows the keyword; help follows the account's language. Replies are
  plain ASCII and split over the reply template's three variables on word boundaries.
  "Criterion met" replies always say it is not proof that grain is safe.
* **Identification** by the sender number on the account (`0712…`, `255712…`, `+255712…`
  are equivalent). Unknown numbers are logged and get **no** reply (no credit spent).
* **Security**: generic webhook requires `X-KS-Signature: sha256=HMAC(secret, "<ts>.<body>")`
  with a timestamp within 5 minutes; the Huawei adapter requires the secret as the
  callback `token`. Each number may send `KS_SMS_INBOUND_MAX_PER_HOUR` commands per hour.
  Replays of the same provider message id return the first reply and do nothing else.
* **Log** (`sms_messages`): direction, provider, message id, keyed hash and masked form of the
  number, command, outcome, reply and its delivery status (`PENDING`/`SENT`/`FAILED`, or
  `NOT_SENT` when no outbound provider is configured; the generic webhook also returns the
  reply so a gateway can deliver it itself).
* `GET /notifications/channels` reports `sms_commands.available` and the number, and
  Settings shows farmers the commands.

## Insights and assistant (Huawei ModelArts)

* **Insights** (`GET /batches/{id}/insights`): equilibrium moisture content of the store air
  (ASABE D245 modified Henderson, shelled corn) compared with the criterion ("this air will
  re-wet grain"), and a drying-time estimate fitted to the batch's own readings
  (`M(t) = Me + (M0 − Me)e^(−kt)`) with a confidence level. Runs in-process or on a ModelArts
  real-time service with the identical code (`ml/modelarts`); a failing service falls back to
  the local model and says so. Estimates never change statuses or alerts.
* **Assistant** (`POST /batches/{id}/assistant`): sends the batch's rule evaluation, latest
  readings, open alerts and insights to a ModelArts Studio model (OpenAI-compatible chat
  completions) with a system prompt that forbids safety/aflatoxin claims; answers containing
  such phrases are replaced by the rule-based explanation. Rate-limited per user; hidden
  in the UI unless configured.

## Offline-first web app

* **Service worker** (`public/sw.js`): precaches the shell; network-first for pages with
  cache fallback and an `/offline` page; cache-first for hashed static assets; `/api` is
  never cached by the service worker.
* **Read cache** (`lib/offline/cache.ts`): successful API reads are stored in IndexedDB keyed
  by `userId:path`; on network failure the last copy is shown with a banner stating when it
  was saved. Authorization errors are never hidden behind cached data.
* **Outbox** (`lib/offline/sync.ts`): offline batch creation and manual measurements are
  queued with client UUIDs that the API treats as idempotency keys. Sync triggers: reconnect,
  every 30 s while pending, app visible, after enqueue, manual "Send now". Outcomes: success →
  removed; network/5xx → exponential backoff; 401 → pause until sign-in; 409 → *conflict*
  (user retries or discards); other 4xx → *failed* with message. Measurements for an
  offline-created batch wait for that batch (`dependsOn`).
* **Prepared for offline** (`features/offline/prepare.ts`): right after sign-in the main
  screens are cached; three seconds later (and on every reconnect, at most every 30 min) the
  farmer's active batches (up to 10: detail, insights, inspections, measurements unless
  *Data Saver* is on), crop criteria and active alerts (up to 20) are fetched into the read
  cache and the batch pages are cached by the service worker together with their scripts.
* **Provisional advice offline** (`lib/rules/offline-engine.ts`): the app keeps
  `GET /rules/offline-pack` (message texts, crop names and current criteria, all owned by the
  server). An assessment or manual reading saved offline is evaluated on the phone with the
  same moisture, invalid-value and sample-spread rules, in integer hundredths with
  round-half-even to match Python `Decimal`. `shared/rules/moisture-vectors.json`, generated
  from the server engine (`python -m app.rules.offline_pack --write ../../shared/rules`), is
  checked by both pytest and vitest. Results are labelled *provisional*; alerts are only
  created by the server when the reading syncs.
* **Alert actions offline**: acknowledge, resolve and notes are queued with a
  `client_action_id` (unique, so a replay is a no-op) and `client_recorded_at` (kept when
  within 30 days back / 5 minutes ahead); a queued acknowledgement for an alert that was
  resolved meanwhile is dropped. The timeline marks actions "recorded offline".
* **Sliding sign-in**: the session cookie is renewed (same CSRF value, same original sign-in
  time) when it is older than `KS_SESSION_RENEW_AFTER_MINUTES`; it expires after
  `KS_ACCESS_TOKEN_MINUTES` (7 days) without use and after `KS_SESSION_ABSOLUTE_DAYS` (30) in
  any case. Logout-everywhere and password change still revoke at once (`token_version`).
* TanStack Query runs with `networkMode: "always"` because offline behaviour is handled by
  the app (the library default would pause requests offline).
* **No credentials stored**: the session JWT is an HttpOnly cookie; IndexedDB holds only the
  user's profile and data. Logout clears the user's cache.
* **Browser limitations**: iOS Safari may evict storage after ~7 days without use and has no
  Background Sync; Firefox has no Background Sync. The app syncs whenever it is open online.

## Security summary

Argon2id hashing (timing-equalised login), JWT (`sub`, role, token version) in HttpOnly
`SameSite=Lax` cookie (`Secure` enforced in production), double-submit CSRF on every
state-changing authenticated request (and logout), session revocation via `token_version`
(password change, role change, deactivation), per-IP rate limits on auth endpoints and
per-device limits on telemetry, device keys hashed (SHA-256 of 256-bit random keys, shown
once), IoTDA signature with timestamp window, strict Pydantic validation, safe error bodies,
security headers (Nginx + Next.js), CSV formula-injection protection, audit log for
administrative and security-relevant actions, production config validation that refuses
default secrets or insecure cookies.
