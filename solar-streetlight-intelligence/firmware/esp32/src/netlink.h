#pragma once
#include <Arduino.h>

struct HttpResult { int code; };      // <0 = transport error
void netBegin();
void netTick();                       // non-blocking WiFi + NTP state machine
bool netOnline();
bool netClockSynced();
int8_t netRssi();
HttpResult netPostBatch(const char *body, size_t len);
bool netGetShadow(String &jsonOut);
HttpResult netPostShadowReport(const String &json);
