#include "ina219.h"
#include "ssi_core.h"

static const uint8_t REG_CONFIG = 0x00, REG_BUS = 0x02, REG_CURRENT = 0x04, REG_CAL = 0x05;
static const uint16_t CONFIG_32V_320MV_12BIT_CONT = 0x399F;

bool Ina219::writeReg(uint8_t reg, uint16_t val) {
  Wire.beginTransmission(addr_);
  Wire.write(reg); Wire.write((uint8_t)(val >> 8)); Wire.write((uint8_t)(val & 0xFF));
  return Wire.endTransmission() == 0;
}

bool Ina219::readReg(uint8_t reg, uint16_t &val) {
  Wire.beginTransmission(addr_);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom((int)addr_, 2) != 2) return false;
  val = ((uint16_t)Wire.read() << 8) | Wire.read();
  return true;
}

bool Ina219::begin(uint8_t addr, float shuntOhm, float currentLsbA) {
  addr_ = addr; lsb_ = currentLsbA;
  return writeReg(REG_CONFIG, CONFIG_32V_320MV_12BIT_CONT) && writeReg(REG_CAL, ssi_ina219_calibration(shuntOhm, currentLsbA));
}

bool Ina219::read(float &busV, float &currentA) {
  uint16_t bus, cur, cal;
  if (!readReg(REG_BUS, bus) || !readReg(REG_CURRENT, cur)) return false;
  if (bus & 0x0001) return false;                       // OVF: math overflow, do not trust current
  if (readReg(REG_CAL, cal) && cal == 0) { writeReg(REG_CAL, ssi_ina219_calibration(0.1f, lsb_)); return false; }   // chip reset: recalibrate
  busV = ssi_ina219_bus_v(bus);
  currentA = ssi_ina219_current_a((int16_t)cur, lsb_);
  return true;
}
