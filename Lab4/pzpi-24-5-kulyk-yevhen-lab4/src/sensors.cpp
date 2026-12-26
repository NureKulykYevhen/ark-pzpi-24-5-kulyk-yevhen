#include "sensors.h"

#include <Wire.h>

namespace {

/// Перетворення DS18B20 з роздільністю 12 розрядів триває до 750 мс.
constexpr uint64_t CONVERSION_MS = 800;

}  // namespace

void Sensors::begin() {
    Wire.begin(board::I2C_SDA, board::I2C_SCL);
    thermometer_.begin();
    thermometer_.setWaitForConversion(false);
    thermometer_.requestTemperatures();
    temperature_requested_ms_ = board::uptimeMs();
}

std::optional<core::Sample> Sensors::read(const core::Calibration& calibration) {
    updateTemperature();

    // Після обриву давач може втратити налаштування, тому його запускають знову.
    if (!is_ina226_ready_) is_ina226_ready_ = ina226_.begin(Wire);
    core::Sample sample;
    if (!is_ina226_ready_ || !ina226_.read(sample.voltage_v, sample.current_a)) {
        is_ina226_ready_ = false;
        voltage_filter_.reset();
        current_filter_.reset();
        return std::nullopt;
    }
    sample.uptime_ms = board::uptimeMs();
    sample.voltage_v = core::calibrate(voltage_filter_.apply(sample.voltage_v),
                                       calibration.voltage_gain, calibration.voltage_offset_v);
    sample.current_a = core::calibrate(current_filter_.apply(sample.current_a),
                                       calibration.current_gain, calibration.current_offset_a);
    sample.temperature_c = temperature_c_;
    return sample;
}

void Sensors::updateTemperature() {
    if (board::uptimeMs() - temperature_requested_ms_ < CONVERSION_MS) return;
    temperature_c_ = core::checkTemperature(thermometer_.getTempCByIndex(0));
    thermometer_.requestTemperatures();
    temperature_requested_ms_ = board::uptimeMs();
}
