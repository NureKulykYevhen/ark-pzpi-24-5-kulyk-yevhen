#pragma once

#include "device_state.h"
#include "sensors.h"

/// Вимірює параметри джерела незалежно від стану зв'язку.
class Measuring {
public:
    explicit Measuring(DeviceState& state) : state_(state) {}

    void begin() { sensors_.begin(); }
    /// Виконує один цикл вимірювання та повертає паузу до наступного.
    uint32_t step();

private:
    struct Parameters {
        core::Calibration calibration;
        uint16_t sample_interval_ms;
        uint32_t record_interval_ms;
        float session_current_a;
        uint32_t session_hold_ms;
    };

    Parameters readParameters();
    void updateSession(const core::Sample& sample, const Parameters& parameters);
    void storeInterval(bool is_mains_present);
    void publish(const std::optional<core::Sample>& sample);

    /// V&S вимагає вимірювати щосекунди, тож довша пауза – це прогалина.
    static constexpr uint32_t MAX_GAP_MS = 3000;

    DeviceState& state_;
    Sensors sensors_;
    core::MainsDetector mains_;
    core::IntervalAggregator interval_{MAX_GAP_MS};
    core::SessionDetector session_;
    uint64_t interval_ends_ms_ = 0;
    /// Поточний інтервал треба передати, не чекаючи черги.
    bool is_urgent_ = false;
};
