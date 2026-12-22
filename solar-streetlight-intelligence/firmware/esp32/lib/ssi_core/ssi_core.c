#include "ssi_core.h"
#include <stdio.h>
#include <string.h>

/* ---------------- ring buffer ---------------- */
void ssi_ring_init(ssi_ring_t *r, ssi_reading_t *storage, size_t cap) {
  r->buf = storage; r->cap = cap; r->head = 0; r->count = 0; r->dropped = 0;
}
void ssi_ring_push(ssi_ring_t *r, const ssi_reading_t *x) {
  if (r->cap == 0) return;
  if (r->count == r->cap) { r->head = (r->head + 1) % r->cap; r->count--; r->dropped++; }
  r->buf[(r->head + r->count) % r->cap] = *x;
  r->count++;
}
const ssi_reading_t *ssi_ring_peek(const ssi_ring_t *r, size_t i) {
  return i < r->count ? &r->buf[(r->head + i) % r->cap] : NULL;
}
void ssi_ring_pop(ssi_ring_t *r, size_t n) {
  if (n > r->count) n = r->count;
  r->head = r->cap ? (r->head + n) % r->cap : 0;
  r->count -= n;
}

/* ---------------- clock ---------------- */
void ssi_clock_set(ssi_clock_t *c, int64_t epoch_ms_now, uint32_t uptime_ms_now) {
  c->synced = 1; c->epoch_ms_at_sync = epoch_ms_now; c->uptime_at_sync = uptime_ms_now;
}
int ssi_clock_to_epoch_ms(const ssi_clock_t *c, uint32_t uptime_ms, int64_t *out) {
  if (!c->synced) return 0;
  /* signed difference tolerates readings taken before the sync point and uint32 wrap (~49 days) */
  *out = c->epoch_ms_at_sync + (int64_t)(int32_t)(uptime_ms - c->uptime_at_sync);
  return 1;
}
void ssi_format_iso8601(int64_t epoch_ms, char out[32]) {
  int64_t s = epoch_ms / 1000; int ms = (int)(epoch_ms % 1000);
  if (ms < 0) { ms += 1000; s -= 1; }
  int64_t days = s / 86400; int64_t rem = s % 86400;
  if (rem < 0) { rem += 86400; days -= 1; }
  int64_t z = days + 719468, era = (z >= 0 ? z : z - 146096) / 146097;
  int64_t doe = z - era * 146097, yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
  int64_t y = yoe + era * 400, doy = doe - (365 * yoe + yoe / 4 - yoe / 100), mp = (5 * doy + 2) / 153;
  int d = (int)(doy - (153 * mp + 2) / 5 + 1), m = (int)(mp < 10 ? mp + 3 : mp - 9);
  if (m <= 2) y += 1;
  if (y < 0) y = 0;
  if (y > 9999) y = 9999;
  /* every field is bounded so the 24-char result always fits in 32 bytes */
  snprintf(out, 32, "%04d-%02d-%02dT%02d:%02d:%02d.%03dZ", (int)y, m % 100, d % 100, (int)(rem / 3600) % 100,
           (int)(rem % 3600 / 60) % 100, (int)(rem % 60) % 100, ms % 1000);
}
float ssi_local_hour(int64_t epoch_ms, int32_t tz_offset_s) {
  int64_t s = epoch_ms / 1000 + tz_offset_s; int64_t r = s % 86400; if (r < 0) r += 86400;
  return (float)r / 3600.0f;
}

/* ---------------- configuration ---------------- */
void ssi_config_defaults(ssi_config_t *c) {
  memset(c, 0, sizeof *c);
  c->telemetry_interval_sec = 60; c->led_max_pwm_pct = 100.0f; c->low_battery_cutoff_v = 11.2f;
  c->fallback_pwm = 50.0f; c->version = 0;
}
int ssi_config_set_interval(ssi_config_t *c, double v) {
  if (!(v >= 5 && v <= 3600) || v != (double)(uint32_t)v) return -1;
  c->telemetry_interval_sec = (uint32_t)v; return 0;
}
int ssi_config_set_max_pwm(ssi_config_t *c, double v) {
  if (!(v >= 0 && v <= SSI_HARD_MAX_PWM)) return -1;
  c->led_max_pwm_pct = (float)v; return 0;
}
int ssi_config_set_cutoff(ssi_config_t *c, double v) {
  if (!(v >= SSI_HARD_MIN_CUTOFF_V && v <= SSI_HARD_MAX_CUTOFF_V)) return -1;
  c->low_battery_cutoff_v = (float)v; return 0;
}
int ssi_config_set_schedule(ssi_config_t *c, const ssi_slot_t *s, size_t n) {
  if (n > SSI_MAX_SLOTS) return -1;
  for (size_t i = 0; i < n; i++)
    if (!(s[i].start_h >= 0 && s[i].start_h < 24 && s[i].end_h >= 0 && s[i].end_h <= 24 && s[i].pwm >= 0 && s[i].pwm <= 100)) return -1;
  for (size_t i = 0; i < n; i++) c->slots[i] = s[i];     /* all-or-nothing */
  c->n_slots = n; return 0;
}
float ssi_schedule_pwm(const ssi_config_t *c, float h, int *matched) {
  for (size_t i = 0; i < c->n_slots; i++) {
    float a = c->slots[i].start_h, b = c->slots[i].end_h;
    int in = (a < b) ? (h >= a && h < b) : (a > b ? (h >= a || h < b) : 0);
    if (in) { if (matched) *matched = 1; return c->slots[i].pwm; }
  }
  if (matched) *matched = 0;
  return 0.0f;
}

/* ---------------- night hysteresis ---------------- */
void ssi_night_init(ssi_night_t *n, float dark_below, float light_above, uint32_t debounce_ms, int start_dark) {
  n->dark_below = dark_below; n->light_above = light_above; n->debounce_ms = debounce_ms;
  n->dark = start_dark ? 1 : 0; n->pending = 0; n->pending_since_ms = 0;
}
int ssi_night_update(ssi_night_t *n, float ldr, uint32_t now) {
  int wants_change = n->dark ? (ldr > n->light_above) : (ldr < n->dark_below);
  if (!wants_change) { n->pending = 0; return n->dark; }
  if (!n->pending) { n->pending = 1; n->pending_since_ms = now; }
  else if ((uint32_t)(now - n->pending_since_ms) >= n->debounce_ms) { n->dark = !n->dark; n->pending = 0; }
  return n->dark;
}

/* ---------------- decision ---------------- */
float ssi_decide_pwm(const ssi_config_t *c, ssi_safety_t *s, const ssi_inputs_t *in, ssi_reason_t *why) {
  ssi_reason_t r = SSI_REASON_OFF_DAYLIGHT; float pwm = 0.0f;
  float cutoff = c->low_battery_cutoff_v < SSI_HARD_MIN_CUTOFF_V ? SSI_HARD_MIN_CUTOFF_V : c->low_battery_cutoff_v;
  if (in->battery_valid) {
    if (in->battery_v <= cutoff) s->cutoff_active = 1;
    else if (in->battery_v >= cutoff + SSI_CUTOFF_RECOVER_V) s->cutoff_active = 0;
  }
  if (!isnan(in->temp_c) && in->temp_c > SSI_HARD_MAX_TEMP_C) { if (why) *why = SSI_REASON_OVER_TEMP; return 0.0f; }
  if (s->cutoff_active) { if (why) *why = SSI_REASON_BATTERY_CUTOFF; return 0.0f; }
  if (!in->dark) { if (why) *why = SSI_REASON_OFF_DAYLIGHT; return 0.0f; }
  int matched = 0;
  if (in->clock_synced) pwm = ssi_schedule_pwm(c, in->local_hour, &matched);
  if (in->clock_synced && matched) r = SSI_REASON_SCHEDULE; else { pwm = c->fallback_pwm; r = SSI_REASON_FALLBACK; }
  float cap = c->led_max_pwm_pct < SSI_HARD_MAX_PWM ? c->led_max_pwm_pct : SSI_HARD_MAX_PWM;
  if (pwm > cap) pwm = cap;
  if (!in->battery_valid && pwm > SSI_SENSOR_FAULT_PWM_CAP) { pwm = SSI_SENSOR_FAULT_PWM_CAP; r = SSI_REASON_SENSOR_FAULT_LIMIT; }
  if (pwm < 0.0f) pwm = 0.0f;
  if (why) *why = r;
  return pwm;
}

/* ---------------- sensors ---------------- */
float ssi_ina219_bus_v(uint16_t reg) { return (float)(reg >> 3) * 0.004f; }
float ssi_ina219_shunt_mv(int16_t reg) { return (float)reg * 0.01f; }
uint16_t ssi_ina219_calibration(float shunt_ohm, float lsb) { return (uint16_t)(0.04096f / (lsb * shunt_ohm)); }
float ssi_ina219_current_a(int16_t reg, float lsb) { return (float)reg * lsb; }
float ssi_ldr_norm(uint16_t adc, uint16_t adc_max) { return adc_max ? (float)adc / (float)adc_max : 0.0f; }

void ssi_health_init(ssi_health_t *h) { memset(h, 0, sizeof *h); h->last = NAN; }
void ssi_health_i2c(ssi_health_t *h, int ok) { if (ok) h->i2c_failures = 0; else if (h->i2c_failures < 255) h->i2c_failures++; }
int ssi_health_sample(ssi_health_t *h, float v, float lo, float hi) {
  if (!isfinite(v)) { if (h->nan_count < 255) h->nan_count++; return SSI_FAULT_NAN; }
  h->nan_count = 0;
  int flat = (!isnan(h->last) && v == h->last);
  h->same_count = flat ? (uint8_t)(h->same_count < 255 ? h->same_count + 1 : 255) : 0;
  h->last = v;
  if (v < lo || v > hi) return SSI_FAULT_RANGE;
  if (h->same_count + 1 >= SSI_FLATLINE_SAMPLES) return SSI_FAULT_FLATLINE;
  return 0;
}
int ssi_health_faulted(const ssi_health_t *h) { return h->i2c_failures >= SSI_I2C_FAIL_LIMIT || h->nan_count >= 3; }

/* ---------------- networking helpers ---------------- */
uint32_t ssi_backoff_ms(uint32_t attempt, uint32_t base, uint32_t max) {
  if (attempt > 16) attempt = 16;
  uint64_t v = (uint64_t)base << attempt;
  return v > max ? max : (uint32_t)v;
}

void ssi_make_boot_id(char out[24], uint32_t random32, uint32_t counter) {
  snprintf(out, 24, "b%08lx-%lu", (unsigned long)random32, (unsigned long)counter);
}

static int num(char *out, size_t cap, size_t *pos, const char *name, float v, int digits) {
  int n;
  if (!isfinite(v)) n = snprintf(out + *pos, cap - *pos, ",\"%s\":null", name);
  else n = snprintf(out + *pos, cap - *pos, ",\"%s\":%.*f", name, digits, (double)v);
  if (n < 0 || (size_t)n >= cap - *pos) return 0;
  *pos += (size_t)n; return 1;
}

size_t ssi_build_batch(char *out, size_t cap, const char *boot_id, const ssi_ring_t *r, size_t max_n,
                       const ssi_clock_t *clk, size_t *included) {
  size_t pos = 0, inc = 0;
  int n = snprintf(out, cap, "{\"readings\":[");
  if (n < 0 || (size_t)n >= cap) { if (included) *included = 0; return 0; }
  pos = (size_t)n;
  for (size_t i = 0; i < max_n; i++) {
    const ssi_reading_t *x = ssi_ring_peek(r, i);
    int64_t ep;
    if (!x || !ssi_clock_to_epoch_ms(clk, x->uptime_ms, &ep)) break;
    char iso[32]; ssi_format_iso8601(ep, iso);
    size_t save = pos;
    n = snprintf(out + pos, cap - pos, "%s{\"boot_id\":\"%s\",\"sequence_no\":%lu,\"recorded_at\":\"%s\"",
                 inc ? "," : "", boot_id, (unsigned long)x->seq, iso);
    if (n < 0 || (size_t)n >= cap - pos) { pos = save; break; }
    pos += (size_t)n;
    float solar_w = (isfinite(x->solar_v) && isfinite(x->solar_i)) ? x->solar_v * x->solar_i : NAN;
    float led_w = (isfinite(x->led_i) && isfinite(x->battery_v)) ? x->led_i * x->battery_v : NAN;
    int ok = num(out, cap, &pos, "solar_v", x->solar_v, 3) && num(out, cap, &pos, "solar_i", x->solar_i, 4)
          && num(out, cap, &pos, "solar_w", solar_w, 3) && num(out, cap, &pos, "battery_v", x->battery_v, 3)
          && num(out, cap, &pos, "led_i", x->led_i, 4) && num(out, cap, &pos, "led_w", led_w, 3)
          && num(out, cap, &pos, "led_pwm_pct", x->led_pwm_pct, 1) && num(out, cap, &pos, "temp_c", x->temp_c, 2);
    if (ok) {
      n = snprintf(out + pos, cap - pos, ",\"led_state\":%s", x->led_state ? "true" : "false");
      ok = n >= 0 && (size_t)n < cap - pos; if (ok) pos += (size_t)n;
    }
    if (ok) {
      n = x->rssi_dbm ? snprintf(out + pos, cap - pos, ",\"rssi_dbm\":%d}", x->rssi_dbm) : snprintf(out + pos, cap - pos, ",\"rssi_dbm\":null}");
      ok = n >= 0 && (size_t)n < cap - pos; if (ok) pos += (size_t)n;
    }
    if (!ok) { pos = save; break; }
    inc++;
  }
  if (inc == 0 || cap - pos < 3) { if (included) *included = 0; return 0; }
  out[pos++] = ']'; out[pos++] = '}'; out[pos] = 0;
  if (included) *included = inc;
  return pos;
}
