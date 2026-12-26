#include "ina226.h"

namespace {

constexpr uint8_t I2C_ADDRESS = 0x40;
constexpr float SHUNT_OHM = 0.02f;
constexpr float SHUNT_LSB_V = 2.5e-6f;
constexpr float BUS_LSB_V = 1.25e-3f;

enum Register : uint8_t {
    CONFIG = 0x00,
    SHUNT_VOLTAGE = 0x01,
    BUS_VOLTAGE = 0x02,
    MANUFACTURER_ID = 0xFE,
};

constexpr uint16_t TEXAS_INSTRUMENTS = 0x5449;
/// Безперервне вимірювання: середнє з 64 перетворень по 1,1 мс.
constexpr uint16_t CONTINUOUS_AVERAGE_64 = 0x4727;

}  // namespace

bool Ina226::begin(TwoWire& wire) {
    wire_ = &wire;
    uint16_t manufacturer = 0;
    return readRegister(MANUFACTURER_ID, manufacturer) && manufacturer == TEXAS_INSTRUMENTS &&
           writeRegister(CONFIG, CONTINUOUS_AVERAGE_64);
}

bool Ina226::read(float& voltage_v, float& current_a) {
    uint16_t shunt = 0;
    uint16_t bus = 0;
    if (!readRegister(SHUNT_VOLTAGE, shunt) || !readRegister(BUS_VOLTAGE, bus)) return false;
    // Регістр шунта містить число зі знаком: струм може текти у зворотному напрямку.
    current_a = static_cast<int16_t>(shunt) * SHUNT_LSB_V / SHUNT_OHM;
    voltage_v = bus * BUS_LSB_V;
    return true;
}

bool Ina226::writeRegister(uint8_t address, uint16_t value) {
    wire_->beginTransmission(I2C_ADDRESS);
    wire_->write(address);
    wire_->write(static_cast<uint8_t>(value >> 8));
    wire_->write(static_cast<uint8_t>(value & 0xFF));
    return wire_->endTransmission() == 0;
}

bool Ina226::readRegister(uint8_t address, uint16_t& value) {
    constexpr uint8_t REGISTER_SIZE = 2;
    wire_->beginTransmission(I2C_ADDRESS);
    wire_->write(address);
    if (wire_->endTransmission() != 0) return false;
    if (wire_->requestFrom(I2C_ADDRESS, REGISTER_SIZE) != REGISTER_SIZE) return false;
    value = static_cast<uint16_t>(wire_->read() << 8);
    value |= static_cast<uint16_t>(wire_->read());
    return true;
}
