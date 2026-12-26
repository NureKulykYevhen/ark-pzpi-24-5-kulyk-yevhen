#include "protocol.h"

#include <ArduinoJson.h>

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <ctime>

namespace core {

ServerAddress parseServerUrl(const std::string& url) {
    const std::string scheme = "https://";
    const size_t host_start = url.compare(0, scheme.size(), scheme) == 0 ? scheme.size() : 0;
    const size_t path_start = std::min(url.find('/', host_start), url.size());
    const std::string authority = url.substr(host_start, path_start - host_start);

    ServerAddress address;
    const size_t colon = authority.rfind(':');
    address.host = authority.substr(0, colon);
    if (colon != std::string::npos) {
        address.port = static_cast<uint16_t>(std::atoi(authority.c_str() + colon + 1));
    }
    address.base_path = url.substr(path_start);
    while (!address.base_path.empty() && address.base_path.back() == '/') {
        address.base_path.pop_back();
    }
    return address;
}

BootId makeUuid(BootId random_bytes) {
    random_bytes[6] = static_cast<uint8_t>((random_bytes[6] & 0x0F) | 0x40);
    random_bytes[8] = static_cast<uint8_t>((random_bytes[8] & 0x3F) | 0x80);
    return random_bytes;
}

std::string formatUuid(const BootId& id) {
    std::string text;
    char hex[3];
    for (size_t i = 0; i < id.size(); i++) {
        if (i == 4 || i == 6 || i == 8 || i == 10) text += '-';
        std::snprintf(hex, sizeof(hex), "%02x", id[i]);
        text += hex;
    }
    return text;
}

std::string formatUtc(uint32_t time_s) {
    const std::time_t time = time_s;
    std::tm parts{};
    gmtime_r(&time, &parts);
    char text[24];
    std::strftime(text, sizeof(text), "%Y-%m-%dT%H:%M:%SZ", &parts);
    return text;
}

std::string buildBatch(const Batch& batch) {
    constexpr double MILLI = 1000.0;
    JsonDocument document;
    document["boot_id"] = formatUuid(batch.boot_id);
    JsonArray records = document["records"].to<JsonArray>();
    for (const Record& record : batch.records) {
        JsonObject item = records.add<JsonObject>();
        item["sequence_no"] = record.sequence_no;
        item["measured_at"] = formatUtc(record.time_s);
        item["duration_s"] = record.duration_ds / 10.0;
        item["avg_voltage_v"] = record.voltage_mv / MILLI;
        item["avg_current_a"] = record.current_ma / MILLI;
        item["avg_power_w"] = record.power_mw / MILLI;
        if (record.temperature_centi == NO_TEMPERATURE) {
            item["temperature_c"] = nullptr;
        } else {
            item["temperature_c"] = record.temperature_centi / 100.0;
        }
        item["is_mains_present"] = record.has(Record::MAINS_PRESENT);
        item["is_time_approximate"] = record.has(Record::TIME_APPROXIMATE);
    }
    std::string body;
    serializeJson(document, body);
    return body;
}

SendResult classifyResponse(int status, const std::string& body, size_t sent_count) {
    if (status == 401) return SendResult::UNAUTHORIZED;
    if (status == 422) return SendResult::REJECTED;
    if (status != 200) return SendResult::FAILED;
    // Код 200 може повернути й сторонній вузол, наприклад сторінка входу в мережу Wi-Fi.
    JsonDocument document;
    if (deserializeJson(document, body)) return SendResult::FAILED;
    const bool is_complete = document["received"].is<size_t>() && document["received"] == sent_count;
    return is_complete ? SendResult::CONFIRMED : SendResult::FAILED;
}

uint32_t RetryPolicy::nextDelayMs(uint32_t random) {
    constexpr uint32_t MAX_SHIFT = 6;
    const uint32_t delay_ms =
        std::min(FIRST_DELAY_MS << std::min(attempt_, MAX_SHIFT), MAX_DELAY_MS);
    attempt_++;
    // Відхилення до 20 % не дає багатьом пристроям звертатися до сервера одночасно.
    return delay_ms - random % (delay_ms / 5);
}

std::string settingsToJson(const Settings& settings) {
    JsonDocument document;
    document["wifi_ssid"] = settings.wifi_ssid;
    document["has_wifi_password"] = !settings.wifi_password.empty();
    document["server_url"] = settings.server_url;
    document["serial_number"] = settings.serial_number;
    document["has_device_key"] = !settings.device_key.empty();
    document["has_certificate"] = !settings.certificate_pem.empty();
    document["sample_interval_ms"] = settings.sample_interval_ms;
    document["record_interval_s"] = settings.record_interval_s;
    document["send_interval_s"] = settings.send_interval_s;
    document["session_current_a"] = settings.session_current_a;
    document["session_hold_s"] = settings.session_hold_s;
    document["voltage_gain"] = settings.calibration.voltage_gain;
    document["voltage_offset_v"] = settings.calibration.voltage_offset_v;
    document["current_gain"] = settings.calibration.current_gain;
    document["current_offset_a"] = settings.calibration.current_offset_a;
    document["power_saving"] = settings.power_saving;
    std::string json;
    serializeJson(document, json);
    return json;
}

namespace {

/// Записує поле, якщо воно є. Повертає false, коли тип не підходить.
template <typename T>
bool readField(const JsonDocument& document, const char* name, T& target) {
    const JsonVariantConst value = document[name];
    if (value.isUnbound()) return true;
    if (!value.is<T>()) return false;
    target = value.as<T>();
    return true;
}

}  // namespace

bool applySettingsJson(const std::string& json, Settings& settings) {
    JsonDocument document;
    if (deserializeJson(document, json) || !document.is<JsonObject>()) return false;
    Settings updated = settings;
    const bool is_valid =
        readField(document, "wifi_ssid", updated.wifi_ssid) &&
        readField(document, "wifi_password", updated.wifi_password) &&
        readField(document, "server_url", updated.server_url) &&
        readField(document, "serial_number", updated.serial_number) &&
        readField(document, "device_key", updated.device_key) &&
        readField(document, "certificate_pem", updated.certificate_pem) &&
        readField(document, "sample_interval_ms", updated.sample_interval_ms) &&
        readField(document, "record_interval_s", updated.record_interval_s) &&
        readField(document, "send_interval_s", updated.send_interval_s) &&
        readField(document, "session_current_a", updated.session_current_a) &&
        readField(document, "session_hold_s", updated.session_hold_s) &&
        readField(document, "voltage_gain", updated.calibration.voltage_gain) &&
        readField(document, "voltage_offset_v", updated.calibration.voltage_offset_v) &&
        readField(document, "current_gain", updated.calibration.current_gain) &&
        readField(document, "current_offset_a", updated.calibration.current_offset_a) &&
        readField(document, "power_saving", updated.power_saving);
    if (is_valid) settings = updated;
    return is_valid;
}

}  // namespace core
