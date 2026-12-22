#include <Arduino.h>
#include "config.h"
#include "led.h"

#if ESP_ARDUINO_VERSION_MAJOR >= 3
void ledBegin() { ledcAttach(PIN_LED_GATE, LED_PWM_HZ, LED_PWM_BITS); ledcWrite(PIN_LED_GATE, 0); }
static void writeDuty(uint32_t d) { ledcWrite(PIN_LED_GATE, d); }
#else
static const int CH = 0;
void ledBegin() { ledcSetup(CH, LED_PWM_HZ, LED_PWM_BITS); ledcAttachPin(PIN_LED_GATE, CH); ledcWrite(CH, 0); }
static void writeDuty(uint32_t d) { ledcWrite(CH, d); }
#endif

void ledSetPercent(float pct) {
  if (!(pct > 0.0f)) pct = 0.0f;          // also catches NaN: fail OFF
  if (pct > 100.0f) pct = 100.0f;
  writeDuty((uint32_t)(pct / 100.0f * ((1u << LED_PWM_BITS) - 1)));
}
