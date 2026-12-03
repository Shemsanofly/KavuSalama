/*
 * KavuSalama ESP32 monitoring node (design document §4-§7).
 *
 *  - SHT31 measures storage temperature and relative humidity (ambient only; it never
 *    estimates grain moisture). Grain moisture comes from a calibrated handheld meter entered
 *    in the app (an integrated probe is optional and reports only when calibrated).
 *  - Each reading gets a persistent, unique event_id and is appended to a flash queue
 *    (LittleFS), so readings survive Wi-Fi outages AND power loss; the backend ignores
 *    duplicate event ids when the queue is resent.
 *  - Green / yellow / red LEDs, a buzzer and a 0.96" OLED show the state decided by the cloud
 *    (GET /api/v1/telemetry/device-status): e.g. a 16 % meter reading entered in the app lights
 *    the red LED; acknowledging the alert in the app silences the buzzer. While offline the
 *    yellow LED blinks and the OLED shows how many readings are waiting.
 *
 * Telemetry transports:
 *   1) HTTPS POST /api/v1/telemetry/measurements with X-Device-Key
 *   2) MQTT (TLS) to Huawei Cloud IoTDA, topic $oc/devices/{device_id}/sys/properties/report
 *
 * STATUS: compiles (PlatformIO, esp32dev, both transports); not yet tested on hardware or
 * against a live IoTDA instance. See firmware/esp32/README.md.
 */
#include <Adafruit_GFX.h>
#include <Adafruit_SHT31.h>
#include <Adafruit_SSD1306.h>
#include <Arduino.h>
#include <ArduinoJson.h>
#include <HTTPClient.h>
#include <LittleFS.h>
#include <Preferences.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <Wire.h>
#include <mbedtls/md.h>
#include <time.h>

#include "local_rules.h"

#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "Create include/secrets.h from include/config.example.h"
#endif

static Adafruit_SHT31 sht31;
static Adafruit_SSD1306 oled(128, 64, &Wire, -1);
static Preferences prefs;
static WiFiClientSecure tls;
static PubSubClient mqtt(tls);
static bool oledOk = false;
static bool shtOk = false;

// ------------------------------------------------------------------ readings + flash queue
struct Reading {
  char eventId[40];
  int64_t measuredAt;      // UNIX seconds (UTC)
  float temperatureC;      // NAN when unavailable
  float humidityPct;       // NAN when unavailable
  float grainMoisturePct;  // NAN when not measured / not calibrated
  int16_t batteryPct;      // -1 when unknown
};

static const char* QUEUE_FILE = "/queue.bin";
static uint32_t queueOffset = 0;  // index of the oldest unsent record (persisted in NVS)
static uint32_t droppedReadings = 0;

static uint32_t queueTotal() {
  File f = LittleFS.open(QUEUE_FILE, "r");
  if (!f) return 0;
  uint32_t n = f.size() / sizeof(Reading);
  f.close();
  return n;
}

static uint32_t queuePending() {
  uint32_t total = queueTotal();
  return total > queueOffset ? total - queueOffset : 0;
}

static bool queuePush(const Reading& r) {
  if (queuePending() >= KS_QUEUE_MAX) {
    droppedReadings++;  // keep the oldest data from the start of the outage
    return false;
  }
  File f = LittleFS.open(QUEUE_FILE, "a");
  if (!f) return false;
  size_t written = f.write(reinterpret_cast<const uint8_t*>(&r), sizeof(Reading));
  f.close();
  return written == sizeof(Reading);
}

static bool queuePeek(Reading& r) {
  File f = LittleFS.open(QUEUE_FILE, "r");
  if (!f) return false;
  bool ok = f.seek(queueOffset * sizeof(Reading)) &&
            f.read(reinterpret_cast<uint8_t*>(&r), sizeof(Reading)) == sizeof(Reading);
  f.close();
  return ok;
}

static void queuePop() {
  queueOffset++;
  if (queueOffset >= queueTotal()) {  // fully drained: start a fresh file
    LittleFS.remove(QUEUE_FILE);
    queueOffset = 0;
  }
  prefs.putUInt("qoff", queueOffset);
}

static uint32_t nextSequence() {
  uint32_t seq = prefs.getUInt("seq", 0) + 1;
  prefs.putUInt("seq", seq);  // event ids stay unique across reboots
  return seq;
}

// ------------------------------------------------------------------ sensors
static float readGrainMoisture() {
#if KS_MOISTURE_PROBE_ENABLED
  const int raw[] = KS_MOISTURE_CAL_RAW;
  const float pct[] = KS_MOISTURE_CAL_PCT;
  long sum = 0;
  for (int i = 0; i < 16; i++) {
    sum += analogRead(KS_MOISTURE_ADC_PIN);
    delay(5);
  }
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

static int16_t readBatteryPct() {
#if KS_BATTERY_ADC_PIN >= 0
  uint32_t mv = analogReadMilliVolts(KS_BATTERY_ADC_PIN) * KS_BATTERY_DIVIDER;
  if (mv < 1000) return -1;  // no battery / divider not fitted
  long pct = map(constrain((long)mv, KS_BATTERY_EMPTY_MV, KS_BATTERY_FULL_MV), KS_BATTERY_EMPTY_MV,
                 KS_BATTERY_FULL_MV, 0, 100);
  return (int16_t)pct;
#else
  return -1;
#endif
}

// ------------------------------------------------------------------ connectivity
static void connectWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  WiFi.mode(WIFI_STA);
  WiFi.begin(KS_WIFI_SSID, KS_WIFI_PASSWORD);
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) delay(250);
}

static bool timeValid() { return time(nullptr) > 1700000000; }

static void iso8601(time_t t, char* out, size_t n) {
  struct tm tmv;
  gmtime_r(&t, &tmv);
  strftime(out, n, "%Y-%m-%dT%H:%M:%SZ", &tmv);
}

#if KS_TRANSPORT == 1
static bool sendHttps(const Reading& r) {
  JsonDocument doc;
  doc["event_id"] = r.eventId;
  doc["device_id"] = KS_DEVICE_CODE;
  char ts[24];
  iso8601((time_t)r.measuredAt, ts, sizeof ts);
  doc["measured_at"] = ts;
  if (!isnan(r.temperatureC)) doc["temperature_c"] = roundf(r.temperatureC * 10) / 10;
  if (!isnan(r.humidityPct)) doc["relative_humidity_pct"] = roundf(r.humidityPct * 10) / 10;
  if (!isnan(r.grainMoisturePct)) {
    doc["grain_moisture_pct"] = roundf(r.grainMoisturePct * 10) / 10;
    doc["moisture_source"] = "device_probe";
  }
  if (r.batteryPct >= 0) doc["battery_pct"] = r.batteryPct;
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
  // 201 stored, 200 duplicate -> done. Other 4xx (except 429) will never succeed on retry
  // (validation / no batch assignment), so drop them instead of blocking the queue.
  if (code == 200 || code == 201) return true;
  if (code >= 400 && code < 500 && code != 429) {
    Serial.printf("[ks] dropped %s: HTTP %d\n", r.eventId, code);
    return true;
  }
  return false;
}
#endif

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
  struct tm tmv;
  time_t t = (time_t)r.measuredAt;
  gmtime_r(&t, &tmv);
  char ts[20];
  strftime(ts, sizeof ts, "%Y%m%dT%H%M%SZ", &tmv);
  svc["event_time"] = ts;
  JsonObject p = svc["properties"].to<JsonObject>();
  p["event_id"] = r.eventId;
  if (!isnan(r.temperatureC)) p["temperature_c"] = roundf(r.temperatureC * 10) / 10;
  if (!isnan(r.humidityPct)) p["relative_humidity_pct"] = roundf(r.humidityPct * 10) / 10;
  if (!isnan(r.grainMoisturePct)) {
    p["grain_moisture_pct"] = roundf(r.grainMoisturePct * 10) / 10;
    p["moisture_source"] = "device_probe";
  }
  if (r.batteryPct >= 0) p["battery_pct"] = r.batteryPct;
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

static void flushQueue() {
  Reading r;
  while (WiFi.status() == WL_CONNECTED && queuePending() > 0 && queuePeek(r)) {
    if (!sendReading(r)) break;  // keep order; retry next cycle
    queuePop();
  }
}

// ------------------------------------------------------------------ cloud-decided indicator
enum Indicator { IND_OFF, IND_GREEN, IND_YELLOW, IND_RED };
static Indicator indicator = IND_OFF;
static bool buzzerOn = false;
static String displayLines[4];
static uint32_t pollIntervalS = KS_STATUS_POLL_S;
static uint32_t lastStatusOkMs = 0;
static bool cloudReachable = false;

// ------------------------------------------------------------------ local rules (offline)
// Limits received from the cloud (device-status "local_rules"), kept in NVS so the box can
// still warn when it has no internet. Same rule as the server: relative humidity above the
// threshold continuously for N hours (a gap in readings longer than gapMin restarts the count),
// and storage temperature above an optional maximum. These local warnings are shown only while
// the cloud cannot be reached; the server re-evaluates the buffered readings once they sync.
struct LocalRules {
  LocalLimits limits{KS_LOCAL_RH_PCT, KS_LOCAL_RH_HOURS, NAN, 90};
  char lang[3] = "sw";
};
static LocalRules localRules;
static LocalState localState;

static void loadLocalRules() {
  if (!prefs.isKey("lr_rh")) return;  // never received: project defaults from config.h
  localRules.limits.rhPct = prefs.getFloat("lr_rh", KS_LOCAL_RH_PCT);
  localRules.limits.rhHours = prefs.getFloat("lr_h", KS_LOCAL_RH_HOURS);
  localRules.limits.tMaxC = prefs.getFloat("lr_t", NAN);
  localRules.limits.gapMin = prefs.getUShort("lr_gap", 90);
  prefs.getString("lr_lang", localRules.lang, sizeof localRules.lang);
}

static void saveLocalRules(JsonVariantConst rules, const char* lang) {
  if (rules.isNull()) return;
  LocalRules next;
  next.limits.rhPct = rules["humidity_warning_pct"] | KS_LOCAL_RH_PCT;
  next.limits.rhHours = rules["humidity_exposure_hours"] | KS_LOCAL_RH_HOURS;
  next.limits.tMaxC =
      rules["max_storage_temp_c"].isNull() ? NAN : rules["max_storage_temp_c"].as<float>();
  next.limits.gapMin = rules["gap_break_minutes"] | 90;
  strlcpy(next.lang, lang, sizeof next.lang);
  const LocalLimits &a = next.limits, &b = localRules.limits;
  bool changed = a.rhPct != b.rhPct || a.rhHours != b.rhHours || a.gapMin != b.gapMin ||
                 strcmp(next.lang, localRules.lang) ||
                 !(isnan(a.tMaxC) ? isnan(b.tMaxC) : a.tMaxC == b.tMaxC);
  localRules = next;
  if (!changed) return;  // write flash only when something changed
  prefs.putFloat("lr_rh", a.rhPct);
  prefs.putFloat("lr_h", a.rhHours);
  prefs.putFloat("lr_t", a.tMaxC);
  prefs.putUShort("lr_gap", a.gapMin);
  prefs.putString("lr_lang", next.lang);
}

static bool pollStatus() {
  if (WiFi.status() != WL_CONNECTED || strlen(KS_STATUS_URL) == 0) return false;
  tls.setCACert(KS_API_ROOT_CA);
  HTTPClient http;
  if (!http.begin(tls, KS_STATUS_URL)) return false;
  http.addHeader("X-Device-Key", KS_DEVICE_KEY);
  int code = http.GET();
  if (code != 200) {
    http.end();
    return false;
  }
  JsonDocument doc;
  DeserializationError err = deserializeJson(doc, http.getStream());
  http.end();
  if (err) return false;
  const char* ind = doc["indicator"] | "off";
  indicator = !strcmp(ind, "red") ? IND_RED
              : !strcmp(ind, "yellow") ? IND_YELLOW
              : !strcmp(ind, "green") ? IND_GREEN
                                      : IND_OFF;
  buzzerOn = doc["buzzer"] | false;
  for (int i = 0; i < 4; i++) displayLines[i] = "";
  int i = 0;
  for (JsonVariant line : doc["display_lines"].as<JsonArray>()) {
    if (i < 4) displayLines[i++] = line.as<const char*>();
  }
  saveLocalRules(doc["local_rules"], doc["language"] | "sw");
  uint32_t interval = doc["poll_interval_s"] | (uint32_t)KS_STATUS_POLL_S;
  pollIntervalS = constrain(interval, 15u, 3600u);
  lastStatusOkMs = millis();
  return true;
}


static void applyLeds() {
  bool offline = !cloudReachable;
  uint32_t ms = millis();
  // Offline: yellow blinks slowly (design document §6), fast when a local warning is active.
  bool blink = localState.any() ? (ms / 150) % 2 : (ms / 500) % 2;
  digitalWrite(KS_PIN_LED_GREEN, !offline && indicator == IND_GREEN);
  digitalWrite(KS_PIN_LED_YELLOW, offline ? blink : indicator == IND_YELLOW);
  // The last cloud decision for red (e.g. grain too wet) stays visible while offline.
  digitalWrite(KS_PIN_LED_RED, indicator == IND_RED);
}

static void beepPattern() {
  for (int i = 0; i < 3; i++) {
    digitalWrite(KS_PIN_BUZZER, HIGH);
    delay(120);
    digitalWrite(KS_PIN_BUZZER, LOW);
    delay(120);
  }
}

static float lastTemp = NAN, lastRh = NAN;

static void renderOled() {
  if (!oledOk) return;
  oled.clearDisplay();
  oled.setTextSize(1);
  oled.setTextColor(SSD1306_WHITE);
  oled.setCursor(0, 0);
  oled.print("KavuSalama ");
  oled.print(cloudReachable ? "ONLINE" : "OFFLINE");
  oled.setCursor(0, 12);
  if (isnan(lastTemp)) oled.print("T --");
  else oled.printf("T %.1fC  RH %.0f%%", lastTemp, lastRh);
  const bool sw = strcmp(localRules.lang, "en") != 0;
  String lines[3] = {displayLines[0], displayLines[1], displayLines[2]};
  if (!cloudReachable && localState.humidity) {
    char l1[22];
    snprintf(l1, sizeof l1, sw ? "Saa %.0f+ juu ya %.0f%%" : "%.0fh+ above %.0f%%", localRules.limits.rhHours, localRules.limits.rhPct);
    lines[0] = sw ? "HEWA UNYEVU MWINGI" : "AIR TOO HUMID";
    lines[1] = l1;
    lines[2] = sw ? "Fungua hewa ghala" : "Ventilate the store";
  } else if (!cloudReachable && localState.temperature) {
    char l1[22];
    snprintf(l1, sizeof l1, sw ? "Joto %.1fC > %.1fC" : "Temp %.1fC > %.1fC", lastTemp, localRules.limits.tMaxC);
    lines[0] = sw ? "JOTO JUU" : "TEMPERATURE HIGH";
    lines[1] = l1;
    lines[2] = sw ? "Kagua ghala" : "Inspect the store";
  } else if (!cloudReachable && localState.sensor) {
    lines[2] = sw ? "Kagua kihisio" : "Check sensor";
  }
  for (int i = 0; i < 3; i++) {
    oled.setCursor(0, 24 + i * 10);
    oled.print(lines[i]);
  }
  uint32_t pending = queuePending();
  if (pending > 0) {
    oled.setCursor(0, 56);
    oled.printf("Queue: %lu", (unsigned long)pending);
  } else if (displayLines[3].length()) {
    oled.setCursor(0, 56);
    oled.print(displayLines[3]);
  }
  oled.display();
}

// ------------------------------------------------------------------ main loop
static uint32_t sampleCounter = 0;

static bool localBeepDue = false;

static void takeReading() {
  // Local warnings work even without internet or NTP time.
  float tempC = shtOk ? sht31.readTemperature() : NAN;
  float rhPct = shtOk ? sht31.readHumidity() : NAN;
  lastTemp = tempC;
  lastRh = rhPct;
  if (localState.update(localRules.limits, tempC, rhPct, millis()) && !cloudReachable) localBeepDue = KS_LOCAL_BEEP;
  if (!timeValid()) {
    Serial.println("[ks] waiting for NTP time; reading not stored (timestamps must be real)");
    return;
  }
  Reading r{};
  r.measuredAt = (int64_t)time(nullptr);
  r.temperatureC = tempC;
  r.humidityPct = rhPct;
  r.grainMoisturePct = (sampleCounter % KS_MOISTURE_EVERY_N == 0) ? readGrainMoisture() : NAN;
  r.batteryPct = readBatteryPct();
  snprintf(r.eventId, sizeof r.eventId, "%s-%08lu", KS_DEVICE_CODE,
           (unsigned long)nextSequence());
  sampleCounter++;
  if (!isnan(r.temperatureC) || !isnan(r.humidityPct) || !isnan(r.grainMoisturePct)) {
    if (!queuePush(r)) Serial.printf("[ks] queue full, %lu readings dropped\n", (unsigned long)droppedReadings);
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(KS_PIN_LED_GREEN, OUTPUT);
  pinMode(KS_PIN_LED_YELLOW, OUTPUT);
  pinMode(KS_PIN_LED_RED, OUTPUT);
  pinMode(KS_PIN_BUZZER, OUTPUT);
  prefs.begin("kavusalama", false);
  queueOffset = prefs.getUInt("qoff", 0);
  loadLocalRules();
  if (!LittleFS.begin(true)) Serial.println("[ks] LittleFS mount failed: readings not buffered");
  Wire.begin(KS_PIN_SDA, KS_PIN_SCL);
  shtOk = sht31.begin(KS_SHT31_ADDR);
  if (!shtOk) Serial.println("[ks] SHT31 not found: temperature/humidity unavailable");
  oledOk = oled.begin(SSD1306_SWITCHCAPVCC, KS_OLED_ADDR);
  displayLines[0] = KS_DEVICE_CODE;
  displayLines[2] = "Starting...";
  renderOled();
  connectWifi();
  configTime(0, 0, "pool.ntp.org", "time.google.com");
}

void loop() {
  static uint32_t lastSampleMs = 0, lastPollMs = 0, lastBeepMs = 0, lastRenderMs = 0;
  static bool first = true;
  connectWifi();
#if KS_TRANSPORT == 2
  mqtt.loop();
#endif
  uint32_t now = millis();
  if (first || now - lastSampleMs >= KS_ENV_INTERVAL_S * 1000UL) {
    lastSampleMs = now;
    takeReading();
    flushQueue();
  }
  if (first || now - lastPollMs >= pollIntervalS * 1000UL) {
    lastPollMs = now;
    if (pollStatus()) flushQueue();  // reconnected: send what was buffered
  }
  // The cloud counts as reachable if the last status poll succeeded within 3 intervals.
  cloudReachable = lastStatusOkMs && (now - lastStatusOkMs) < pollIntervalS * 3000UL;
  applyLeds();
  if (buzzerOn && cloudReachable && (first || now - lastBeepMs >= KS_BUZZER_REPEAT_S * 1000UL)) {
    lastBeepMs = now;
    beepPattern();
  }
  if (localBeepDue) {  // one short signal when a local warning starts while offline
    localBeepDue = false;
    beepPattern();
  }
  if (now - lastRenderMs >= 1000) {
    lastRenderMs = now;
    renderOled();
  }
  first = false;
  delay(50);
}
