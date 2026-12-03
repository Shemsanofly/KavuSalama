# KavuSalama

**IoT-powered grain drying and storage monitoring for smallholder maize farmers in Tanzania.**
Team KingaTech (proposed) · Huawei Innovation Competition · Smart Agriculture, IoT & Cloud.

KavuSalama turns grain moisture, temperature and humidity measurements into clear,
bilingual (Kiswahili/English) recommendations: keep drying, remeasure, improve ventilation, or
proceed with the remaining storage checks.

**Highlights**

* **Moisture assessment** with a calibrated handheld meter (3–5 samples): mean, spread, and an
  *uneven drying* warning when samples disagree.
* **Device feedback**: the ESP32 node's green/yellow/red LEDs, buzzer and OLED show the same
  state as the app, decided in the cloud; acknowledging an alert silences the buzzer.
* **Huawei Cloud**: IoTDA device data forwarding, **Message & SMS** for critical alerts,
  **ModelArts** real-time service for drying insights (equilibrium moisture + time-to-dry
  estimate), **MindSpore** calibration script, and an optional **ModelArts Studio** assistant
  that explains a batch in plain Kiswahili/English.
* **Works with weak or no internet**:
  * the phone keeps the server's rule pack and gives *provisional* moisture advice offline
    (same results as the server, checked by shared test vectors), labelled as provisional
    until the reading syncs;
  * active batches, alerts and their pages are prepared in the background for offline use;
    alerts can be acknowledged or resolved offline (idempotent, with the phone's time);
  * the ESP32 node warns locally (LED, buzzer, OLED) on prolonged humidity even when the
    cloud is unreachable, using limits the server sent it;
  * a sign-in stays valid while the farmer returns at least once a week (30-day maximum);
  * **two-way SMS** for basic phones: `KAVU MZ-1 13.2 13.8`, `HALI`, `SAWA MZ-1`, `MSAADA`
    (English `DRY`, `STATUS`, `OK`, `HELP`) through an Africa's Talking shortcode or any
    aggregator on a signed webhook; replies via Africa's Talking or Huawei Cloud SMS.

> **Scope limitation.** KavuSalama compares measurements against configured criteria. It
> does **not** measure aflatoxins, does **not** certify that grain is safe, and does **not**
> prevent spoilage by itself. Meeting the moisture criterion is always reported as *one*
> criterion met, with the other storage checks still required.

---

## What is in this repository

| Area | Path | Status |
|---|---|---|
| Web app (Next.js 15 PWA, TypeScript, Tailwind v4, shadcn/ui-style components) | `apps/web` | Working, tested |
| API (FastAPI, SQLAlchemy 2, Alembic, PostgreSQL) | `services/api` | Working, tested |
| Rules engine (deterministic, bilingual, versioned) | `services/api/app/rules` | Working, unit-tested |
| Huawei IoTDA data-forwarding adapter | `services/api/app/integrations/huawei_iotda` | Implemented against the official docs and tested with the documented signature vector; **not yet verified against a live IoTDA instance** (needs credentials) |
| IoT simulator (scenarios, clearly labelled simulated data) | `simulator/` | Working |
| ESP32 firmware (PlatformIO; SHT31, OLED, LEDs, buzzer, flash queue; HTTPS or IoTDA MQTT) | `firmware/esp32` | Compiles for `esp32dev` (both transports); **not yet tested on hardware** |
| Docker / Compose / Nginx (+TLS), backups | `infrastructure/`, `docker-compose*.yml`, `scripts/` | Local stack verified; Huawei Cloud deployment **not yet performed** |
| Huawei Cloud Message & SMS (critical-alert SMS, outbox + retries) | `services/api/app/integrations/huawei_sms`, `app/services/notifications.py` | Implemented from the official docs, unit-tested (signing, retries, opt-in); **not yet sent through a real SMS application** (needs credentials) |
| Insights model (equilibrium moisture, drying estimate) + ModelArts package + MindSpore calibration | `services/api/app/integrations/ai/drying_model.py`, `ml/` | Built-in model tested; ModelArts package **not yet deployed**; MindSpore script **not run** (needs real data) |
| AI assistant (Huawei ModelArts Studio / MaaS, OpenAI-compatible) | `services/api/app/integrations/huawei_maas`, `app/services/assistant.py` | Optional, off by default; tested with a stub transport; **not yet called with a real API key** |
| Spoilage-risk prediction | `services/api/app/integrations/ai/provider.py` | Disabled: no validated model, no predictions generated |
| Docs | `docs/` | Architecture, Huawei Cloud, demo guide, AI roadmap |

## Architecture

```mermaid
flowchart LR
  ESP32[ESP32 node<br/>SHT31 · OLED · LEDs · buzzer] -- MQTT/TLS --> IoTDA[Huawei Cloud IoTDA]
  API -. device-status: LEDs/OLED .-> ESP32
  API -- alert SMS --> SMS[Huawei Cloud<br/>Message & SMS]
  API -- insights --> MA[Huawei ModelArts<br/>real-time service]
  API -. optional assistant .-> MAAS[ModelArts Studio<br/>MaaS]
  ESP32 -. HTTPS + device key .-> API
  SIM[Simulator<br/>simulated data] -- HTTPS + device key --> API
  IoTDA -- HTTP(S) push<br/>token signature --> API[FastAPI on ECS<br/>rules engine · alerts · monitor]
  API --- DB[(PostgreSQL<br/>ECS or RDS)]
  WEB[Next.js PWA<br/>IndexedDB cache + outbox] -- /api (same origin, cookie + CSRF) --> API
  Farmer & Officer & Admin --> WEB
```

Details: [`docs/architecture.md`](docs/architecture.md).

## Quick start (Docker)

Requirements: Docker with Compose v2.

```bash
docker compose up -d --build
```

```bash
KS_DEMO_PASSWORD='Choose-a-demo-pass1' ./scripts/demo.sh --live
```

Open <http://localhost:8080> and sign in as `demo-farmer@example.com` (or `demo-officer@…`,
`demo-admin@…`, `demo-farmer2@…`) with the password you chose. API docs (OpenAPI):
<http://localhost:8080/api/docs>. All demo accounts and data are fictional; simulated readings
are labelled **Majaribio / Simulated** everywhere.

## Local development (without Docker)

Requirements: Python 3.12+ with [uv](https://docs.astral.sh/uv/), Node 22 + pnpm 10,
PostgreSQL 16.

```bash
createdb kavusalama   # role/password as in services/api/.env.example
```

```bash
cd services/api && cp .env.example .env && uv venv .venv && uv pip install -r pyproject.toml --group dev
```

```bash
cd services/api && .venv/bin/alembic upgrade head && .venv/bin/uvicorn app.main:app --reload --port 8000
```

```bash
cd apps/web && pnpm install && pnpm dev
```

```bash
cd services/api && KS_DEMO_PASSWORD='Choose-a-demo-pass1' .venv/bin/python -m app.cli seed-demo --write-sim-config ../../simulator/.sim-devices.json
```

```bash
python3 simulator/kavusalama_sim.py --config simulator/.sim-devices.json --backfill-hours 36 --live --interval 30
```

The web app runs on <http://localhost:3000> and proxies `/api` to the API. The service worker
(offline support) is only registered in production builds (`pnpm build && pnpm start`).

Create a real administrator (prompts for the password):

```bash
cd services/api && .venv/bin/python -m app.cli create-admin --email admin@example.org --name "Admin"
```

## Tests

| Suite | Command | Result (this repository) |
|---|---|---|
| API: rules, auth, authorization, batches, devices, telemetry, duplicates, invalid values, alerts, offline idempotency and edit conflicts, IoTDA, monitor, reports, moisture assessment, device indicator, SMS outbox + Huawei signing, two-way SMS commands + Africa's Talking and Huawei adapters, sliding sign-in, insights model, assistant guardrails (PostgreSQL) | `cd services/api && .venv/bin/pytest` | 180 passed |
| Web unit/component: i18n parity, sync engine, cache fallback, forms, password show/hide + strength, two-step registration, status components, offline PATCH + edit conflict, offline rule engine vs shared server vectors | `cd apps/web && pnpm test` | 53 passed |
| End-to-end (Playwright, running stack): farmer login → create batch → simulated measurement → warning → dashboard → acknowledge; offline create → reconnect → sync → offline reload; cross-account denial; two-step registration with password show/hide, then phone login (desktop + mobile); multi-sample moisture assessment flags uneven drying; offline assessment with provisional advice → sync → alert; alert acknowledged offline → synced with the phone's time; never-opened batch page prepared in the background opens offline (desktop + mobile); SMS commands card | `cd apps/web && pnpm e2e` | 12 passed |
| Firmware logic (host, no board): local humidity/temperature warning rules | `g++ -std=c++17 -Isrc firmware/esp32/test/local_rules_test.cpp` | passed |
| Lint / types | `ruff check`, `pnpm lint`, `pnpm typecheck` | clean |

The API tests need a PostgreSQL database (default
`postgresql+psycopg://kavusalama:kavusalama_dev@localhost:5432/kavusalama_test`, override with
`KS_TEST_DATABASE_URL`); the schema is created from the Alembic migrations. For E2E, run the
stack with demo data and start the API with `KS_RATE_LIMIT_AUTH_PER_MINUTE=300` (the test
registers several users from one IP). Set `E2E_BASE_URL` (default `http://localhost:3000`)
and `E2E_ADMIN_PASSWORD` (default `Demo-kavu-2026`) as needed. CI runs all suites
(`.github/workflows/ci.yml`).

## Key design decisions

* **Honest outputs.** No status called "safe"; missing grain moisture is never invented;
  simulated, manual, periodic and continuous data are labelled differently; cached (offline)
  data shows when it was saved.
* **Configurable, cited criteria.** The maize storage criterion (13.5 %, EAS 2:2017) and the
  humidity rule (70 % RH for 12 h, project default) live in `crop_criteria` with their source
  and an *unvalidated* flag until an administrator confirms them. Value changes require a
  source and reset validation.
* **Security.** Argon2id passwords, JWT in HttpOnly SameSite cookies, double-submit CSRF on
  every state-changing request, backend authorization on every endpoint (row-level scoping),
  per-device hashed API keys, IoTDA token signature, rate limiting, audit log.
* **Offline-first.** Service-worker app shell (pages and their scripts); per-user IndexedDB
  cache prepared in the background; outbox with client-generated idempotency keys (batch
  `id`, measurement `event_id`, alert `client_action_id`), conflict handling, automatic and
  manual sync. Background Sync is not relied upon. Offline advice comes from the server's own
  rule pack (`GET /rules/offline-pack`) and is always labelled provisional; the server
  re-evaluates on sync and alone creates alerts.
* **Kiswahili first.** Default language for farmers; all UI text uses typed translation keys
  (TypeScript enforces identical keys in both languages).

## Documentation

* [`docs/architecture.md`](docs/architecture.md): components, data model, API, rules engine, offline design, security
* [`docs/huawei-cloud.md`](docs/huawei-cloud.md): ECS/RDS deployment, HTTPS, backups, IoTDA, Message & SMS, ModelArts, ModelArts Studio
* [`docs/demo-guide.md`](docs/demo-guide.md): step-by-step competition demonstration
* [`ml/README.md`](ml/README.md): insights model on ModelArts, MindSpore calibration, assistant
* [`docs/ai-roadmap.md`](docs/ai-roadmap.md): spoilage-risk prediction plan (disabled until validated)
* [`firmware/esp32/README.md`](firmware/esp32/README.md): hardware, calibration, transports

## Known limitations / requires configuration

* **Huawei Cloud**: deployment, IoTDA forwarding, SMS, ModelArts and ModelArts Studio are
  documented and implemented from the official docs but have not been run against real Huawei
  Cloud services (no credentials in this environment).
* **Inbound SMS in Tanzania**: Huawei Cloud's international SMS service does not offer
  inbound (uplink) messages, so the farmer's commands come through a local shortcode. An
  Africa's Talking adapter (inbound callback + replies from the same shortcode) and a generic
  signed webhook for other aggregators are included; see `docs/huawei-cloud.md` §8.2. The
  Africa's Talking and Huawei uplink adapters are built from the providers' documentation
  and tested with simulated requests only.
* **Password reset delivery**: reset tokens are logged in development; in production an
  administrator issues a one-time link (audit-logged). SMS is used for alerts only; email is
  shown as "not yet connected".
* **Insights are estimates** from a published physical model fitted to the batch's own
  readings; they have not been validated against field drying trials in Tanzania yet.
* **Grain moisture probe**: off by default; farmers record calibrated handheld-meter readings
  (Moisture assessment). The firmware reports probe moisture only after calibration.
* **Rate limiting** is in-process (single API instance); use Redis (Huawei DCS) when scaling out.
* **Criteria values** must be reviewed with local extension officers / TBS before operational use.
