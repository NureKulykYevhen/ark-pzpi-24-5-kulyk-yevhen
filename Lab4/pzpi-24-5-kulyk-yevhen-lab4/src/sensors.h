#pragma once

#include <DallasTemperature.h>
#include <OneWire.h>

#include <optional>

#include "board.h"
#include "ina226.h"
#include "measurement.h"

/// Зчитує давачі, відкидає викиди та застосовує калібрування.
class Sensors {
public:
    void begin();

    /// Повертає std::nullopt, якщо INA226 не відповідає.
    std::optional<core::Sample> read(const core::Calibration& calibration);

    int mainsMillivolts() const { return analogReadMilliVolts(board::MAINS_DIVIDER); }
    uint32_t outlierCount() const {
        return voltage_filter_.replacedCount() + current_filter_.replacedCount();
    }

private:
    void updateTemperature();

    Ina226 ina226_;
    bool is_ina226_ready_ = false;
    OneWire one_wire_{board::TEMPERATURE};
    DallasTemperature thermometer_{&one_wire_};
    uint64_t temperature_requested_ms_ = 0;
    std::optional<float> temperature_c_;
    core::OutlierFilter voltage_filter_{0.05f};
    core::OutlierFilter current_filter_{0.05f};
};
