#pragma once

#include <Arduino.h>

/// Виводи ESP32 і сталі, що залежать від плати.
namespace board {

constexpr uint8_t I2C_SDA = 21;
constexpr uint8_t I2C_SCL = 22;
constexpr uint8_t TEMPERATURE = 4;
/// Середня точка дільника 10 кОм / 15 кОм: 5 В адаптера дають 3 В.
constexpr uint8_t MAINS_DIVIDER = 34;
constexpr uint8_t BUTTON = 14;
constexpr uint8_t LED = 2;

constexpr const char* FIRMWARE_VERSION = "1.0.0";

/// Лічильник часу від запуску, який не переповнюється.
inline uint64_t uptimeMs() { return esp_timer_get_time() / 1000; }

}  // namespace board
