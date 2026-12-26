#include "measuring.h"

#include "board.h"

namespace {

/// Перший запис після зміни стану мережі коротший, щоб сервер дізнався про неї швидше.
constexpr uint32_t URGENT_INTERVAL_MS = 1000;

}  // namespace

uint32_t Measuring::step() {
    const Parameters parameters = readParameters();
    const bool was_mains_present = mains_.isPresent();
    const bool is_mains_changed = mains_.update(sensors_.mainsMillivolts(), board::uptimeMs());

    std::optional<core::Sample> sample = sensors_.read(parameters.calibration);
    if (sample) {
        sample->is_mains_present = mains_.isPresent();
        interval_.add(*sample);
        updateSession(*sample, parameters);
    }

    const uint64_t now_ms = board::uptimeMs();
    if (interval_ends_ms_ == 0) interval_ends_ms_ = now_ms + parameters.record_interval_ms;
    if (is_mains_changed) {
        // Один запис не повинен охоплювати час і з мережею, і без неї.
        storeInterval(was_mains_present);
        interval_ends_ms_ = now_ms + URGENT_INTERVAL_MS;
        is_urgent_ = true;
        Serial.printf("[мережа] %s\r\n", mains_.isPresent() ? "напруга відновилася" : "відключення");
    } else if (now_ms >= interval_ends_ms_) {
        storeInterval(mains_.isPresent());
        interval_ends_ms_ = now_ms + parameters.record_interval_ms;
        if (is_urgent_) {
            is_urgent_ = false;
            StateLock lock(state_.mutex);
            state_.is_send_requested = true;
        }
    }
    publish(sample);
    return parameters.sample_interval_ms;
}

Measuring::Parameters Measuring::readParameters() {
    StateLock lock(state_.mutex);
    const core::Settings& settings = state_.settings;
    return {settings.calibration, settings.sample_interval_ms,
            settings.record_interval_s * 1000u, settings.session_current_a,
            settings.session_hold_s * 1000u};
}

void Measuring::updateSession(const core::Sample& sample, const Parameters& parameters) {
    using Change = core::SessionDetector::Change;
    const Change change = session_.update(sample, interval_.lastEnergyWs(),
                                          parameters.session_current_a, parameters.session_hold_ms);
    if (change == Change::STARTED) Serial.println("[сеанс] розпочато");
    if (change == Change::FINISHED) {
        Serial.printf("[сеанс] завершено: %u с, %.3f Вт·год\r\n",
                      static_cast<unsigned>(session_.durationS()), session_.energyWh());
    }
}

void Measuring::storeInterval(bool is_mains_present) {
    std::optional<core::Record> record = interval_.finish();
    if (!record) return;
    record->set(core::Record::MAINS_PRESENT, is_mains_present);

    StateLock lock(state_.mutex);
    if (state_.is_clock_synchronized) {
        record->time_s += time(nullptr) - board::uptimeMs() / 1000;
    } else {
        record->set(core::Record::TIME_IS_UPTIME, true);
    }
    const bool is_stored = state_.queue.push(*record);
    Serial.printf("[запис] %.1f с: %.2f В, %.3f А, %.2f Вт, мережа %s, у буфері %u%s\r\n",
                  record->duration_ds / 10.0, record->voltage_mv / 1000.0,
                  record->current_ma / 1000.0, record->power_mw / 1000.0,
                  is_mains_present ? "є" : "відсутня", static_cast<unsigned>(state_.queue.size()),
                  is_stored ? "" : ", ПОМИЛКА ЗАПИСУ");
}

void Measuring::publish(const std::optional<core::Sample>& sample) {
    StateLock lock(state_.mutex);
    Readings& readings = state_.readings;
    if (readings.sample.has_value() != sample.has_value()) {
        Serial.printf("[давач] INA226 %s\r\n", sample ? "працює" : "не відповідає");
    }
    readings.sample = sample;
    readings.is_mains_present = mains_.isPresent();
    readings.outliers = sensors_.outlierCount();
    readings.is_session_active = session_.isActive();
    readings.session_energy_wh = session_.energyWh();
    readings.session_duration_s = session_.durationS();
}
