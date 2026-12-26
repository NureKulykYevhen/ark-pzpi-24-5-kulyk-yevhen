#pragma once

#include <mutex>
#include <optional>

#include "measurement.h"
#include "record_queue.h"
#include "segment_files.h"
#include "settings.h"

/// Результат останнього передавання.
enum class LinkStatus {
    NOT_CONFIGURED,
    NO_WIFI,
    WAITING_FOR_CLOCK,
    ONLINE,
    SERVER_UNAVAILABLE,
    KEY_REJECTED,
    DATA_REJECTED,
};

/// Поточні показання для вебсторінки.
struct Readings {
    std::optional<core::Sample> sample;
    bool is_mains_present = true;
    uint32_t outliers = 0;
    bool is_session_active = false;
    double session_energy_wh = 0;
    uint32_t session_duration_s = 0;
};

/// Спільні дані завдань FreeRTOS. Звертатися до полів можна лише під м'ютексом.
struct DeviceState {
    explicit DeviceState(const core::BootId& boot_id) : queue(files, boot_id) {}

    std::mutex mutex;
    core::Settings settings;
    /// Збільшується після кожної зміни налаштувань.
    uint32_t settings_version = 0;
    Readings readings;
    SegmentFiles files;
    core::RecordQueue queue;
    bool is_clock_synchronized = false;
    LinkStatus link = LinkStatus::NOT_CONFIGURED;
    uint32_t last_sent_utc_s = 0;
    /// Позачергове передавання: зміна стану мережі або команда користувача.
    bool is_send_requested = false;
    /// До цього часу Wi-Fi не вимикається навіть у режимі економії.
    uint64_t portal_until_ms = 0;
};

using StateLock = std::lock_guard<std::mutex>;
