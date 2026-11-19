# KavuSalama ESP32 firmware

PlatformIO project for the monitoring node.

| Part | Purpose |
|---|---|
| ESP32 DevKit (ESP32-WROOM-32) | Wi-Fi, TLS, scheduling |
| SHT31 (I²C, addr 0x44) | Storage temperature and relative humidity (continuous) |
| Capacitive grain probe on GPIO34 (optional) | Grain moisture, **only after calibration** |

## Build

```bash
cp include/config.example.h include/secrets.h   # fill in Wi-Fi, device code and credentials
pio run && pio run -t upload && pio device monitor
```

## Behaviour

* Temperature/RH every `KS_ENV_INTERVAL_S` (default 5 min); grain moisture every
  `KS_MOISTURE_EVERY_N` samples **only if** `KS_MOISTURE_PROBE_ENABLED` and the reading lies
  inside the calibration table. Otherwise `grain_moisture_pct` is omitted (stored as NULL);
  the backend never invents a value. Farmers can always enter calibrated-meter readings
  manually in the web app.
* No reading is sent before NTP time is valid (timestamps must be real).
* `event_id = <device code>-<persistent sequence>`; the sequence is stored in NVS so ids stay
  unique across reboots, and the backend de-duplicates resends.
* Readings are buffered (96 in RAM ≈ 8 h) during outages and resent in order.

## Transports

1. **Direct HTTPS** (`KS_TRANSPORT 1`): `POST /api/v1/telemetry/measurements` with the device
   key issued by an administrator (Devices → Register device; shown once).
2. **Huawei IoTDA** (`KS_TRANSPORT 2`): MQTT over TLS to the IoTDA device endpoint, publishing
   to `$oc/devices/{device_id}/sys/properties/report` with service `GrainMonitor`.
   Authentication follows the IoTDA documentation: `clientId = {device_id}_0_1_{YYYYMMDDHH}`,
   `username = device_id`, `password = HMAC-SHA256(key=YYYYMMDDHH, msg=secret)` (hex). The
   backend's HMAC/signature helpers are tested against the documented test vectors.
   Configure IoTDA data forwarding to the API as described in `docs/huawei-cloud.md`.

## Calibration (required before reporting grain moisture)

Capacitive readings depend on grain variety, temperature, bulk density and probe geometry.
Collect paired readings (probe raw ADC vs. a calibrated reference meter) across the working
range (≈10–22 % for maize), fill `KS_MOISTURE_CAL_RAW/PCT`, and validate on fresh samples.

## Status

* **Compiles** with PlatformIO (`espressif32@6.9.0`, board `esp32dev`) for both transports
  (HTTPS: RAM 16 %, flash 72 %; IoTDA MQTT: RAM 16 %, flash 71 %).
* **Not yet flashed or tested on hardware**, and not yet connected to a real IoTDA instance.
  Bring it up on a bench, verify sensor readings against a reference instrument, then field-test.
