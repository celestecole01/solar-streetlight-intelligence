#include <WiFi.h>
#include <HTTPClient.h>
#include <sys/time.h>
#include "config.h"
#include "netlink.h"
#include "ssi_core.h"
#include "ssi_sha256.h"

extern ssi_clock_t g_clock;
static char g_signKey[65];
static uint32_t nextWifiTry = 0;
static bool ntpStarted = false;

void netBegin() {
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  ssi_derive_signing_key(SSI_API_KEY, g_signKey);
}

bool netOnline() { return WiFi.status() == WL_CONNECTED; }
bool netClockSynced() { return g_clock.synced; }
int8_t netRssi() { return netOnline() ? (int8_t)WiFi.RSSI() : 0; }

void netTick() {
  uint32_t now = millis();
  if (!netOnline()) {
    ntpStarted = false;
    if ((int32_t)(now - nextWifiTry) >= 0) {            // retry at most every 10 s; never blocks the control loop
      WiFi.disconnect(false);
      WiFi.begin(SSI_WIFI_SSID, SSI_WIFI_PASS);
      nextWifiTry = now + 10000;
    }
    return;
  }
  if (!ntpStarted) { configTime(0, 0, "pool.ntp.org", "time.google.com"); ntpStarted = true; }
  if (!g_clock.synced) {
    struct timeval tv;
    gettimeofday(&tv, nullptr);
    if (tv.tv_sec > 1700000000) ssi_clock_set(&g_clock, (int64_t)tv.tv_sec * 1000 + tv.tv_usec / 1000, millis());
  }
}

static void addHeaders(HTTPClient &http, const char *body, size_t len) {
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-UID", SSI_DEVICE_UID);
  http.addHeader("X-API-Key", SSI_API_KEY);
#if SSI_SIGN_REQUESTS
  int64_t ep;
  if (ssi_clock_to_epoch_ms(&g_clock, millis(), &ep)) {
    uint32_t ts = (uint32_t)(ep / 1000);
    char sig[65];
    ssi_sign_body(g_signKey, ts, body, len, sig);
    http.addHeader("X-SSI-Timestamp", String(ts));
    http.addHeader("X-SSI-Signature", sig);
  }
#endif
}

HttpResult netPostBatch(const char *body, size_t len) {
  HTTPClient http;
  http.setTimeout(HTTP_TIMEOUT_MS);
  if (!http.begin(String(SSI_SERVER_BASE) + "/api/v1/ingest/readings")) return {-1};
  addHeaders(http, body, len);
  int code = http.POST((uint8_t *)body, len);
  http.end();
  return {code};
}

bool netGetShadow(String &out) {
  HTTPClient http;
  http.setTimeout(HTTP_TIMEOUT_MS);
  if (!http.begin(String(SSI_SERVER_BASE) + "/api/v1/device/shadow")) return false;
  http.addHeader("X-Device-UID", SSI_DEVICE_UID);
  http.addHeader("X-API-Key", SSI_API_KEY);
  int code = http.GET();
  if (code == 200) out = http.getString();
  http.end();
  return code == 200;
}

HttpResult netPostShadowReport(const String &json) {
  HTTPClient http;
  http.setTimeout(HTTP_TIMEOUT_MS);
  if (!http.begin(String(SSI_SERVER_BASE) + "/api/v1/device/shadow/report")) return {-1};
  addHeaders(http, json.c_str(), json.length());
  int code = http.POST(json);
  http.end();
  return {code};
}
