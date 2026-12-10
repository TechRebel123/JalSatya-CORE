// JalSatya demo meter node: ESP32 + YF-S201 flow sensor.
// Counts pulses, signs each reading with HMAC-SHA256, and sends it over Wi-Fi (phone hotspot) to the laptop.
// USB is only used to upload this code, to power the board, and to read debug messages in the Serial Monitor.
// Wiring: sensor red -> VIN (5V), black -> GND, yellow -> 10k -> GPIO27, and 20k from GPIO27 -> GND (divider: 5V signal to 3.3V).
#include <WiFi.h>
#include <HTTPClient.h>
#include <Preferences.h>
#include "mbedtls/md.h"

const char* WIFI_SSID = "YOUR_HOTSPOT_NAME";            // phone hotspot name (2.4 GHz)
const char* WIFI_PASS = "YOUR_HOTSPOT_PASSWORD";
const char* SERVER_IP = "192.168.43.25";                // the LAPTOP's IP on the hotspot (see ipconfig / ifconfig)
const int   SERVER_PORT = 8000;

const char* METER_ID = "LIVE-01";
const char* SECRET   = "jalsatya-demo-key-change-me";   // must match KEYS in live_bridge.py
const int   FLOW_PIN = 27;
const float PULSES_PER_LITRE = 450.0;                   // YF-S201 is about 450. Calibrate with exactly 1 litre.
const unsigned long INTERVAL_MS = 2000;                 // one reading every 2 seconds

volatile uint32_t pulseCount = 0;
void IRAM_ATTR onPulse() { pulseCount++; }

uint32_t seqBase = 0, seqCounter = 0;
float totalLitres = 0;
unsigned long lastSend = 0;

String hmacHex(const String& msg) {
  uint8_t out[32];
  mbedtls_md_context_t ctx;
  mbedtls_md_init(&ctx);
  mbedtls_md_setup(&ctx, mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), 1);
  mbedtls_md_hmac_starts(&ctx, (const unsigned char*)SECRET, strlen(SECRET));
  mbedtls_md_hmac_update(&ctx, (const unsigned char*)msg.c_str(), msg.length());
  mbedtls_md_hmac_finish(&ctx, out);
  mbedtls_md_free(&ctx);
  String hex; char b[3];
  for (int i = 0; i < 32; i++) { sprintf(b, "%02x", out[i]); hex += b; }
  return hex;
}

void connectWifi() {
  if (WiFi.status() == WL_CONNECTED) return;
  Serial.printf("Connecting to %s ", WIFI_SSID);
  WiFi.mode(WIFI_STA); WiFi.begin(WIFI_SSID, WIFI_PASS);
  for (int i = 0; i < 40 && WiFi.status() != WL_CONNECTED; i++) { delay(500); Serial.print("."); }
  if (WiFi.status() == WL_CONNECTED) Serial.printf("\nWiFi connected, ESP32 IP %s\n", WiFi.localIP().toString().c_str());
  else Serial.println("\nWiFi not connected yet, will retry");
}

void setup() {
  Serial.begin(115200);
  pinMode(FLOW_PIN, INPUT);
  attachInterrupt(digitalPinToInterrupt(FLOW_PIN), onPulse, RISING);
  Preferences prefs; prefs.begin("jalsatya", false);      // boot counter keeps sequence numbers rising after a restart
  uint32_t boots = prefs.getUInt("boots", 0) + 1;
  prefs.putUInt("boots", boots); prefs.end();
  seqBase = boots * 1000000UL;
  connectWifi();
  lastSend = millis();
}

void loop() {
  unsigned long now = millis();
  if (now - lastSend < INTERVAL_MS) return;
  float dtMin = (now - lastSend) / 60000.0;
  lastSend = now;
  noInterrupts(); uint32_t n = pulseCount; pulseCount = 0; interrupts();
  float litres = n / PULSES_PER_LITRE;
  totalLitres += litres;
  float flowLpm = litres / dtMin;
  unsigned long seq = seqBase + (++seqCounter);
  unsigned long ts = now / 1000;                           // device uptime in seconds
  char body[96];
  snprintf(body, sizeof(body), "%s|%lu|%lu|%.2f|%.2f", METER_ID, seq, ts, flowLpm, totalLitres);
  String sig = hmacHex(String(body));
  char json[256];
  snprintf(json, sizeof(json), "{\"meter_id\":\"%s\",\"seq\":%lu,\"ts\":%lu,\"flow_lpm\":%.2f,\"total_l\":%.2f,\"sig\":\"%s\"}",
           METER_ID, seq, ts, flowLpm, totalLitres, sig.c_str());
  Serial.println(json);
  connectWifi();
  if (WiFi.status() == WL_CONNECTED) {
    HTTPClient http; WiFiClient client;
    http.setTimeout(1500);
    http.begin(client, String("http://") + SERVER_IP + ":" + SERVER_PORT + "/reading");
    http.addHeader("Content-Type", "application/json");
    int code = http.POST((uint8_t*)json, strlen(json));
    Serial.printf("POST -> %d\n", code);                 // 200 = laptop received it, -1 = cannot reach the laptop
    http.end();
  }
}
