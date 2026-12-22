/* Host unit tests: `make -C firmware/esp32/test/native test`. Not a hardware test. */
#include <math.h>
#include <stdio.h>
#include <string.h>
#include "ssi_core.h"
#include "ssi_sha256.h"

static int failures = 0, checks = 0;
#define CHECK(c) do { checks++; if (!(c)) { failures++; printf("FAIL %s:%d: %s\n", __FILE__, __LINE__, #c); } } while (0)
#define NEAR(a, b, e) CHECK(fabs((double)(a) - (double)(b)) <= (e))

static void test_sha_hmac(void) {
  char hex[65]; uint8_t d[32];
  ssi_sha256("abc", 3, d); ssi_hex(d, 32, hex);
  CHECK(strcmp(hex, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad") == 0);
  ssi_sha256("", 0, d); ssi_hex(d, 32, hex);
  CHECK(strcmp(hex, "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855") == 0);
  ssi_hmac_t h; ssi_hmac_init(&h, "Jefe", 4); ssi_hmac_update(&h, "what do ya want ", 16); ssi_hmac_update(&h, "for nothing?", 12);
  ssi_hmac_final(&h, d); ssi_hex(d, 32, hex);
  CHECK(strcmp(hex, "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843") == 0);
  char big[200]; memset(big, 'a', sizeof big);           /* multi-block + key longer than block size */
  uint8_t key[131]; memset(key, 0xaa, sizeof key);
  ssi_hmac_init(&h, key, sizeof key); ssi_hmac_update(&h, "Test Using Larger Than Block-Size Key - Hash Key First", 54);
  ssi_hmac_final(&h, d); ssi_hex(d, 32, hex);
  CHECK(strcmp(hex, "60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54") == 0);
}

static void test_ring(void) {
  ssi_reading_t st[4]; ssi_ring_t r; ssi_ring_init(&r, st, 4);
  for (uint32_t i = 0; i < 6; i++) { ssi_reading_t x = {0}; x.seq = i; ssi_ring_push(&r, &x); }
  CHECK(r.count == 4 && r.dropped == 2);
  CHECK(ssi_ring_peek(&r, 0)->seq == 2 && ssi_ring_peek(&r, 3)->seq == 5 && ssi_ring_peek(&r, 4) == NULL);
  ssi_ring_pop(&r, 2); CHECK(r.count == 2 && ssi_ring_peek(&r, 0)->seq == 4);
  ssi_ring_pop(&r, 99); CHECK(r.count == 0 && ssi_ring_peek(&r, 0) == NULL);
  ssi_reading_t y = {0}; y.seq = 9; ssi_ring_push(&r, &y); CHECK(ssi_ring_peek(&r, 0)->seq == 9);
}

static void test_clock_time(void) {
  char iso[32]; ssi_format_iso8601(0, iso); CHECK(strcmp(iso, "1970-01-01T00:00:00.000Z") == 0);
  ssi_format_iso8601(1782000000123LL, iso); CHECK(strcmp(iso, "2026-06-21T00:00:00.123Z") == 0);
  ssi_format_iso8601(951782400000LL, iso); CHECK(strcmp(iso, "2000-02-29T00:00:00.000Z") == 0);      /* leap day */
  ssi_format_iso8601(4102444799999LL, iso); CHECK(strcmp(iso, "2099-12-31T23:59:59.999Z") == 0);
  ssi_clock_t c = {0}; int64_t ep;
  CHECK(!ssi_clock_to_epoch_ms(&c, 1000, &ep));
  ssi_clock_set(&c, 1000000, 5000);
  CHECK(ssi_clock_to_epoch_ms(&c, 8000, &ep) && ep == 1003000);
  CHECK(ssi_clock_to_epoch_ms(&c, 2000, &ep) && ep == 997000);         /* reading taken before sync */
  CHECK(ssi_clock_to_epoch_ms(&c, 4u, &ep) && ep == 1000000 + (int64_t)(int32_t)(4u - 5000u));
  NEAR(ssi_local_hour(0, 19800), 5.5, 1e-4);
  NEAR(ssi_local_hour(86400000LL - 1000, 19800), 5.5 - 1.0 / 3600, 1e-3);
  NEAR(ssi_local_hour(0, -3600), 23.0, 1e-4);
}

static void test_config(void) {
  ssi_config_t c; ssi_config_defaults(&c);
  CHECK(ssi_config_set_interval(&c, 30) == 0 && c.telemetry_interval_sec == 30);
  CHECK(ssi_config_set_interval(&c, 4) == -1 && ssi_config_set_interval(&c, 3601) == -1 && ssi_config_set_interval(&c, 10.5) == -1 && c.telemetry_interval_sec == 30);
  CHECK(ssi_config_set_max_pwm(&c, 70) == 0 && ssi_config_set_max_pwm(&c, 101) == -1 && ssi_config_set_max_pwm(&c, NAN) == -1);
  CHECK(ssi_config_set_cutoff(&c, 11.0) == 0);
  CHECK(ssi_config_set_cutoff(&c, 9.0) == -1);          /* server allows 9-14 V; the node refuses to go below its hard floor */
  CHECK(ssi_config_set_cutoff(&c, 14.5) == -1 && c.low_battery_cutoff_v == 11.0f);
  ssi_slot_t ok[2] = {{18, 22, 80}, {22, 2, 40}}; ssi_slot_t bad[2] = {{18, 22, 80}, {22, 2, 140}};
  CHECK(ssi_config_set_schedule(&c, ok, 2) == 0 && c.n_slots == 2);
  CHECK(ssi_config_set_schedule(&c, bad, 2) == -1 && c.n_slots == 2 && c.slots[1].pwm == 40);   /* all-or-nothing */
  ssi_slot_t many[13] = {{0}}; CHECK(ssi_config_set_schedule(&c, many, 13) == -1);
  int m; NEAR(ssi_schedule_pwm(&c, 19.0f, &m), 80, 1e-6); CHECK(m);
  NEAR(ssi_schedule_pwm(&c, 23.5f, &m), 40, 1e-6); NEAR(ssi_schedule_pwm(&c, 1.0f, &m), 40, 1e-6); CHECK(m);   /* wraps midnight */
  ssi_schedule_pwm(&c, 12.0f, &m); CHECK(!m);
}

static void test_night(void) {
  ssi_night_t n; ssi_night_init(&n, 0.15f, 0.30f, 5000, 0);
  CHECK(!ssi_night_update(&n, 0.10f, 0));            /* dusk starts, debounce running */
  CHECK(!ssi_night_update(&n, 0.10f, 4000));
  CHECK(ssi_night_update(&n, 0.10f, 5000));          /* now dark */
  CHECK(ssi_night_update(&n, 0.20f, 6000) && ssi_night_update(&n, 0.25f, 99000));   /* between thresholds: hysteresis keeps dark */
  CHECK(ssi_night_update(&n, 0.50f, 100000));        /* bright, debouncing */
  CHECK(ssi_night_update(&n, 0.10f, 102000));        /* flicker back to dark resets the timer */
  CHECK(ssi_night_update(&n, 0.50f, 103000) && ssi_night_update(&n, 0.50f, 107000));
  CHECK(!ssi_night_update(&n, 0.50f, 108000));       /* 5 s of continuous light -> day */
  ssi_night_t w; ssi_night_init(&w, 0.15f, 0.30f, 1000, 0);
  ssi_night_update(&w, 0.0f, 4294960000u); CHECK(ssi_night_update(&w, 0.0f, 4294960000u + 1500u));   /* uint32 wrap safe */
}

static ssi_inputs_t in(float v, int valid, int dark, float hour, int synced) {
  ssi_inputs_t i = {v, valid, NAN, synced, hour, dark}; return i;
}

static void test_decision(void) {
  ssi_config_t c; ssi_config_defaults(&c); ssi_slot_t s[1] = {{18, 24, 80}}; ssi_config_set_schedule(&c, s, 1);
  ssi_safety_t sf = {0}; ssi_reason_t why; ssi_inputs_t i;
  i = in(12.5f, 1, 0, 19, 1); NEAR(ssi_decide_pwm(&c, &sf, &i, &why), 0, 1e-6); CHECK(why == SSI_REASON_OFF_DAYLIGHT);
  i = in(12.5f, 1, 1, 19, 1); NEAR(ssi_decide_pwm(&c, &sf, &i, &why), 80, 1e-6); CHECK(why == SSI_REASON_SCHEDULE);
  i = in(12.5f, 1, 1, 3, 1); NEAR(ssi_decide_pwm(&c, &sf, &i, &why), 50, 1e-6); CHECK(why == SSI_REASON_FALLBACK);     /* no slot matches */
  i = in(12.5f, 1, 1, 19, 0); NEAR(ssi_decide_pwm(&c, &sf, &i, &why), 50, 1e-6); CHECK(why == SSI_REASON_FALLBACK);    /* clock unsynced */
  ssi_config_set_max_pwm(&c, 60);
  i = in(12.5f, 1, 1, 19, 1); NEAR(ssi_decide_pwm(&c, &sf, &i, &why), 60, 1e-6);                                      /* remote cap applied */
  /* battery cutoff latches with hysteresis and beats the schedule */
  i = in(11.1f, 1, 1, 19, 1); NEAR(ssi_decide_pwm(&c, &sf, &i, &why), 0, 1e-6); CHECK(why == SSI_REASON_BATTERY_CUTOFF);
  i = in(11.4f, 1, 1, 19, 1); NEAR(ssi_decide_pwm(&c, &sf, &i, &why), 0, 1e-6);          /* above cutoff but inside recovery band */
  i = in(11.7f, 1, 1, 19, 1); NEAR(ssi_decide_pwm(&c, &sf, &i, &why), 60, 1e-6);         /* recovered */
  /* a remote cutoff below the hard floor can never be applied, and even a corrupted config is clamped */
  ssi_config_t bad = c; bad.low_battery_cutoff_v = 5.0f; ssi_safety_t s2 = {0};
  i = in(10.4f, 1, 1, 19, 1); NEAR(ssi_decide_pwm(&bad, &s2, &i, &why), 0, 1e-6); CHECK(why == SSI_REASON_BATTERY_CUTOFF);
  /* battery sensor failure: conservative cap, never full brightness */
  ssi_safety_t s3 = {0}; ssi_config_set_max_pwm(&c, 100);
  i = in(NAN, 0, 1, 19, 1); NEAR(ssi_decide_pwm(&c, &s3, &i, &why), SSI_SENSOR_FAULT_PWM_CAP, 1e-6); CHECK(why == SSI_REASON_SENSOR_FAULT_LIMIT);
  /* over-temperature beats everything */
  i = in(12.8f, 1, 1, 19, 1); i.temp_c = 90.0f; NEAR(ssi_decide_pwm(&c, &s3, &i, &why), 0, 1e-6); CHECK(why == SSI_REASON_OVER_TEMP);
  /* output is always inside [0, 100] for a sweep of inputs */
  for (int d = 0; d < 2; d++) for (float v = 9; v < 15; v += 0.25f) for (float h = 0; h < 24; h += 1.5f) {
    ssi_safety_t z = {0}; ssi_inputs_t q = in(v, 1, d, h, 1); float p = ssi_decide_pwm(&c, &z, &q, &why); CHECK(p >= 0 && p <= 100);
  }
}

static void test_sensors(void) {
  NEAR(ssi_ina219_bus_v((uint16_t)(3000 << 3)), 12.0, 1e-4);              /* 3000 * 4 mV */
  NEAR(ssi_ina219_shunt_mv(1000), 10.0, 1e-4);
  CHECK(ssi_ina219_calibration(0.1f, 0.001f) == 409);                    /* 0.04096 / (0.001*0.1) = 409.6 -> 409 */
  NEAR(ssi_ina219_current_a(500, 0.001f), 0.5, 1e-6);
  NEAR(ssi_ldr_norm(2048, 4095), 0.5, 2e-3); NEAR(ssi_ldr_norm(5, 0), 0, 1e-9);
  ssi_health_t h; ssi_health_init(&h);
  CHECK(ssi_health_sample(&h, 12.5f, 0, 20) == 0 && ssi_health_sample(&h, 12.6f, 0, 20) == 0);
  CHECK(ssi_health_sample(&h, NAN, 0, 20) == SSI_FAULT_NAN && ssi_health_sample(&h, 99.0f, 0, 20) == SSI_FAULT_RANGE);
  ssi_health_init(&h); int last = 0; for (int i = 0; i < SSI_FLATLINE_SAMPLES; i++) last = ssi_health_sample(&h, 12.5f, 0, 20);
  CHECK(last == SSI_FAULT_FLATLINE);
  CHECK(ssi_health_sample(&h, 12.51f, 0, 20) == 0);                        /* any change clears flatline */
  ssi_health_init(&h); for (int i = 0; i < SSI_I2C_FAIL_LIMIT - 1; i++) ssi_health_i2c(&h, 0);
  CHECK(!ssi_health_faulted(&h)); ssi_health_i2c(&h, 0); CHECK(ssi_health_faulted(&h)); ssi_health_i2c(&h, 1); CHECK(!ssi_health_faulted(&h));
}

static void test_backoff_bootid(void) {
  CHECK(ssi_backoff_ms(0, 1000, 60000) == 1000 && ssi_backoff_ms(3, 1000, 60000) == 8000);
  CHECK(ssi_backoff_ms(10, 1000, 60000) == 60000 && ssi_backoff_ms(4000000, 1000, 60000) == 60000);
  char id[24]; ssi_make_boot_id(id, 0xdeadbeef, 42); CHECK(strcmp(id, "bdeadbeef-42") == 0);
}

static void test_batch(void) {
  ssi_reading_t st[8]; ssi_ring_t r; ssi_ring_init(&r, st, 8); ssi_clock_t clk = {0};
  for (uint32_t i = 0; i < 3; i++) {
    ssi_reading_t x = {0}; x.uptime_ms = 1000 * (i + 1); x.seq = i; x.solar_v = 18.0f; x.solar_i = 0.5f; x.battery_v = 12.6f;
    x.led_i = NAN; x.led_pwm_pct = 0; x.temp_c = NAN; x.rssi_dbm = -61; ssi_ring_push(&r, &x);
  }
  char out[2048]; size_t inc = 99;
  CHECK(ssi_build_batch(out, sizeof out, "bX-1", &r, 10, &clk, &inc) == 0 && inc == 0);       /* unsynced: nothing is sent, nothing is lost */
  CHECK(r.count == 3);
  ssi_clock_set(&clk, 1782000000000LL, 2000);
  size_t n = ssi_build_batch(out, sizeof out, "bX-1", &r, 10, &clk, &inc);
  CHECK(n > 0 && inc == 3 && strlen(out) == n);
  CHECK(strstr(out, "\"sequence_no\":0") && strstr(out, "\"led_i\":null") && strstr(out, "\"temp_c\":null") && !strstr(out, "nan"));
  CHECK(strstr(out, "\"solar_w\":9.000") != NULL);
  n = ssi_build_batch(out, 200, "bX-1", &r, 10, &clk, &inc);                                  /* small buffer: partial batch, still valid JSON */
  CHECK((n == 0 && inc == 0) || (inc >= 1 && inc < 3 && out[n - 1] == '}' && out[n - 2] == ']'));
  CHECK(ssi_build_batch(out, 10, "bX-1", &r, 10, &clk, &inc) == 0);                           /* far too small: refuses, no overrun */
  ssi_build_batch(out, sizeof out, "bX-1", &r, 2, &clk, &inc); CHECK(inc == 2);
}

int main(int argc, char **argv) {
  test_sha_hmac(); test_ring(); test_clock_time(); test_config(); test_night(); test_decision(); test_sensors(); test_backoff_bootid(); test_batch();
  if (argc > 1 && strcmp(argv[1], "emit") == 0) {     /* used by the Python cross-check tests */
    ssi_reading_t st[4]; ssi_ring_t r; ssi_ring_init(&r, st, 4); ssi_clock_t clk = {0}; ssi_clock_set(&clk, 1782000000000LL, 0);
    ssi_reading_t x = {0}; x.uptime_ms = 500; x.seq = 7; x.solar_v = 18.2f; x.solar_i = 0.61f; x.battery_v = 12.55f; x.led_i = 0.4f;
    x.led_pwm_pct = 80; x.temp_c = NAN; x.led_state = 1; x.rssi_dbm = -58; ssi_ring_push(&r, &x);
    char out[1024]; size_t inc; ssi_build_batch(out, sizeof out, "bcafe0001-3", &r, 4, &clk, &inc);
    char key[65], sig[65]; ssi_derive_signing_key("ssi_testkey", key); ssi_sign_body(key, 1782000123u, out, strlen(out), sig);
    printf("BODY %s\nKEY %s\nSIG %s\n", out, key, sig);
    return 0;
  }
  printf("%d checks, %d failures\n", checks, failures);
  return failures ? 1 : 0;
}
