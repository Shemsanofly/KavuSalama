// Copy to include/secrets.h (git-ignored) and fill in. Never commit real credentials.
#pragma once

// ---- Wi-Fi --------------------------------------------------------------------------
#define KS_WIFI_SSID      "your-ssid"
#define KS_WIFI_PASSWORD  "your-wifi-password"

// ---- Device identity -----------------------------------------------------------------
#define KS_DEVICE_CODE    "KS-001"          // as registered in KavuSalama (Devices page)
#define KS_FIRMWARE       "0.1.0"

// ---- Transport: choose ONE -------------------------------------------------------------
// 1 = direct HTTPS to the KavuSalama API (X-Device-Key)
// 2 = Huawei Cloud IoTDA over MQTT (TLS) -> IoTDA data forwarding -> KavuSalama API
#define KS_TRANSPORT      1

// Direct HTTPS
#define KS_API_URL        "https://kavusalama.example.org/api/v1/telemetry/measurements"
#define KS_DEVICE_KEY     "ksd_..."         // shown once when the administrator registers the device
// PEM of the CA that signed the API's TLS certificate (e.g. ISRG Root X1 for Let's Encrypt).
#define KS_API_ROOT_CA    "-----BEGIN CERTIFICATE-----\n...\n-----END CERTIFICATE-----\n"

// Huawei IoTDA (values from the IoTDA console; host/port are instance specific)
#define KS_IOTDA_HOST       "xxxxxxxx.st1.iotda-device.af-south-1.myhuaweicloud.com"
#define KS_IOTDA_PORT       8883
#define KS_IOTDA_DEVICE_ID  "productId_nodeId"
#define KS_IOTDA_SECRET     "device-secret"
#define KS_IOTDA_SERVICE_ID "GrainMonitor"
#define KS_IOTDA_ROOT_CA    "-----BEGIN CERTIFICATE-----\n...\n-----END CERTIFICATE-----\n"

// ---- Sampling ----------------------------------------------------------------------------
#define KS_ENV_INTERVAL_S        300   // temperature / humidity every 5 minutes
#define KS_MOISTURE_EVERY_N      6     // grain moisture probe every 6th sample (30 min)

// ---- Grain moisture probe (capacitive, ADC) ------------------------------------------------
// The probe reports moisture ONLY if calibrated against a reference grain moisture meter for
// maize. Until then it sends no grain_moisture_pct (null); readings are never invented.
#define KS_MOISTURE_PROBE_ENABLED 0
#define KS_MOISTURE_ADC_PIN       34
// Calibration points (raw ADC -> % moisture), ascending raw values. Replace with your own.
#define KS_MOISTURE_CAL_RAW   { 1200, 1700, 2200, 2700 }
#define KS_MOISTURE_CAL_PCT   { 10.0, 13.0, 16.5, 20.0 }
#define KS_MOISTURE_CAL_N     4
