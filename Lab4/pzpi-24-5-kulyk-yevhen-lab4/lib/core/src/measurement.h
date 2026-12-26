#pragma once

#include <array>
#include <cstddef>
#include <cstdint>
#include <optional>

#include "record.h"
#include "settings.h"

namespace core {

/// Одночасні показання давачів.
struct Sample {
    uint64_t uptime_ms = 0;
    float voltage_v = 0;
    float current_a = 0;
    std::optional<float> temperature_c;
    bool is_mains_present = false;

    float powerW() const { return voltage_v * current_a; }
};

/// Фільтр Гампеля: замінює викид медіаною останніх значень.
class OutlierFilter {
public:
    /// noise_floor – відхилення, яке завжди вважається звичайним шумом.
    explicit OutlierFilter(float noise_floor) : noise_floor_(noise_floor) {}

    float apply(float value);
    void reset() { count_ = next_ = 0; }
    uint32_t replacedCount() const { return replaced_; }

private:
    static constexpr size_t WINDOW = 5;
    /// Із меншої кількості значень викид не розпізнати.
    static constexpr size_t MIN_COUNT = 3;

    float noise_floor_;
    std::array<float, WINDOW> values_{};
    size_t next_ = 0;
    size_t count_ = 0;
    uint32_t replaced_ = 0;
};

float calibrate(float raw, float gain, float offset);

/// Перевіряє показання DS18B20 і відкидає його службові значення.
std::optional<float> checkTemperature(float value);

/// Стан електромережі за напругою адаптера на дільнику.
class MainsDetector {
public:
    /// Повертає true, коли підтверджено зміну стану.
    bool update(int divider_mv, uint64_t uptime_ms);
    bool isPresent() const { return is_present_; }

private:
    /// Між порогами стан не змінюється, тому шум не спричиняє хибних відключень.
    static constexpr int ON_MV = 2300;
    static constexpr int OFF_MV = 1500;
    static constexpr uint64_t HOLD_MS = 2000;

    bool is_present_ = true;
    bool is_known_ = false;
    std::optional<uint64_t> changing_since_ms_;
};

/// Усереднює показання за інтервал і обчислює енергію методом трапецій.
class IntervalAggregator {
public:
    /// Пауза, довша за max_gap_ms, не вважається виміряною.
    explicit IntervalAggregator(uint32_t max_gap_ms) : max_gap_ms_(max_gap_ms) {}

    void add(const Sample& sample);
    uint32_t coveredMs() const { return covered_ms_; }

    /// Завершує інтервал. Останнє показання стає початком наступного.
    std::optional<Record> finish();

    /// Енергія від останнього виклику add().
    double lastEnergyWs() const { return last_energy_ws_; }

private:
    void clear();

    uint32_t max_gap_ms_;
    std::optional<Sample> previous_;
    uint64_t started_ms_ = 0;
    uint32_t covered_ms_ = 0;
    double voltage_ms_ = 0;
    double current_ms_ = 0;
    double energy_ws_ = 0;
    double last_energy_ws_ = 0;
    double temperature_sum_ = 0;
    uint32_t temperature_count_ = 0;
};

/// Сеанс роботи навантаження: починається й завершується за порогом струму та часом.
class SessionDetector {
public:
    enum class Change { NONE, STARTED, FINISHED };

    Change update(const Sample& sample, double energy_ws, float threshold_a, uint32_t hold_ms);

    bool isActive() const { return is_active_; }
    double energyWh() const;
    uint32_t durationS() const;

private:
    /// Сеанс завершується за нижчого струму, ніж починається.
    static constexpr float STOP_RATIO = 0.8f;

    bool is_active_ = false;
    uint64_t started_ms_ = 0;
    uint64_t ended_ms_ = 0;
    double energy_ws_ = 0;
    /// Енергія, віддана після можливої, але ще не підтвердженої зміни стану.
    double pending_ws_ = 0;
    std::optional<uint64_t> changing_since_ms_;
};

}  // namespace core
