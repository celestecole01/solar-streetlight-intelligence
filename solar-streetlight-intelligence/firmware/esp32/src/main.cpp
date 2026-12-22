#include <Arduino.h>
#include <Preferences.h>
#include <Wire.h>
#include <esp_task_wdt.h>
#include "config.h"
#include "ina219.h"
#include "led.h"
#include "netlink.h"
#include "shadow.h"
#include "ssi_core.h"

// ----- state -----
ssi_clock_t g_clock = {0, 0, 0};
static ssi_config_t cfg;
static ssi_safety_t safety = {0};
static ssi_night_t night;
static ssi_ring_t ring;
static ssi_reading_t ringStore[RING_CAPACITY];
static ssi_health_t hBattery, hSolar;
static Ina219 inaSolar, inaLoad;
static char bootId[24];
static char body[BODY_BYTES];
static uint32_t seqNo = 0;

static float battV = NAN, solarV = NAN, solarI = NAN, ledI = NAN, ledPct = 0.0f;
static bool batteryValid = false;
static bool ledOn = false;
static uint32_t tControl = 0, tSample = 0, tNet = 0, tShadow = 0, tNextSend = 0, sendAttempt = 0;
static uint32_t sentTotal = 0, droppedBad = 0;

static void watchdogBegin() {
#if ESP_ARDUINO_VERSION_MAJOR >= 3
  esp_task_wdt_config_t c = {WDT_TIMEOUT_S * 1000u, 0, true};
  esp_task_wdt_reconfigure(&c);
#else
  esp_task_wdt_init(WDT_TIMEOUT_S, true);
#endif
  esp_task_wdt_add(NULL);
}

static void readBattery() {
  float v, i;
  bool ok = inaLoad.read(v, i);
  ssi_health_i2c(&hBattery, ok);
  if (ok) {
    int f = ssi_health_sample(&hBattery, v, 0.0f, 20.0f);
    // FLATLINE is only reported (server rule); it must not cap the LED because real batteries can read identically.
    if (f == SSI_FAULT_NAN || f == SSI_FAULT_RANGE) ok = false;
    else { battV = v; ledI = i; }
  }
  batteryValid = ok && !ssi_health_faulted(&hBattery);
  if (!ok) { battV = NAN; ledI = NAN; }
}

static void controlTick(uint32_t now) {
  readBattery();
  uint16_t raw = analogRead(PIN_LDR);
  int dark = ssi_night_update(&night, ssi_ldr_norm(raw, 4095), now);
  int64_t ep = 0;
  bool synced = ssi_clock_to_epoch_ms(&g_clock, now, &ep);
  ssi_inputs_t in = {battV, batteryValid ? 1 : 0, NAN, synced ? 1 : 0, synced ? ssi_local_hour(ep, TZ_OFFSET_S) : 0.0f, dark};
  ssi_reason_t why;
  ledPct = ssi_decide_pwm(&cfg, &safety, &in, &why);     // local safety rules always win over remote configuration
  ledSetPercent(ledPct);
  ledOn = ledPct > 0.0f;
}

static void sampleTick(uint32_t now) {
  float v, i;
  bool ok = inaSolar.read(v, i);
  ssi_health_i2c(&hSolar, ok);
  solarV = ok ? v : NAN; solarI = ok ? i : NAN;
  ssi_reading_t r = {};
  r.uptime_ms = now; r.seq = seqNo++;
  r.solar_v = solarV; r.solar_i = solarI; r.battery_v = battV; r.led_i = ledI;
  r.led_pwm_pct = ledPct; r.temp_c = NAN; r.led_state = ledOn ? 1 : 0; r.rssi_dbm = netRssi();
  ssi_ring_push(&ring, &r);                                // buffered even while offline
  Serial.printf("[sample] seq=%lu solar=%.2fV/%.3fA batt=%.3fV led=%.1f%% buffered=%u dropped=%lu\n", (unsigned long)r.seq,
                solarV, solarI, battV, ledPct, (unsigned)ring.count, (unsigned long)ring.dropped);
}

static void sendTick(uint32_t now) {
  if (!netOnline() || !netClockSynced() || ring.count == 0 || (int32_t)(now - tNextSend) < 0) return;
  size_t included = 0;
  size_t len = ssi_build_batch(body, sizeof body, bootId, &ring, BATCH_MAX_READINGS, &g_clock, &included);
  if (!len) return;
  HttpResult res = netPostBatch(body, len);
  if (res.code == 200) {
    ssi_ring_pop(&ring, included);                          // duplicates and per-reading rejects are also final: safe to drop
    sentTotal += included; sendAttempt = 0; tNextSend = now;
    Serial.printf("[net] sent %u readings (total %lu), %u still buffered\n", (unsigned)included, (unsigned long)sentTotal, (unsigned)ring.count);
  } else if (res.code == 400 || res.code == 413 || res.code == 422) {
    ssi_ring_pop(&ring, included);                          // permanently invalid: do not block the queue forever
    droppedBad += included; sendAttempt = 0;
    Serial.printf("[net] server rejected batch (%d); dropped %u readings\n", res.code, (unsigned)included);
  } else {                                                  // 401/429/5xx/transport error: keep data, back off
    sendAttempt++;
    tNextSend = now + ssi_backoff_ms(sendAttempt, BACKOFF_BASE_MS, BACKOFF_MAX_MS);
    Serial.printf("[net] send failed (%d); retry in %lu ms; %u buffered\n", res.code, (unsigned long)(tNextSend - now), (unsigned)ring.count);
  }
}

static void shadowTick(uint32_t now) {
  if (!netOnline() || (int32_t)(now - tShadow) < 0) return;
  tShadow = now + SHADOW_POLL_MS;
  String js, rep; uint32_t ver = 0;
  if (!netGetShadow(js)) return;
  ssi_config_t trial = cfg;                                  // apply atomically: keep the old config if anything is malformed
  if (!shadowApply(js, trial, rep, ver)) { Serial.println("[shadow] malformed response ignored"); return; }
  cfg = trial;
  HttpResult r = netPostShadowReport(rep);
  Serial.printf("[shadow] applied v%lu, report -> %d\n", (unsigned long)ver, r.code);
}

void setup() {
  Serial.begin(115200);
  delay(200);
  ledBegin();                                                // LED off first
  analogReadResolution(12);
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL);
  Wire.setTimeOut(50);
  ssi_config_defaults(&cfg);
  configLoad(cfg);                                           // last accepted shadow survives reboots: autonomous operation
  ssi_ring_init(&ring, ringStore, RING_CAPACITY);
  ssi_health_init(&hBattery); ssi_health_init(&hSolar);
  ssi_night_init(&night, NIGHT_DARK_BELOW, NIGHT_LIGHT_ABOVE, NIGHT_DEBOUNCE_MS, 0);
  Preferences p; p.begin("ssi", false);
  uint32_t boots = p.getUInt("boots", 0) + 1; p.putUInt("boots", boots); p.end();
  ssi_make_boot_id(bootId, esp_random(), boots);
  bool a = inaSolar.begin(INA_ADDR_SOLAR, INA_SHUNT_OHM, INA_CURRENT_LSB_A);
  bool b = inaLoad.begin(INA_ADDR_LOAD, INA_SHUNT_OHM, INA_CURRENT_LSB_A);
  Serial.printf("[boot] id=%s ina_solar=%s ina_load=%s config v%lu\n", bootId, a ? "ok" : "FAIL", b ? "ok" : "FAIL", (unsigned long)cfg.version);
  netBegin();
  watchdogBegin();
}

void loop() {
  esp_task_wdt_reset();
  uint32_t now = millis();
  if (now - tControl >= CONTROL_TICK_MS) { tControl = now; controlTick(now); }
  if (now - tSample >= cfg.telemetry_interval_sec * 1000UL) { tSample = now; sampleTick(now); }
  if (now - tNet >= NET_TICK_MS) { tNet = now; netTick(); sendTick(now); shadowTick(now); }
  delay(5);
}
