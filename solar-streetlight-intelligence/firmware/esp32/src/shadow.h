#pragma once
#include <Arduino.h>
#include "ssi_core.h"

// Applies a GET /device/shadow response to cfg. Returns the JSON body for POST /device/shadow/report,
// containing only the keys the node accepted (rejected keys stay in the server-side delta).
bool shadowApply(const String &shadowJson, ssi_config_t &cfg, String &reportJson, uint32_t &version);
void configSave(const ssi_config_t &cfg, const String &desiredJson);
bool configLoad(ssi_config_t &cfg);
