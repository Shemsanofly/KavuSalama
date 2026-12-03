// Copy to include/secrets.h (git-ignored) and fill in. Never commit real credentials.
#pragma once

// ---- Wi-Fi --------------------------------------------------------------------------
#define KS_WIFI_SSID      "your-ssid"
#define KS_WIFI_PASSWORD  "your-wifi-password"

// ---- Device identity -----------------------------------------------------------------
#define KS_DEVICE_CODE    "KS-001"          // as registered in KavuSalama (Devices page)
#define KS_FIRMWARE       "0.2.0"
// Device key shown once when the administrator registers the device. Used for direct HTTPS
// telemetry and, in both transport modes, for fetching the LED/buzzer/OLED state.
#define KS_DEVICE_KEY     "ksd_..."

// ---- Transport for telemetry: choose ONE -----------------------------------------------
// 1 = direct HTTPS to the KavuSalama API (X-Device-Key)
// 2 = Huawei Cloud IoTDA over MQTT (TLS) -> IoTDA data forwarding -> KavuSalama API
#define KS_TRANSPORT      1

// KavuSalama API (direct HTTPS telemetry + device status)
#define KS_API_URL        "https://kavusalama.example.org/api/v1/telemetry/measurements"
#define KS_STATUS_URL     "https://kavusalama.example.org/api/v1/telemetry/device-status"
// PEM of the CA that signed the API's TLS certificate (e.g. ISRG Root X1 for Let's Encrypt).
#define KS_API_ROOT_CA    "-----BEGIN CERTIFICATE-----\n...\n-----END CERTIFICATE-----\n"

// Huawei IoTDA (values from the IoTDA console; host/port are instance specific)
#define KS_IOTDA_HOST       "xxxxxxxx.st1.iotda-device.af-south-1.myhuaweicloud.com"
#define KS_IOTDA_PORT       8883
#define KS_IOTDA_DEVICE_ID  "productId_nodeId"
#define KS_IOTDA_SECRET     "device-secret"
#define KS_IOTDA_SERVICE_ID "GrainMonitor"
#define KS_IOTDA_ROOT_CA    "-----BEGIN CERTIFICATE-----\n...\n-----END CERTIFICATE-----\n"

// ---- Pins (design document §5 wiring table) ----------------------------------------------
#define KS_PIN_SDA          21   // SHT31 + OLED (I2C data)
#define KS_PIN_SCL          22   // SHT31 + OLED (I2C clock)
#define KS_PIN_LED_GREEN    25   // normal operation
#define KS_PIN_LED_YELLOW   26   // attention / offline (blinking)
#define KS_PIN_LED_RED      27   // critical warning
#define KS_PIN_BUZZER       32   // via transistor driver
#define KS_OLED_ADDR        0x3C // 0.96" SSD1306 128x64
#define KS_SHT31_ADDR       0x44
// Battery voltage through a 100k/100k divider into an ADC1 pin; -1 disables battery reporting.
#define KS_BATTERY_ADC_PIN  35
#define KS_BATTERY_DIVIDER  2.0f
#define KS_BATTERY_EMPTY_MV 3300
#define KS_BATTERY_FULL_MV  4200

// ---- Timing ------------------------------------------------------------------------------
#define KS_ENV_INTERVAL_S   300   // temperature / humidity every 5 minutes
#define KS_STATUS_POLL_S    60    // default; the server may return its own poll interval
#define KS_BUZZER_REPEAT_S  30    // beep pattern repeats while an alert is unacknowledged

// ---- Offline buffer (flash, LittleFS) ----------------------------------------------------
#define KS_QUEUE_MAX        2000  // readings kept while offline (~7 days at 5-minute intervals)

// Local warnings while the cloud is unreachable. The cloud sends the batch's real limits
// (crop criteria) with every status poll and the device keeps them in flash; these defaults
// are used only by a device that has never been online.
#define KS_LOCAL_RH_PCT     70.0f  // project default humidity threshold (%)
#define KS_LOCAL_RH_HOURS   12.0f  // continuous hours above the threshold
#define KS_LOCAL_BEEP       1      // one short beep when a local warning starts (0 = silent)

// ---- Grain moisture ------------------------------------------------------------------------
// Per the design document, grain moisture comes from a calibrated handheld meter (e.g. Kett
// PM650) entered in the app. An integrated probe is a future option: it reports ONLY when
// enabled and calibrated against a reference meter; otherwise no moisture value is sent.
#define KS_MOISTURE_PROBE_ENABLED 0
#define KS_MOISTURE_ADC_PIN       34
#define KS_MOISTURE_EVERY_N       6
#define KS_MOISTURE_CAL_RAW   { 1200, 1700, 2200, 2700 }
#define KS_MOISTURE_CAL_PCT   { 10.0, 13.0, 16.5, 20.0 }
#define KS_MOISTURE_CAL_N     4
