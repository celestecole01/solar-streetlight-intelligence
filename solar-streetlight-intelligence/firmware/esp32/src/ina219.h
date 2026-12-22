#pragma once
#include <Arduino.h>
#include <Wire.h>

class Ina219 {
 public:
  bool begin(uint8_t addr, float shuntOhm, float currentLsbA);
  bool read(float &busV, float &currentA);     // false on I2C error or math overflow
 private:
  bool writeReg(uint8_t reg, uint16_t val);
  bool readReg(uint8_t reg, uint16_t &val);
  uint8_t addr_ = 0;
  float lsb_ = 0.0001f;
};
