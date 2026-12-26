#include "measurement.h"

#include <algorithm>
#include <cmath>
#include <limits>

namespace core {

namespace {

constexpr double MS_PER_S = 1000.0;
constexpr double SECONDS_PER_HOUR = 3600.0;

template <size_t N>
float medianOf(std::array<float, N> values, size_t count) {
    const auto middle = values.begin() + count / 2;
    std::nth_element(values.begin(), middle, values.begin() + count);
    return *middle;
}

/// Округлює значення й утримує його в межах цілого типу.
template <typename T>
T toInteger(double value) {
    const double low = std::numeric_limits<T>::min();
    const double high = std::numeric_limits<T>::max();
    return static_cast<T>(std::lround(std::clamp(value, low, high)));
}

}  // namespace

float OutlierFilter::apply(float value) {
    // Для нормального розподілу σ ≈ 1,4826 · MAD.
    constexpr float SIGMA_PER_MAD = 1.4826f;
    constexpr float SIGMA_LIMIT = 3.0f;

    values_[next_] = value;
    next_ = (next_ + 1) % WINDOW;
    count_ = std::min(count_ + 1, WINDOW);
    if (count_ < MIN_COUNT) return value;

    const float median = medianOf(values_, count_);
    std::array<float, WINDOW> deviations;
    std::transform(values_.begin(), values_.end(), deviations.begin(),
                   [median](float item) { return std::fabs(item - median); });
    const float sigma = SIGMA_PER_MAD * medianOf(deviations, count_);
    if (std::fabs(value - median) <= std::max(SIGMA_LIMIT * sigma, noise_floor_)) return value;
    replaced_++;
    return median;
}

float calibrate(float raw, float gain, float offset) { return raw * gain + offset; }

std::optional<float> checkTemperature(float value) {
    // Давач повертає 85 °C, якщо після ввімкнення живлення ще не вимірював.
    constexpr float POWER_ON_C = 85.0f;
    constexpr float MIN_C = -55.0f;
    constexpr float MAX_C = 125.0f;
    if (!(value >= MIN_C && value <= MAX_C) || value == POWER_ON_C) return std::nullopt;
    return value;
}

bool MainsDetector::update(int divider_mv, uint64_t uptime_ms) {
    if (!is_known_) {
        is_known_ = true;
        is_present_ = divider_mv >= ON_MV;
        return false;
    }
    const bool is_changed = is_present_ ? divider_mv < OFF_MV : divider_mv >= ON_MV;
    if (!is_changed) {
        changing_since_ms_.reset();
        return false;
    }
    if (!changing_since_ms_) changing_since_ms_ = uptime_ms;
    if (uptime_ms - *changing_since_ms_ < HOLD_MS) return false;
    is_present_ = !is_present_;
    changing_since_ms_.reset();
    return true;
}

void IntervalAggregator::add(const Sample& sample) {
    last_energy_ws_ = 0;
    if (previous_) {
        const uint64_t gap_ms = sample.uptime_ms - previous_->uptime_ms;
        if (gap_ms <= max_gap_ms_) {
            const double half_s = gap_ms / MS_PER_S / 2;
            last_energy_ws_ = (previous_->powerW() + sample.powerW()) * half_s;
            energy_ws_ += last_energy_ws_;
            voltage_ms_ += (previous_->voltage_v + sample.voltage_v) * gap_ms / 2.0;
            current_ms_ += (previous_->current_a + sample.current_a) * gap_ms / 2.0;
            covered_ms_ += gap_ms;
        } else if (covered_ms_ == 0) {
            started_ms_ = sample.uptime_ms;
        }
    } else if (covered_ms_ == 0) {
        started_ms_ = sample.uptime_ms;
    }
    if (sample.temperature_c) {
        temperature_sum_ += *sample.temperature_c;
        temperature_count_++;
    }
    previous_ = sample;
}

std::optional<Record> IntervalAggregator::finish() {
    constexpr uint32_t MIN_COVERED_MS = 100;
    if (!previous_ || covered_ms_ < MIN_COVERED_MS) return std::nullopt;

    Record record;
    record.time_s = static_cast<uint32_t>(started_ms_ / 1000);
    record.duration_ds = toInteger<uint16_t>(covered_ms_ / 100.0);
    record.voltage_mv = toInteger<uint16_t>(voltage_ms_ / covered_ms_ * 1000);
    record.current_ma = toInteger<int16_t>(current_ms_ / covered_ms_ * 1000);
    // Середня потужність зберігає енергію інтервалу: P · t = E.
    record.power_mw = toInteger<int32_t>(energy_ws_ * MS_PER_S / covered_ms_ * 1000);
    if (temperature_count_ > 0) {
        record.temperature_centi =
            toInteger<int16_t>(temperature_sum_ / temperature_count_ * 100);
    }
    clear();
    return record;
}

void IntervalAggregator::clear() {
    started_ms_ = previous_->uptime_ms;
    covered_ms_ = 0;
    voltage_ms_ = current_ms_ = energy_ws_ = 0;
    temperature_sum_ = 0;
    temperature_count_ = 0;
}

SessionDetector::Change SessionDetector::update(const Sample& sample, double energy_ws,
                                                float threshold_a, uint32_t hold_ms) {
    const bool is_loaded = is_active_ ? sample.current_a >= threshold_a * STOP_RATIO
                                      : sample.current_a >= threshold_a;
    if (is_loaded == is_active_) {
        if (is_active_) {
            energy_ws_ += pending_ws_ + energy_ws;
            ended_ms_ = sample.uptime_ms;
        }
        pending_ws_ = 0;
        changing_since_ms_.reset();
        return Change::NONE;
    }

    if (changing_since_ms_) {
        pending_ws_ += energy_ws;
    } else {
        changing_since_ms_ = sample.uptime_ms;
    }
    if (sample.uptime_ms - *changing_since_ms_ < hold_ms) return Change::NONE;

    const uint64_t changed_ms = *changing_since_ms_;
    const double pending_ws = pending_ws_;
    changing_since_ms_.reset();
    pending_ws_ = 0;
    is_active_ = !is_active_;
    if (!is_active_) {
        ended_ms_ = changed_ms;
        return Change::FINISHED;
    }
    started_ms_ = changed_ms;
    ended_ms_ = sample.uptime_ms;
    energy_ws_ = pending_ws;
    return Change::STARTED;
}

double SessionDetector::energyWh() const { return energy_ws_ / SECONDS_PER_HOUR; }

uint32_t SessionDetector::durationS() const {
    return static_cast<uint32_t>((ended_ms_ - started_ms_) / 1000);
}

}  // namespace core
