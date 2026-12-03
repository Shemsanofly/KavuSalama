# Huawei Cloud deployment and IoTDA integration

> **Verification status.** Everything below is implemented and the Docker stack has been run
> locally, but **no Huawei Cloud resources have been provisioned or tested** from this
> repository (no credentials were available). Treat this as the deployment runbook; record
> the results of each step when you perform it.

## 1. Target topology

```
Internet ──HTTPS──> EIP ──> ECS (Ubuntu 24.04, Docker)
                              ├─ nginx  (TLS, :80/:443)
                              ├─ web    (Next.js)
                              ├─ api    (FastAPI, migrations on start)
                              ├─ db     (PostgreSQL 16)  ← or Huawei Cloud RDS for PostgreSQL
                              └─ backup (daily pg_dump → ./backups → copy to OBS)
IoTDA ──HTTPS push (token signature)──> https://<domain>/api/v1/integrations/huawei-iotda/push
ESP32 ──MQTT/TLS──> IoTDA device endpoint
```

Choose a region close to Tanzania that offers ECS, RDS and IoTDA (e.g. *AF-Johannesburg*);
check service availability in the console.

## 2. ECS

1. Create a VPC + subnet, a security group allowing inbound **22** (your IP only), **80**,
   **443**; deny everything else. Create an ECS instance (2 vCPU / 4 GB is enough for the
   MVP) with an EIP.
2. Install Docker Engine + Compose plugin (Docker's official apt repository).
3. Point a DNS record (e.g. `kavusalama.example.org`) at the EIP.

## 3. Database

**Option A – bundled container** (simplest): set `POSTGRES_PASSWORD` in the shell / `.env`
used by Compose. Data lives in the `pgdata` volume.

**Option B – Huawei Cloud RDS for PostgreSQL 16** (recommended for production): create the
instance in the same VPC, a database `kavusalama` and user `kavusalama`; allow the ECS
security group; set in `services/api/.env.production`:

```
KS_DATABASE_URL=postgresql+psycopg://kavusalama:<password>@<rds-private-ip>:5432/kavusalama
```

and start Compose with `--scale db=0` (and set `PGHOST` for the backup service, or use RDS
automated backups instead).

## 4. Configuration and TLS

```bash
git clone <repo> /opt/kavusalama && cd /opt/kavusalama
```

```bash
cp services/api/.env.production.example services/api/.env.production   # then edit every <...>
```

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # KS_JWT_SECRET
```

Place the certificate chain and key at `infrastructure/certs/fullchain.pem` and
`infrastructure/certs/privkey.pem` (Huawei Cloud Certificate Manager (SCM) or Let's Encrypt).
The API refuses to start in production with the development JWT secret or without
`KS_COOKIE_SECURE=true`.

## 5. Start, migrate, bootstrap

```bash
export POSTGRES_PASSWORD='<strong password>'
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --build
```

Migrations run automatically when the API starts (`alembic upgrade head`; disable with
`KS_RUN_MIGRATIONS=false` and run manually with
`docker compose exec api alembic upgrade head`). Create the first administrator:

```bash
docker compose exec api python -m app.cli create-admin --email admin@example.org --name "Admin"
```

Health checks: `https://<domain>/health` (liveness) and
`https://<domain>/api/v1/health/ready` (database + schema version + integration flags).
Configure the same URLs in Huawei Cloud monitoring / ELB if used.

## 6. Logging and backups

* API logs are JSON (structlog) on stdout; Docker rotates them (`json-file`, 5×20 MB). Ship
  them to Huawei Cloud LTS with the ICAgent if required.
* The `backup` service writes `backups/kavusalama-<UTC>.dump` daily and keeps 14 days.
  Copy them off the instance, e.g. `obsutil cp backups obs://<bucket>/kavusalama/ -r -f`.
  Restore: `pg_restore -h <host> -U kavusalama -d kavusalama --clean <file>.dump`.
* Test a restore before the demonstration.

## 7. Huawei Cloud IoTDA

### 7.1 Product model

Create a product (protocol MQTT, data format JSON) with service **`GrainMonitor`**:

| Property | Type | Unit / range |
|---|---|---|
| `event_id` | string(100) | unique per reading (firmware: `<device>-<sequence>`) |
| `temperature_c` | decimal | °C, −40…85 |
| `relative_humidity_pct` | decimal | %, 0…100 |
| `grain_moisture_pct` | decimal | %, 0…100 (omit when not measured) |
| `moisture_source` | string | `device_probe` / `calibrated_meter` |
| `battery_pct` | int | 0…100 |
| `rssi_dbm` | int | −150…0 |
| `firmware_version` | string(40) | |

The service id is configurable with `KS_IOTDA_SERVICE_ID`.

### 7.2 Devices

Register each ESP32 in IoTDA (secret authentication). The IoTDA device id (usually
`<product_id>_<node_id>`) must be entered as **Huawei IoTDA device ID** when the
administrator registers the device in KavuSalama (Devices → Register device), and the device
must be paired with a batch. The firmware connects with (per IoTDA documentation):
`clientId = <device_id>_0_1_<YYYYMMDDHH>`, `username = <device_id>`,
`password = HMAC-SHA256(key = YYYYMMDDHH, message = secret)` and publishes to
`$oc/devices/<device_id>/sys/properties/report`. Take the MQTT host, port and CA certificate
from the IoTDA console (*Overview → Access Details*); they are not hard-coded.

### 7.3 Data forwarding to KavuSalama

1. IoTDA → *Rules → Data Forwarding*: create a rule with data source **Device property**,
   trigger **Device property reported** (resource `device.property`, event `report`).
2. Forwarding target **HTTP(S) push**: URL
   `https://<domain>/api/v1/integrations/huawei-iotda/push`; enable **token** authentication
   with a 16–32 character letters/digits token; upload the CA certificate that issued your
   server certificate (*Devices → Device Certificates → CA Certificates*) and select it.
3. Set the same token as `KS_IOTDA_PUSH_TOKEN` and `KS_IOTDA_ENABLED=true`; restart the API.

The API verifies the documented headers `timestamp`, `nonce`, `signature` where
`signature = sha256_hex(sorted(token, timestamp, nonce) concatenated)`, rejects timestamps
older than `KS_IOTDA_SIGNATURE_MAX_AGE_SECONDS`, then parses `notify_data.header.device_id`
and `notify_data.body.services[]` (event time format `yyyyMMdd'T'HHmmss'Z'`).

Response semantics: invalid signature → 401. Authentic messages that cannot be stored
(unknown device, no active batch assignment, invalid values) are answered **200** with
`{"outcome": "rejected", "reason": ...}` and logged, because IoTDA discards failed pushes
and blocklists a target after repeated failures. Duplicate pushes are idempotent (same
`event_id`, or `iotda-<device>-<event_time>` when the device sends none).

### 7.4 Verification checklist (to perform with real credentials)

- [ ] IoTDA push reaches `/push` (check API log `request path=/api/v1/integrations/huawei-iotda/push status=200`)
- [ ] Signature accepted (no `iotda_auth_failed` warnings)
- [ ] Measurement visible on the batch with source **Kifaa (Huawei IoTDA)**
- [ ] Duplicate push returns `duplicate`
- [ ] Unknown device returns `rejected/unknown_device`
- [ ] Device offline alert after `KS_DEVICE_OFFLINE_MINUTES` without data

Unconfirmed from public docs at implementation time (verify in the console): exact letter
case of the signature headers (the API matches them case-insensitively), whether IoTDA
performs any URL verification handshake for HTTP push, and the MQTT host/port of your
instance.

## 8. Huawei Cloud Message & SMS (alert SMS)

1. Console → **Message & SMS** → *SMS Applications*: create an application (gives the
   **access address**, **App Key**, **App Secret**).
2. Create an **SMS signature** and an **SMS template** for international/Tanzania delivery and
   get both approved. KavuSalama fills the template variables in this order:
   `[alert title (owner's language), batch code (or device code), recommended action]`, each
   cut to `KS_SMS_PARAM_MAX_LEN` characters. Example Kiswahili template:
   `KavuSalama: ${1} (kundi ${2}). ${3}`
3. Note the channel number (*sender*) and the template ID.
4. API settings (keep the secret in your secrets store, not in git):
   ```
   KS_SMS_PROVIDER=huawei
   KS_SMS_MIN_SEVERITY=CRITICAL
   KS_HUAWEI_SMS_URL=https://<access address>
   KS_HUAWEI_SMS_APP_KEY=...
   KS_HUAWEI_SMS_APP_SECRET=...
   KS_HUAWEI_SMS_SENDER=...
   KS_HUAWEI_SMS_TEMPLATE_ID=...
   KS_HUAWEI_SMS_STATUS_CALLBACK=   # optional
   ```
5. Farmers opt in under **Settings → Notifications** (a phone number is required).
6. Verify: raise a critical alert with a real (non-simulated) reading and check the alert
   page's *SMS* section (`SENT` with the provider message id, or `FAILED` with the error).

Use `KS_SMS_PROVIDER=console` in development: messages are written to the API log instead.

**Status:** request signing is implemented from the official documentation and unit-tested;
it has not been sent through a real Huawei SMS application (no credentials here).

### 8.1 Two-way SMS (farmer commands from basic phones)

Replies to commands such as `KAVU MZ-1 13.2 13.8` are sent with the same application, using
a second template with three text variables (the reply is split over them), e.g.
`KavuSalama: ${TXT_1}${TXT_2}${TXT_3}`:

```
KS_SMS_INBOUND_ENABLED=true
KS_SMS_INBOUND_SECRET=<random, 24+ characters>
KS_SMS_INBOUND_NUMBER=<the number or shortcode farmers text, shown in Settings>
KS_HUAWEI_SMS_REPLY_TEMPLATE_ID=<reply template>
```

**Receiving the farmer's SMS: important limitation.** Huawei Cloud documents inbound
("SMS reply receiving" / uplink) only for the Chinese-mainland SMS service; the international
SMS service (needed for Tanzanian numbers) lists no inbound support. For Tanzania, inbound
messages therefore have to come from a local SMS aggregator or operator shortcode that posts to
the generic signed webhook:

```
POST https://<host>/api/v1/sms/inbound
Content-Type: application/json
X-KS-Timestamp: <unix seconds>
X-KS-Signature: sha256=<hex HMAC-SHA256(KS_SMS_INBOUND_SECRET, "<timestamp>.<raw body>")>

{"id": "<gateway message id>", "from": "+2557…", "text": "KAVU MZ-1 13.2", "received_at": "<ISO 8601, optional>"}
```

The response contains `reply` too, for gateways that deliver replies themselves; otherwise
replies go out through Huawei Cloud SMS as above.

For Tanzania the ready-made option is **Africa's Talking** (section 8.2).

Where Huawei uplink is available, set the application's *Uplink SMS Destination* to
`https://<host>/api/v1/sms/inbound/huawei?token=<KS_SMS_INBOUND_SECRET>`. The adapter reads
the documented form fields `smsMsgId`, `from`, `to`, `body`, `createTime` and answers
`{"returnCode": 0, "returnCodeDesc": "Success"}`. **Status:** built from the documentation and
tested with simulated callbacks only; Huawei's optional AK/SK push signature is not verified
(the secret token in the URL protects the endpoint, so keep it out of shared logs).

### 8.2 Africa's Talking two-way shortcode (Tanzania)

Africa's Talking rents shared and dedicated two-way shortcodes in Tanzania (at the time of
writing: integration with Vodacom and Tigo free, Airtel about USD 2,000 for the first year;
confirm current prices with them). Use a standard two-way shortcode, not a premium
(on-demand subscription) one, which needs `linkId` replies that KavuSalama does not send.

1. In the Africa's Talking dashboard: create the app, request the shortcode (and keyword if
   it is shared), complete KYC.
2. *SMS → Callback URLs → Incoming Messages*:
   `https://<host>/api/v1/sms/inbound/africastalking?token=<KS_SMS_INBOUND_SECRET>`.
   Africa's Talking posts form fields `from`, `to`, `text`, `id`, `date`, `linkId`; it does
   not sign callbacks, so the secret token in the URL is what authenticates them (HTTPS
   only; keep the URL out of shared logs). Retries of the same `id` are ignored.
3. Configure the API so replies come from the same shortcode the farmer texted:
   ```
   KS_SMS_INBOUND_ENABLED=true
   KS_SMS_INBOUND_SECRET=<random, 24+ characters>
   KS_SMS_INBOUND_NUMBER=<shortcode, shown to farmers in Settings>
   KS_SMS_INBOUND_KEYWORD=<keyword of a shared shortcode, e.g. KAVUSALAMA; empty otherwise>
   KS_SMS_PROVIDER=africastalking        # also sends critical-alert SMS as plain text
   KS_AFRICASTALKING_USERNAME=<app username; "sandbox" in the sandbox>
   KS_AFRICASTALKING_API_KEY=<API key>
   KS_AFRICASTALKING_SENDER=<the shortcode>
   KS_AFRICASTALKING_SANDBOX=false
   ```
   With a shared shortcode farmers type the keyword first (`KAVUSALAMA KAVU MZ-1 13.2`); the
   keyword is dropped before the command. Africa's Talking notes that some operators treat
   text after a shortcode keyword as a subscription request, so send a test message through
   each operator and check that the whole text arrives (the API log records each command).
4. Try it in the Africa's Talking sandbox simulator first (`KS_AFRICASTALKING_SANDBOX=true`).

Outbound uses `POST /version1/messaging` (`apiKey` header; `username`, `to`, `message`, `from`)
and counts status codes 100/101/102 as accepted. **Status:** implemented from Africa's
Talking's documentation and examples and tested with simulated requests only; not yet run
against a live account.

## 9. ModelArts real-time service (batch insights)

Deploy the insights model package from `ml/modelarts` (steps in [`ml/README.md`](../ml/README.md)),
then set `KS_INSIGHTS_PROVIDER=modelarts`, `KS_MODELARTS_INSIGHTS_URL` and
`KS_MODELARTS_APP_CODE` (or `KS_MODELARTS_AUTH_TOKEN`). `GET /health/ready` reports
`insights: huawei_modelarts`, and the batch page shows the provider. If the service fails the
built-in model answers and is labelled *fallback*.

MindSpore calibration of drying speed (`ml/mindspore/train_drying_calibration.py`) runs in a
ModelArts notebook/training job on data exported with
`python -m app.cli export-training-data` (real, non-simulated data only).

## 10. ModelArts Studio (MaaS) assistant (optional)

1. ModelArts Studio console (**CN-Hong Kong** region) → *Real-time inference* → enable a
   preset model service (e.g. `deepseek-v4.1-flash-1017` or `glm-5.3`) and create an
   **API key**.
2. API settings:
   ```
   KS_ASSISTANT_PROVIDER=maas
   KS_MAAS_API_KEY=...
   KS_MAAS_MODEL=deepseek-v4.1-flash-1017
   # KS_MAAS_BASE_URL defaults to https://api-ap-southeast-1.modelarts-maas.com/openai/v1
   ```
3. The batch page shows the *AI assistant* card. Answers are labelled AI-generated; the rule
   evaluation remains authoritative.

Data sent to the model: batch code, crop, status, criterion, latest readings, rule
evaluation, open alert titles and insights. No names, phone numbers or e-mail addresses.

## 11. Spoilage-risk prediction

See [`ai-roadmap.md`](ai-roadmap.md). `KS_AI_ENABLED` stays `false` until a validated model
exists.
