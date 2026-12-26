#include "web_portal.h"

#include <ArduinoJson.h>
#include <WiFi.h>

#include "board.h"
#include "protocol.h"

extern const char PAGE_HTML[] asm("_binary_web_index_html_start");

namespace {

constexpr const char* USER_NAME = "admin";
/// Після звернення до сторінки Wi-Fi лишається ввімкненим.
constexpr uint64_t PORTAL_TIME_MS = 300000;
/// Час, за який вебглядач отримає відповідь перед перезапуском.
constexpr uint32_t RESTART_DELAY_MS = 500;

const char* codeOf(LinkStatus link) {
    switch (link) {
        case LinkStatus::NOT_CONFIGURED: return "not_configured";
        case LinkStatus::NO_WIFI: return "no_wifi";
        case LinkStatus::WAITING_FOR_CLOCK: return "waiting_for_clock";
        case LinkStatus::ONLINE: return "online";
        case LinkStatus::SERVER_UNAVAILABLE: return "server_unavailable";
        case LinkStatus::KEY_REJECTED: return "key_rejected";
        case LinkStatus::DATA_REJECTED: return "data_rejected";
    }
    return "";
}

}  // namespace

void WebPortal::begin() {
    route("/", HTTP_GET, &WebPortal::sendPage);
    route("/api/status", HTTP_GET, &WebPortal::sendStatus);
    route("/api/settings", HTTP_GET, &WebPortal::sendSettings);
    route("/api/settings", HTTP_PUT, &WebPortal::updateSettings);
    route("/api/send", HTTP_POST, &WebPortal::requestSend);
    route("/api/restart", HTTP_POST, &WebPortal::restart);
    route("/api/factory-reset", HTTP_POST, &WebPortal::resetToFactory);
    const char* headers[] = {"Content-Type"};
    server_.collectHeaders(headers, 1);
    server_.begin();
}

void WebPortal::route(const char* path, HTTPMethod method, Handler handler) {
    server_.on(path, method, [this, method, handler] {
        if (!server_.authenticate(USER_NAME, pin_.c_str())) {
            server_.requestAuthentication(DIGEST_AUTH, "ReserveWatch");
            return;
        }
        // Чужий сайт не може надіслати такий тип даних без дозволу пристрою (захист від CSRF).
        if (method != HTTP_GET && server_.header("Content-Type") != "application/json") {
            respond(415, R"({"error":"unsupported_media_type"})");
            return;
        }
        {
            StateLock lock(state_.mutex);
            state_.portal_until_ms = board::uptimeMs() + PORTAL_TIME_MS;
        }
        (this->*handler)();
    });
}

void WebPortal::respond(int status, const String& json) {
    server_.sendHeader("Cache-Control", "no-store");
    server_.send(status, "application/json", json);
}

void WebPortal::sendPage() {
    // Заборона вбудовування не дає накласти сторінку на чужий сайт.
    server_.sendHeader("X-Frame-Options", "DENY");
    server_.send_P(200, "text/html; charset=utf-8", PAGE_HTML);
}

void WebPortal::sendStatus() {
    JsonDocument document;
    {
        StateLock lock(state_.mutex);
        const Readings& readings = state_.readings;
        document["is_power_sensor_ok"] = readings.sample.has_value();
        if (readings.sample) {
            document["voltage_v"] = readings.sample->voltage_v;
            document["current_a"] = readings.sample->current_a;
            document["power_w"] = readings.sample->powerW();
            if (readings.sample->temperature_c) {
                document["temperature_c"] = *readings.sample->temperature_c;
            }
        }
        document["is_mains_present"] = readings.is_mains_present;
        document["outliers"] = readings.outliers;
        document["is_session_active"] = readings.is_session_active;
        document["session_energy_wh"] = readings.session_energy_wh;
        document["session_duration_s"] = readings.session_duration_s;
        document["queue_size"] = state_.queue.size();
        document["queue_capacity"] = state_.queue.capacity();
        document["lost_records"] = state_.queue.lostCount();
        document["link"] = codeOf(state_.link);
        document["last_sent_at"] = state_.last_sent_utc_s;
        if (state_.is_clock_synchronized) document["time"] = time(nullptr);
    }
    document["wifi_ssid"] = WiFi.SSID();
    document["wifi_rssi"] = WiFi.RSSI();
    document["uptime_s"] = board::uptimeMs() / 1000;
    document["free_memory"] = ESP.getFreeHeap();
    document["firmware_version"] = board::FIRMWARE_VERSION;
    String json;
    serializeJson(document, json);
    respond(200, json);
}

void WebPortal::sendSettings() {
    StateLock lock(state_.mutex);
    respond(200, core::settingsToJson(state_.settings).c_str());
}

void WebPortal::updateSettings() {
    core::Settings settings;
    {
        StateLock lock(state_.mutex);
        settings = state_.settings;
    }
    if (!core::applySettingsJson(server_.arg("plain").c_str(), settings)) {
        respond(400, R"({"error":"invalid_json"})");
        return;
    }
    const std::vector<std::string> errors = core::validate(settings);
    if (!errors.empty()) {
        JsonDocument document;
        document["error"] = "invalid_fields";
        for (const std::string& field : errors) document["fields"].add(field);
        String json;
        serializeJson(document, json);
        respond(422, json);
        return;
    }
    if (!store_.save(settings)) {
        respond(500, R"({"error":"storage_failure"})");
        return;
    }
    {
        StateLock lock(state_.mutex);
        state_.settings = settings;
        state_.settings_version++;
    }
    Serial.println("[налаштування] збережено");
    sendSettings();
}

void WebPortal::requestSend() {
    {
        StateLock lock(state_.mutex);
        state_.is_send_requested = true;
    }
    respond(202, "{}");
}

void WebPortal::restart() {
    respond(202, "{}");
    Serial.println("[пристрій] перезапуск");
    delay(RESTART_DELAY_MS);
    ESP.restart();
}

void WebPortal::resetToFactory() {
    respond(202, "{}");
    delay(RESTART_DELAY_MS);
    factoryReset(state_, store_);
}

void factoryReset(DeviceState& state, SettingsStore& store) {
    Serial.println("[пристрій] повернення до початкових налаштувань");
    // М'ютекс не звільняється: до перезапуску ніхто не повинен писати у стерту пам'ять.
    state.mutex.lock();
    store.clear();
    state.files.format();
    ESP.restart();
    while (true) delay(1000);
}
