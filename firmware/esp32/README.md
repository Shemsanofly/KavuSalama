# KavuSalama ESP32 firmware

PlatformIO project for the monitoring node described in the KavuSalama design document.

| Part | Pin(s) | Purpose |
|---|---|---|
| ESP32 DevKit (ESP32-WROOM-32) | – | Wi-Fi, TLS, scheduling, flash buffer |
| SHT31 (I²C, 0x44) | SDA GPIO21, SCL GPIO22 | Storage-air temperature and relative humidity (continuous) |
| 0.96" SSD1306 OLED (I²C, 0x3C) | shares GPIO21/22 | Status, latest T/RH, readings waiting, battery |
| Green / yellow / red LEDs (via resistors) | GPIO25 / 26 / 27 | Normal / attention or offline (blinking) / critical |
| Buzzer (via transistor) | GPIO32 | Beeps while a critical alert is open and not yet acknowledged |
| Battery voltage divider (optional) | GPIO35 (ADC) | Battery level on the OLED and in telemetry |
| Capacitive grain probe (optional) | GPIO34 (ADC) | Grain moisture, **only after calibration** (off by default) |

Grain moisture normally comes from a **calibrated handheld meter** (e.g. Kett PM650): the
farmer takes 3–5 samples and enters them in the app (*Pima unyevu* / Moisture assessment).
The SHT31 never estimates grain moisture.

## Build

```bash
cp include/config.example.h include/secrets.h   # fill in Wi-Fi, device code and credentials
```

```bash
pio run && pio run -t upload && pio device monitor
```

## Behaviour

* Temperature/RH every `KS_ENV_INTERVAL_S` (default 5 min). Grain moisture is sent only if
  `KS_MOISTURE_PROBE_ENABLED` and the reading lies inside the calibration table; otherwise
  the field is omitted (stored as NULL), never invented.
* No reading is sent before NTP time is valid (timestamps must be real).
* `event_id = <device code>-<persistent sequence>` (NVS), so ids stay unique across reboots and
  the backend de-duplicates resends.
* **Flash offline buffer**: readings that cannot be sent are appended to `/queue.bin` on
  LittleFS (up to `KS_QUEUE_MAX` = 2000 ≈ 7 days at 5-minute intervals; the oldest are dropped
  first when full). The read offset is kept in NVS, so the queue survives power loss, and is
  sent in order when the connection returns.
* **Device feedback driven by the cloud**: every `poll_interval_s` (server-controlled,
  default 60 s) the node calls `GET /api/v1/telemetry/device-status` with its device key. The
  API answers with the indicator colour, whether the buzzer should sound, and up to four
  21-character OLED lines in the owner's language. The colour comes from the same rules
  engine and open alerts the app shows, so the LEDs, the OLED and the app always agree.
  Acknowledging the alert in the app silences the buzzer at the next poll; resolving it (or
  the condition clearing) returns the LED to green/yellow.
* While the API is unreachable the yellow LED blinks and the OLED shows the number of queued
  readings.
* **Local warnings without the cloud.** The status response also carries `local_rules`
  (humidity limit and hours, optional maximum temperature, the 90-minute gap that restarts the
  count). They are saved in NVS, so they survive reboots; until the first successful poll the
  defaults `KS_LOCAL_RH_PCT` (70 %) and `KS_LOCAL_RH_HOURS` (12 h) from `config.h` apply.
  Offline, the node counts continuous hours above the limit with its uptime clock (no NTP
  needed). When the limit is reached it blinks the yellow LED fast, beeps once
  (`KS_LOCAL_BEEP`) and shows `HEWA UNYEVU MWINGI` / `Saa 12+ juu ya 70%` / `Fungua hewa ghala`
  (English if the owner uses English); a missing sensor shows `Kagua kihisio`. Once the cloud
  answers again, its decision takes over. Test the logic on a PC:
  `g++ -std=c++17 -Wall -Werror -Isrc test/local_rules_test.cpp -o /tmp/lr && /tmp/lr`.

## Transports

1. **Direct HTTPS** (`KS_TRANSPORT 1`): `POST /api/v1/telemetry/measurements` with the device
   key issued by an administrator (Devices → Register device; shown once).
2. **Huawei IoTDA** (`KS_TRANSPORT 2`): MQTT over TLS to the IoTDA device endpoint, publishing
   to `$oc/devices/{device_id}/sys/properties/report` with service `GrainMonitor`.
   Authentication follows the IoTDA documentation: `clientId = {device_id}_0_1_{YYYYMMDDHH}`,
   `username = device_id`, `password = HMAC-SHA256(key=YYYYMMDDHH, msg=secret)` (hex).
   Configure IoTDA data forwarding to the API as described in `docs/huawei-cloud.md`. The
   status poll (LEDs/OLED) still uses HTTPS with the device key.

## Calibration (only if you enable the probe)

Capacitive readings depend on grain variety, temperature, bulk density and probe geometry.
Collect paired readings (probe raw ADC vs. a calibrated reference meter) across the working
range (≈10–22 % for maize), fill `KS_MOISTURE_CAL_RAW/PCT`, and validate on fresh samples.

## Status

* **Compiles** with PlatformIO (`espressif32@6.9.0`, board `esp32dev`, Adafruit SSD1306
  2.5.13) for both transports (RAM ≈15 %, flash ≈78 %).
* **Not yet flashed or tested on hardware**, and not yet connected to a real IoTDA instance.
  Bring it up on a bench, verify sensor readings against a reference instrument, then field-test.
