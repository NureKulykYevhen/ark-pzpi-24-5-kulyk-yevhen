#include "settings.h"

#include <cmath>

namespace core {

namespace {

constexpr size_t MAX_SSID_LENGTH = 32;
constexpr size_t MIN_WIFI_PASSWORD_LENGTH = 8;
constexpr size_t MAX_WIFI_PASSWORD_LENGTH = 63;
constexpr size_t MAX_URL_LENGTH = 200;
constexpr size_t MAX_SERIAL_LENGTH = 64;
constexpr size_t MAX_KEY_LENGTH = 128;
constexpr size_t MAX_CERTIFICATE_LENGTH = 3500;

/// Порівняння з NaN хибне, тому нечислові значення також відхиляються.
template <typename T>
bool isBetween(T value, T low, T high) {
    return value >= low && value <= high;
}

/// Значення потрапляють у заголовки HTTP, тому дозволено лише видимі символи ASCII.
bool isHeaderSafe(const std::string& value) {
    for (unsigned char symbol : value) {
        if (symbol <= ' ' || symbol > '~') return false;
    }
    return true;
}

bool isValidUrl(const std::string& url) {
    const std::string scheme = "https://";
    return url.size() > scheme.size() && url.size() <= MAX_URL_LENGTH &&
           url.compare(0, scheme.size(), scheme) == 0 && url[scheme.size()] != '/' &&
           isHeaderSafe(url);
}

bool isValidPassword(const std::string& password) {
    return password.empty() ||
           isBetween(password.size(), MIN_WIFI_PASSWORD_LENGTH, MAX_WIFI_PASSWORD_LENGTH);
}

bool isValidCertificate(const std::string& pem) {
    return pem.empty() || (pem.size() <= MAX_CERTIFICATE_LENGTH &&
                           pem.find("-----BEGIN CERTIFICATE-----") != std::string::npos &&
                           pem.find("-----END CERTIFICATE-----") != std::string::npos);
}

}  // namespace

std::vector<std::string> validate(const Settings& settings) {
    std::vector<std::string> errors;
    const auto require = [&errors](bool is_valid, const char* field) {
        if (!is_valid) errors.emplace_back(field);
    };
    const Calibration& calibration = settings.calibration;

    require(settings.wifi_ssid.size() <= MAX_SSID_LENGTH, "wifi_ssid");
    require(isValidPassword(settings.wifi_password), "wifi_password");
    require(settings.server_url.empty() || isValidUrl(settings.server_url), "server_url");
    require(settings.serial_number.size() <= MAX_SERIAL_LENGTH &&
                isHeaderSafe(settings.serial_number),
            "serial_number");
    require(settings.device_key.size() <= MAX_KEY_LENGTH && isHeaderSafe(settings.device_key),
            "device_key");
    require(isValidCertificate(settings.certificate_pem), "certificate_pem");
    require(isBetween<int>(settings.sample_interval_ms, 200, 1000), "sample_interval_ms");
    require(isBetween<int>(settings.record_interval_s, 5, 300), "record_interval_s");
    require(isBetween<int>(settings.send_interval_s, 5, 300), "send_interval_s");
    require(isBetween(settings.session_current_a, 0.01f, 4.0f), "session_current_a");
    require(isBetween<int>(settings.session_hold_s, 1, 300), "session_hold_s");
    require(isBetween(calibration.voltage_gain, 0.5f, 2.0f), "voltage_gain");
    require(isBetween(calibration.voltage_offset_v, -5.0f, 5.0f), "voltage_offset_v");
    require(isBetween(calibration.current_gain, 0.5f, 2.0f), "current_gain");
    require(isBetween(calibration.current_offset_a, -1.0f, 1.0f), "current_offset_a");
    return errors;
}

}  // namespace core
