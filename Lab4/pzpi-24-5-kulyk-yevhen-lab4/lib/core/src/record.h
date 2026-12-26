#pragma once

#include <array>
#include <cstddef>
#include <cstdint>

namespace core {

using BootId = std::array<uint8_t, 16>;

constexpr int16_t NO_TEMPERATURE = INT16_MIN;

/// Середні значення за один інтервал. Розмір запису на носії – 24 байти.
struct Record {
    enum Flag : uint8_t {
        MAINS_PRESENT = 1 << 0,
        /// time_s містить час від запуску, а не UTC.
        TIME_IS_UPTIME = 1 << 1,
        TIME_APPROXIMATE = 1 << 2,
    };

    uint32_t sequence_no = 0;
    /// Початок інтервалу, с.
    uint32_t time_s = 0;
    int32_t power_mw = 0;
    uint16_t duration_ds = 0;
    uint16_t voltage_mv = 0;
    int16_t current_ma = 0;
    int16_t temperature_centi = NO_TEMPERATURE;
    uint16_t reserved = 0;
    uint8_t flags = 0;
    uint8_t checksum = 0;

    bool has(Flag flag) const { return (flags & flag) != 0; }
    void set(Flag flag, bool value);
    uint32_t endTimeS() const { return time_s + duration_ds / 10; }

    /// Обчислює контрольну суму перед записуванням.
    void seal();
    bool isIntact() const;
};

static_assert(sizeof(Record) == 24, "Розмір запису визначено у Vision & Scope");

}  // namespace core
