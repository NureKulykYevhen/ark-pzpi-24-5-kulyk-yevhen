#pragma once

#include <Arduino.h>
#include <Wire.h>

/// Давач напруги та струму INA226 із шунтом 0,02 Ом.
class Ina226 {
public:
    bool begin(TwoWire& wire);
    bool read(float& voltage_v, float& current_a);

private:
    bool writeRegister(uint8_t address, uint16_t value);
    bool readRegister(uint8_t address, uint16_t& value);

    TwoWire* wire_ = nullptr;
};
