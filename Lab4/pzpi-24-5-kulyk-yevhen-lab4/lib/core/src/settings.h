#pragma once

#include <cstdint>
#include <string>
#include <vector>

namespace core {

/// Відкаліброване значення = виміряне · gain + offset.
struct Calibration {
    float voltage_gain = 1.0f;
    float voltage_offset_v = 0.0f;
    float current_gain = 1.0f;
    float current_offset_a = 0.0f;
};

struct Settings {
    std::string wifi_ssid;
    std::string wifi_password;

    std::string server_url;
    /// Код прив'язки: серійний номер і ключ, які сервер видає під час реєстрації.
    std::string serial_number;
    std::string device_key;
    std::string certificate_pem;

    uint16_t sample_interval_ms = 500;
    uint16_t record_interval_s = 10;
    uint16_t send_interval_s = 10;

    /// Струм, з якого починається сеанс роботи навантаження.
    float session_current_a = 0.10f;
    uint16_t session_hold_s = 5;

    Calibration calibration;

    /// Вимикати Wi-Fi між передаваннями.
    bool power_saving = false;

    bool hasBinding() const { return !serial_number.empty() && !device_key.empty(); }
    bool canSend() const {
        return !server_url.empty() && !certificate_pem.empty() && hasBinding();
    }
};

/// Повертає назви полів із недопустимими значеннями.
std::vector<std::string> validate(const Settings& settings);

}  // namespace core
