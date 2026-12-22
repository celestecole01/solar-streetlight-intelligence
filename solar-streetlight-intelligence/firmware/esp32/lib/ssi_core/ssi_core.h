/* Hardware-independent logic for the SSI node. Plain C99, no Arduino dependency, unit-tested on the host. */
#ifndef SSI_CORE_H
#define SSI_CORE_H
#include <math.h>
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif

/* ---------- hard electrical limits: remote configuration can never exceed these ---------- */
#define SSI_HARD_MAX_PWM 100.0f
#define SSI_HARD_MIN_CUTOFF_V 10.5f      /* lowest battery cutoff a remote update may set */
#define SSI_HARD_MAX_CUTOFF_V 14.0f
#define SSI_HARD_MAX_TEMP_C 80.0f        /* LED driver over-temperature cutoff (if a temp sensor is fitted) */
#define SSI_MAX_SLOTS 12

/* ---------- reading + ring buffer (RAM only; lost on power loss) ---------- */
typedef struct {
  uint32_t uptime_ms;      /* monotonic sample time; converted to UTC at send time */
  uint32_t seq;            /* per-boot sequence number */
  float solar_v, solar_i, battery_v, led_i;   /* NAN = not measured */
  float led_pwm_pct;
  float temp_c;            /* NAN if no sensor */
  uint8_t led_state;
  int8_t rssi_dbm;         /* 0 = unknown */
} ssi_reading_t;

typedef struct { ssi_reading_t *buf; size_t cap, head, count; uint32_t dropped; } ssi_ring_t;
void ssi_ring_init(ssi_ring_t *r, ssi_reading_t *storage, size_t cap);
void ssi_ring_push(ssi_ring_t *r, const ssi_reading_t *x);          /* overwrites the oldest when full */
const ssi_reading_t *ssi_ring_peek(const ssi_ring_t *r, size_t i);  /* 0 = oldest; NULL if out of range */
void ssi_ring_pop(ssi_ring_t *r, size_t n);

/* ---------- clock: maps uptime to UTC once NTP has synced ---------- */
typedef struct { int synced; int64_t epoch_ms_at_sync; uint32_t uptime_at_sync; } ssi_clock_t;
void ssi_clock_set(ssi_clock_t *c, int64_t epoch_ms_now, uint32_t uptime_ms_now);
int ssi_clock_to_epoch_ms(const ssi_clock_t *c, uint32_t uptime_ms, int64_t *out);   /* 0 if unsynced */
void ssi_format_iso8601(int64_t epoch_ms, char out[32]);                              /* YYYY-MM-DDTHH:MM:SS.mmmZ */
float ssi_local_hour(int64_t epoch_ms, int32_t tz_offset_s);

/* ---------- configuration (Device Shadow) ---------- */
typedef struct { float start_h, end_h, pwm; } ssi_slot_t;
typedef struct {
  uint32_t telemetry_interval_sec;
  float led_max_pwm_pct;
  float low_battery_cutoff_v;
  int maintenance_mode;
  ssi_slot_t slots[SSI_MAX_SLOTS]; size_t n_slots;
  float fallback_pwm;      /* used when no schedule applies or the clock is unsynced */
  uint32_t version;        /* last applied shadow version */
} ssi_config_t;
void ssi_config_defaults(ssi_config_t *c);
/* Each setter returns 0 on success, -1 if the value is outside what the node accepts. */
int ssi_config_set_interval(ssi_config_t *c, double v);
int ssi_config_set_max_pwm(ssi_config_t *c, double v);
int ssi_config_set_cutoff(ssi_config_t *c, double v);
int ssi_config_set_schedule(ssi_config_t *c, const ssi_slot_t *s, size_t n);
float ssi_schedule_pwm(const ssi_config_t *c, float local_hour, int *matched);

/* ---------- night detection with hysteresis + debounce ---------- */
typedef struct { float dark_below, light_above; uint32_t debounce_ms; int dark; uint32_t pending_since_ms; int pending; } ssi_night_t;
void ssi_night_init(ssi_night_t *n, float dark_below, float light_above, uint32_t debounce_ms, int start_dark);
int ssi_night_update(ssi_night_t *n, float ldr_norm, uint32_t now_ms);   /* returns 1 while dark */

/* ---------- safety and dimming decision ---------- */
typedef enum { SSI_REASON_OFF_DAYLIGHT = 0, SSI_REASON_SCHEDULE, SSI_REASON_FALLBACK, SSI_REASON_BATTERY_CUTOFF,
               SSI_REASON_OVER_TEMP, SSI_REASON_SENSOR_FAULT_LIMIT } ssi_reason_t;
typedef struct { float battery_v; int battery_valid; float temp_c; int clock_synced; float local_hour; int dark; } ssi_inputs_t;
typedef struct { int cutoff_active; } ssi_safety_t;      /* latched cutoff state (hysteresis) */
#define SSI_CUTOFF_RECOVER_V 0.4f                          /* battery must rise this far above cutoff to re-enable */
#define SSI_SENSOR_FAULT_PWM_CAP 30.0f                     /* conservative cap when the battery cannot be measured */
float ssi_decide_pwm(const ssi_config_t *c, ssi_safety_t *s, const ssi_inputs_t *in, ssi_reason_t *why);

/* ---------- sensor math and health ---------- */
float ssi_ina219_bus_v(uint16_t reg);                                  /* reg bits 15..3, 4 mV/LSB */
float ssi_ina219_shunt_mv(int16_t reg);                                /* 10 uV/LSB */
uint16_t ssi_ina219_calibration(float shunt_ohm, float current_lsb_a);  /* trunc(0.04096 / (lsb * R)) */
float ssi_ina219_current_a(int16_t reg, float current_lsb_a);
float ssi_ldr_norm(uint16_t adc, uint16_t adc_max);
typedef struct { uint8_t i2c_failures; uint8_t nan_count; float last; uint8_t same_count; } ssi_health_t;
void ssi_health_init(ssi_health_t *h);
void ssi_health_i2c(ssi_health_t *h, int ok);
int ssi_health_sample(ssi_health_t *h, float v, float lo, float hi);    /* returns 0 ok, else a SSI_FAULT_* code */
int ssi_health_faulted(const ssi_health_t *h);
#define SSI_FAULT_NAN 1
#define SSI_FAULT_RANGE 2
#define SSI_FAULT_FLATLINE 3
#define SSI_FLATLINE_SAMPLES 10
#define SSI_I2C_FAIL_LIMIT 5

/* ---------- networking helpers ---------- */
uint32_t ssi_backoff_ms(uint32_t attempt, uint32_t base_ms, uint32_t max_ms);     /* exponential, capped */
/* Build {"readings":[...]} from the ring. Includes only readings whose time can be converted to UTC; stops at the first
   that cannot. Returns JSON length (0 on overflow or nothing to send) and sets *included. */
size_t ssi_build_batch(char *out, size_t cap, const char *boot_id, const ssi_ring_t *r, size_t max_n,
                       const ssi_clock_t *clk, size_t *included);
void ssi_make_boot_id(char out[24], uint32_t random32, uint32_t boot_counter);

#ifdef __cplusplus
}
#endif
#endif
