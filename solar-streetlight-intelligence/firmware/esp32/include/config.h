#pragma once
#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "Create include/secrets.h from include/secrets.h.example"
#endif

// ---- pins (ESP32 DevKit v1) ----
#define PIN_I2C_SDA 21
#define PIN_I2C_SCL 22
#define PIN_LDR 34             // input-only ADC1 pin; LDR to 3.3 V, fixed resistor to GND
#define PIN_LED_GATE 25        // gate of a LOGIC-LEVEL N-MOSFET (low-side LED switch)
#define PIN_ONEWIRE_TEMP -1    // -1 = no temperature sensor fitted

// ---- INA219 ----
#define INA_ADDR_SOLAR 0x40
#define INA_ADDR_LOAD 0x41     // A0 jumper bridged on the second board
#define INA_SHUNT_OHM 0.1f
#define INA_CURRENT_LSB_A 0.0001f

// ---- timing ----
#define CONTROL_TICK_MS 1000
#define NET_TICK_MS 250
#define HTTP_TIMEOUT_MS 8000
#define WDT_TIMEOUT_S 30
#define SHADOW_POLL_MS 60000
#define BACKOFF_BASE_MS 2000
#define BACKOFF_MAX_MS 120000

// ---- buffering ----
#define RING_CAPACITY 480      // ~8 h at 60 s; RAM only: lost on power loss (no flash persistence in this build)
#define BATCH_MAX_READINGS 20
#define BODY_BYTES 12288

// ---- lighting ----
#define LED_PWM_HZ 5000
#define LED_PWM_BITS 10
#define NIGHT_DARK_BELOW 0.15f
#define NIGHT_LIGHT_ABOVE 0.30f
#define NIGHT_DEBOUNCE_MS 30000
#define TZ_OFFSET_S 19800      // IST; schedule hours from the server are local time

// ---- request signing (HMAC) ----
#define SSI_SIGN_REQUESTS 1
