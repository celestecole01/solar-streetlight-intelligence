#include <ArduinoJson.h>
#include <Preferences.h>
#include "shadow.h"

static Preferences prefs;

static void applyDesired(JsonObjectConst desired, ssi_config_t &cfg, JsonObject reported) {
  for (JsonPairConst kv : desired) {
    const char *k = kv.key().c_str();
    JsonVariantConst v = kv.value();
    int rc = -1;
    if (!strcmp(k, "telemetry_interval_sec") && v.is<double>()) rc = ssi_config_set_interval(&cfg, v.as<double>());
    else if (!strcmp(k, "led_max_pwm_pct") && v.is<double>()) rc = ssi_config_set_max_pwm(&cfg, v.as<double>());
    else if (!strcmp(k, "low_battery_cutoff_v") && v.is<double>()) rc = ssi_config_set_cutoff(&cfg, v.as<double>());
    else if (!strcmp(k, "maintenance_mode") && v.is<bool>()) { cfg.maintenance_mode = v.as<bool>(); rc = 0; }
    else if (!strcmp(k, "dimming_schedule") && v.is<JsonArrayConst>()) {
      JsonArrayConst arr = v.as<JsonArrayConst>();
      ssi_slot_t slots[SSI_MAX_SLOTS];
      size_t n = 0; bool ok = arr.size() <= SSI_MAX_SLOTS;
      for (JsonVariantConst s : arr) {
        if (!ok) break;
        if (!s["start_h"].is<double>() || !s["end_h"].is<double>() || !s["pwm"].is<double>()) { ok = false; break; }
        slots[n++] = {s["start_h"].as<float>(), s["end_h"].as<float>(), s["pwm"].as<float>()};
      }
      if (ok) rc = ssi_config_set_schedule(&cfg, slots, n);
    }
    if (rc == 0) reported[k] = v;                 // echo exactly what the server sent so desired == reported
    else Serial.printf("[shadow] rejected key '%s'\n", k);
  }
}

bool shadowApply(const String &shadowJson, ssi_config_t &cfg, String &reportJson, uint32_t &version) {
  JsonDocument doc;
  if (deserializeJson(doc, shadowJson)) return false;
  if (!doc["version"].is<uint32_t>() || !doc["desired"].is<JsonObject>()) return false;
  version = doc["version"].as<uint32_t>();
  JsonDocument out;
  out["version"] = version;
  JsonObject rep = out["reported"].to<JsonObject>();
  applyDesired(doc["desired"].as<JsonObjectConst>(), cfg, rep);
  cfg.version = version;
  serializeJson(out, reportJson);
  String desired; serializeJson(doc["desired"], desired);
  configSave(cfg, desired);
  return true;
}

void configSave(const ssi_config_t &cfg, const String &desiredJson) {
  prefs.begin("ssi", false);
  prefs.putString("desired", desiredJson);
  prefs.putUInt("ver", cfg.version);
  prefs.end();
}

bool configLoad(ssi_config_t &cfg) {
  prefs.begin("ssi", true);
  String d = prefs.getString("desired", "");
  uint32_t ver = prefs.getUInt("ver", 0);
  prefs.end();
  if (!d.length()) return false;
  JsonDocument doc;
  if (deserializeJson(doc, d) || !doc.is<JsonObject>()) return false;
  JsonDocument sink;
  applyDesired(doc.as<JsonObjectConst>(), cfg, sink.to<JsonObject>());   // same validation as a live update
  cfg.version = ver;
  return true;
}
