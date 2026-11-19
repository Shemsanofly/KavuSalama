/*
 * KavuSalama ESP32 monitoring node.
 *
 * Measures storage temperature and relative humidity (SHT31) continuously and, if a calibrated
 * capacitive probe is fitted, periodic grain moisture. Each reading gets a persistent, unique
 * event_id so the backend can de-duplicate resends. Readings are buffered while offline and
 * resent in order when connectivity returns.
 *
 * Transports:
 *   1) HTTPS POST to KavuSalama /api/v1/telemetry/measurements with X-Device-Key
 *   2) MQTT (TLS) to Huawei Cloud IoTDA, topic $oc/devices/{device_id}/sys/properties/report;
 *      IoTDA's data forwarding then delivers it to KavuSalama.
 *
 * STATUS: compiles (PlatformIO, esp32dev); not yet tested on hardware or against a live
 * IoTDA instance. See firmware/esp32/README.md.
 */
#include <Arduino.h>
#include <ArduinoJson.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <Wire.h>
#include <time.h>
#include <Adafruit_SHT31.h>
#include <mbedtls/md.h>

#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "Create include/secrets.h from include/config.example.h"
#endif

static Adafruit_SHT31 sht31;
static Preferences prefs;
static WiFiClientSecure tls;
static PubSubClient mqtt(tls);

struct Reading {
  char eventId[40];
  time_t measuredAt;
  float temperatureC;       // NAN when unavailable
  float humidityPct;        // NAN when unavailable
  float grainMoisturePct;   // NAN when not measured / not calibrated
  uint8_t batteryPct;       // 255 when unknown
};

// Simple ring buffer kept in RAM; survives Wi-Fi outages (not power loss).
static const int BUFFER_SIZE = 96;   // 8 hours at 5-minute intervals
static Reading buffer[BUFFER_SIZE];
static int bufHead = 0, bufCount = 0;
static uint32_t sampleCounter = 0;

static void pushReading(const Reading& r) {
  int idx = (bufHead + bufCount) % BUFFER_SIZE;
  if (bufCount == BUFFER_SIZE) bufHead = (bufHead + 1) % BUFFER_SIZE;  // drop oldest
  else bufCount++;
  buffer[idx] = r;
}

static uint32_t nextSequence() {
  uint32_t seq = prefs.getUInt("seq", 0) + 1;
  prefs.putUInt("seq", seq);  // persisted: event ids stay unique across reboots
  return seq;
}

static void iso8601(time_t t, char* out, size_t n) {
  struct tm tmv;
  gmtime_r(&t, &tmv);
  strftime(out, n, "%Y-%m-%dT%H:%M:%SZ", &tmv);
}

static void iotdaTime(time_t t, char* out, size_t n) {  // yyyyMMdd'T'HHmmss'Z'
  struct tm tmv;
  gmtime_r(&t, &tmv);
  strftime(out, n, "%Y%m%dT%H%M%SZ", &tmv);
}

static float readGrainMoisture() {
#if KS_MOISTURE_PROBE_ENABLED
  const int raw[] = KS_MOISTURE_CAL_RAW;
  const float pct[] = KS_MOISTURE_CAL_PCT;
  long sum = 0;
  for (int i = 0; i < 16; i++) { sum += analogRead(KS_MOISTURE_ADC_PIN); delay(5); }
  int v = sum / 16;
  if (v < raw[0] || v > raw[KS_MOISTURE_CAL_N - 1]) return NAN;  // outside calibrated range
  for (int i = 0; i < KS_MOISTURE_CAL_N - 1; i++) {
    if (v >= raw[i] && v <= raw[i + 1]) {
      float f = float(v - raw[i]) / float(raw[i + 1] - raw[i]);
      return pct[i] + f * (pct[i + 1] - pct[i]);
    }
  }
#endif
  return NAN;
}

static uint8_t readBattery() { return 255; }  // wire a voltage divider and map here if used

static void connectWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  WiFi.mode(WIFI_STA);
  WiFi.begin(KS_WIFI_SSID, KS_WIFI_PASSWORD);
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) delay(250);
}

static bool timeValid() { return time(nullptr) > 1700000000; }

// ---------------------------------------------------------------- transport 1: HTTPS
#if KS_TRANSPORT == 1
static bool sendHttps(const Reading& r) {
  JsonDocument doc;
  doc["event_id"] = r.eventId;
  doc["device_id"] = KS_DEVICE_CODE;
  char ts[24];
  iso8601(r.measuredAt, ts, sizeof ts);
  doc["measured_at"] = ts;
  if (!isnan(r.temperatureC)) doc["temperature_c"] = roundf(r.temperatureC * 10) / 10;
  if (!isnan(r.humidityPct)) doc["relative_humidity_pct"] = roundf(r.humidityPct * 10) / 10;
  if (!isnan(r.grainMoisturePct)) {
    doc["grain_moisture_pct"] = roundf(r.grainMoisturePct * 10) / 10;
    doc["moisture_source"] = "device_probe";
  }
  if (r.batteryPct != 255) doc["battery_pct"] = r.batteryPct;
  doc["rssi_dbm"] = WiFi.RSSI();
  doc["firmware_version"] = KS_FIRMWARE;
  String body;
  serializeJson(doc, body);

  tls.setCACert(KS_API_ROOT_CA);
  HTTPClient http;
  if (!http.begin(tls, KS_API_URL)) return false;
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Key", KS_DEVICE_KEY);
  int code = http.POST(body);
  http.end();
  // 201 stored, 200 duplicate (already stored) -> done. 4xx other than 429 will not succeed
  // on retry (validation / no assignment), so drop instead of blocking the queue.
  if (code == 200 || code == 201) return true;
  if (code >= 400 && code < 500 && code != 429) {
    Serial.printf("[ks] dropped %s: HTTP %d\n", r.eventId, code);
    return true;
  }
  return false;
}
#endif

// ---------------------------------------------------------------- transport 2: IoTDA MQTT
#if KS_TRANSPORT == 2
// Password = HMAC-SHA256(key = timestamp "YYYYMMDDHH", message = device secret), hex.
static String iotdaPassword(const char* timestamp) {
  uint8_t out[32];
  mbedtls_md_context_t ctx;
  mbedtls_md_init(&ctx);
  mbedtls_md_setup(&ctx, mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), 1);
  mbedtls_md_hmac_starts(&ctx, (const unsigned char*)timestamp, strlen(timestamp));
  mbedtls_md_hmac_update(&ctx, (const unsigned char*)KS_IOTDA_SECRET, strlen(KS_IOTDA_SECRET));
  mbedtls_md_hmac_finish(&ctx, out);
  mbedtls_md_free(&ctx);
  char hex[65];
  for (int i = 0; i < 32; i++) sprintf(hex + i * 2, "%02x", out[i]);
  return String(hex);
}

static bool connectIotda() {
  if (mqtt.connected()) return true;
  tls.setCACert(KS_IOTDA_ROOT_CA);
  mqtt.setServer(KS_IOTDA_HOST, KS_IOTDA_PORT);
  mqtt.setBufferSize(1024);
  struct tm tmv;
  time_t now = time(nullptr);
  gmtime_r(&now, &tmv);
  char ts[11];
  strftime(ts, sizeof ts, "%Y%m%d%H", &tmv);
  // clientId = {device_id}_0_{sigtype}_{timestamp}; sigtype 1 = verify timestamp via HMAC.
  String clientId = String(KS_IOTDA_DEVICE_ID) + "_0_1_" + ts;
  return mqtt.connect(clientId.c_str(), KS_IOTDA_DEVICE_ID, iotdaPassword(ts).c_str());
}

static bool sendIotda(const Reading& r) {
  if (!connectIotda()) return false;
  JsonDocument doc;
  JsonObject svc = doc["services"].add<JsonObject>();
  svc["service_id"] = KS_IOTDA_SERVICE_ID;
  char ts[20];
  iotdaTime(r.measuredAt, ts, sizeof ts);
  svc["event_time"] = ts;
  JsonObject p = svc["properties"].to<JsonObject>();
  p["event_id"] = r.eventId;
  if (!isnan(r.temperatureC)) p["temperature_c"] = roundf(r.temperatureC * 10) / 10;
  if (!isnan(r.humidityPct)) p["relative_humidity_pct"] = roundf(r.humidityPct * 10) / 10;
  if (!isnan(r.grainMoisturePct)) {
    p["grain_moisture_pct"] = roundf(r.grainMoisturePct * 10) / 10;
    p["moisture_source"] = "device_probe";
  }
  if (r.batteryPct != 255) p["battery_pct"] = r.batteryPct;
  p["rssi_dbm"] = WiFi.RSSI();
  p["firmware_version"] = KS_FIRMWARE;
  String body;
  serializeJson(doc, body);
  String topic = String("$oc/devices/") + KS_IOTDA_DEVICE_ID + "/sys/properties/report";
  return mqtt.publish(topic.c_str(), body.c_str());
}
#endif

static bool sendReading(const Reading& r) {
#if KS_TRANSPORT == 1
  return sendHttps(r);
#else
  return sendIotda(r);
#endif
}

static void flushBuffer() {
  while (bufCount > 0 && WiFi.status() == WL_CONNECTED) {
    if (!sendReading(buffer[bufHead])) break;  // keep order; retry next cycle
    bufHead = (bufHead + 1) % BUFFER_SIZE;
    bufCount--;
  }
}

void setup() {
  Serial.begin(115200);
  prefs.begin("kavusalama", false);
  Wire.begin();
  if (!sht31.begin(0x44)) Serial.println("[ks] SHT31 not found: temperature/humidity unavailable");
  connectWifi();
  configTime(0, 0, "pool.ntp.org", "time.google.com");
}

void loop() {
  static uint32_t lastSample = 0;
  connectWifi();
#if KS_TRANSPORT == 2
  mqtt.loop();
#endif
  if (millis() - lastSample >= KS_ENV_INTERVAL_S * 1000UL || lastSample == 0) {
    lastSample = millis();
    if (!timeValid()) {
      Serial.println("[ks] waiting for NTP time; reading skipped (timestamps must be real)");
    } else {
      Reading r{};
      r.measuredAt = time(nullptr);
      r.temperatureC = sht31.readTemperature();   // NAN on failure
      r.humidityPct = sht31.readHumidity();       // NAN on failure
      r.grainMoisturePct = (sampleCounter % KS_MOISTURE_EVERY_N == 0) ? readGrainMoisture() : NAN;
      r.batteryPct = readBattery();
      snprintf(r.eventId, sizeof r.eventId, "%s-%08lu", KS_DEVICE_CODE, (unsigned long)nextSequence());
      sampleCounter++;
      if (!isnan(r.temperatureC) || !isnan(r.humidityPct) || !isnan(r.grainMoisturePct)) {
        pushReading(r);
      }
    }
    flushBuffer();
  }
  delay(200);
}
