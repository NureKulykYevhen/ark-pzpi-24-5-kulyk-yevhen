#include "uplink.h"

#include <ESPmDNS.h>
#include <WiFi.h>

#include "board.h"

namespace {

constexpr size_t MAX_BATCH_RECORDS = 60;
constexpr uint16_t SERVER_TIMEOUT_MS = 10000;
/// Якщо мережа недоступна довше, відкривається точка доступу для налаштування.
constexpr uint64_t ACCESS_POINT_DELAY_MS = 120000;
/// Час, раніший за 2026 рік, означає, що годинник ще не синхронізовано.
constexpr time_t MIN_VALID_UTC_S = 1767225600;
constexpr const char* HOST_NAME = "reservewatch";

const char* describe(LinkStatus link) {
    switch (link) {
        case LinkStatus::NOT_CONFIGURED: return "не налаштовано";
        case LinkStatus::NO_WIFI: return "немає Wi-Fi";
        case LinkStatus::WAITING_FOR_CLOCK: return "очікування точного часу";
        case LinkStatus::ONLINE: return "дані передано";
        case LinkStatus::SERVER_UNAVAILABLE: return "сервер недоступний";
        case LinkStatus::KEY_REJECTED: return "ключ відхилено";
        case LinkStatus::DATA_REJECTED: return "дані відхилено";
    }
    return "";
}

}  // namespace

void Uplink::step() {
    applySettings();
    maintainWifi();
    if (!is_connected_) return;
    synchronizeClock();
    if (isSendDue()) sendQueue();
}

void Uplink::applySettings() {
    StateLock lock(state_.mutex);
    if (settings_version_ == state_.settings_version) return;
    const bool is_wifi_changed = settings_.wifi_ssid != state_.settings.wifi_ssid ||
                                 settings_.wifi_password != state_.settings.wifi_password;
    settings_ = state_.settings;
    settings_version_ = state_.settings_version;
    http_.end();
    client_.stop();
    client_.setCACert(settings_.certificate_pem.c_str());
    retry_.reset();
    is_retrying_ = false;
    next_send_ms_ = 0;
    if (is_wifi_changed) is_wifi_on_ = false;
    if (!settings_.canSend()) state_.link = LinkStatus::NOT_CONFIGURED;
}

void Uplink::maintainWifi() {
    const uint64_t now_ms = board::uptimeMs();
    uint64_t portal_until_ms;
    bool is_send_requested;
    {
        StateLock lock(state_.mutex);
        portal_until_ms = state_.portal_until_ms;
        is_send_requested = state_.is_send_requested;
    }
    const bool is_send_near = now_ms >= next_send_ms_ || (is_send_requested && !is_retrying_);
    const bool is_needed = !settings_.power_saving || now_ms < portal_until_ms || is_send_near;
    if (!is_needed) {
        if (is_wifi_on_) switchWifiOff();
        return;
    }

    if (!is_wifi_on_) connectWifi();
    const bool is_connected = WiFi.status() == WL_CONNECTED;
    if (is_connected && !is_connected_) {
        Serial.printf("[Wi-Fi] під'єднано до %s, адреса %s\r\n", WiFi.SSID().c_str(),
                      WiFi.localIP().toString().c_str());
        MDNS.begin(HOST_NAME);
        configTime(0, 0, "pool.ntp.org", "time.google.com");
        if (is_access_point_on_) {
            WiFi.softAPdisconnect(true);
            is_access_point_on_ = false;
        }
    }
    if (!is_connected && is_connected_) {
        Serial.println("[Wi-Fi] з'єднання втрачено");
        wifi_started_ms_ = now_ms;
    }
    is_connected_ = is_connected;
    if (is_connected) return;

    if (settings_.canSend()) setLink(LinkStatus::NO_WIFI);
    const bool is_too_long = now_ms > wifi_started_ms_ + ACCESS_POINT_DELAY_MS;
    if (!is_access_point_on_ && (settings_.wifi_ssid.empty() || is_too_long)) startAccessPoint();
}

void Uplink::connectWifi() {
    is_wifi_on_ = true;
    is_connected_ = false;
    wifi_started_ms_ = board::uptimeMs();
    WiFi.disconnect();
    if (settings_.wifi_ssid.empty()) return;
    Serial.printf("[Wi-Fi] під'єднання до %s\r\n", settings_.wifi_ssid.c_str());
    WiFi.setAutoReconnect(true);
    WiFi.begin(settings_.wifi_ssid.c_str(), settings_.wifi_password.c_str());
}

void Uplink::startAccessPoint() {
    is_access_point_on_ = true;
    const String name = "ReserveWatch-" + WiFi.macAddress().substring(12);
    WiFi.softAP(name.c_str(), access_point_password_.c_str());
    Serial.printf("[Wi-Fi] точка доступу %s, сторінка http://%s\r\n", name.c_str(),
                  WiFi.softAPIP().toString().c_str());
}

void Uplink::switchWifiOff() {
    http_.end();
    client_.stop();
    WiFi.disconnect(true);
    is_wifi_on_ = false;
    is_connected_ = false;
    is_access_point_on_ = false;
    Serial.println("[Wi-Fi] вимкнено до наступного передавання");
}

void Uplink::synchronizeClock() {
    StateLock lock(state_.mutex);
    if (state_.is_clock_synchronized) return;
    const time_t now = time(nullptr);
    if (now < MIN_VALID_UTC_S) {
        if (settings_.canSend()) state_.link = LinkStatus::WAITING_FOR_CLOCK;
        return;
    }
    state_.queue.resolveTimes(static_cast<uint32_t>(now - board::uptimeMs() / 1000));
    state_.is_clock_synchronized = true;
    Serial.printf("[час] синхронізовано: %s\r\n", core::formatUtc(now).c_str());
}

bool Uplink::isSendDue() {
    StateLock lock(state_.mutex);
    if (!settings_.canSend() || !state_.is_clock_synchronized) return false;
    const bool is_requested = state_.is_send_requested && !is_retrying_;
    if (board::uptimeMs() < next_send_ms_ && !is_requested) return false;
    state_.is_send_requested = false;
    return true;
}

void Uplink::sendQueue() {
    next_send_ms_ = board::uptimeMs() + settings_.send_interval_s * 1000u;
    while (true) {
        core::Batch batch;
        {
            StateLock lock(state_.mutex);
            // Змінені налаштування застосовуються перед наступним пакетом.
            if (settings_version_ != state_.settings_version) return;
            batch = state_.queue.peek(MAX_BATCH_RECORDS);
        }
        if (batch.records.empty()) return;
        const core::SendResult result = sendBatch(batch);
        handleResult(result, batch);
        if (result != core::SendResult::CONFIRMED && result != core::SendResult::REJECTED) return;
    }
}

core::SendResult Uplink::sendBatch(const core::Batch& batch) {
    const core::ServerAddress address = core::parseServerUrl(settings_.server_url);
    const std::string path = address.base_path + "/measurements/batch";
    http_.setReuse(true);
    http_.setConnectTimeout(SERVER_TIMEOUT_MS);
    http_.setTimeout(SERVER_TIMEOUT_MS);
    constexpr bool USE_HTTPS = true;
    if (!http_.begin(client_, address.host.c_str(), address.port, path.c_str(), USE_HTTPS)) {
        return core::SendResult::FAILED;
    }
    http_.addHeader("Content-Type", "application/json");
    http_.addHeader("X-Device-Serial", settings_.serial_number.c_str());
    http_.addHeader("X-Device-Key", settings_.device_key.c_str());
    const std::string body = core::buildBatch(batch);
    const int status = http_.POST(reinterpret_cast<uint8_t*>(const_cast<char*>(body.data())),
                                  body.size());
    const String response = status > 0 ? http_.getString() : String();
    http_.end();
    Serial.printf("[сервер] записів %u, відповідь %d %s\r\n",
                  static_cast<unsigned>(batch.records.size()), status,
                  status > 0 ? response.c_str() : HTTPClient::errorToString(status).c_str());
    if (status < 0) {
        char reason[100];
        if (client_.lastError(reason, sizeof(reason)) != 0) {
            Serial.printf("[TLS] %s\r\n", reason);
        }
    }
    return core::classifyResponse(status, response.c_str(), batch.records.size());
}

void Uplink::handleResult(core::SendResult result, const core::Batch& batch) {
    switch (result) {
        case core::SendResult::CONFIRMED: {
            StateLock lock(state_.mutex);
            state_.queue.confirm(batch);
            state_.last_sent_utc_s = time(nullptr);
            break;
        }
        case core::SendResult::REJECTED: {
            // Повторення дало б ту саму відповідь і назавжди зупинило б чергу.
            StateLock lock(state_.mutex);
            state_.queue.confirm(batch);
            break;
        }
        case core::SendResult::UNAUTHORIZED:
        case core::SendResult::FAILED: {
            const uint32_t delay_ms = retry_.nextDelayMs(esp_random());
            next_send_ms_ = board::uptimeMs() + delay_ms;
            is_retrying_ = true;
            Serial.printf("[сервер] наступна спроба через %.1f с\r\n", delay_ms / 1000.0);
            setLink(result == core::SendResult::FAILED ? LinkStatus::SERVER_UNAVAILABLE
                                                       : LinkStatus::KEY_REJECTED);
            return;
        }
    }
    retry_.reset();
    is_retrying_ = false;
    setLink(result == core::SendResult::CONFIRMED ? LinkStatus::ONLINE
                                                  : LinkStatus::DATA_REJECTED);
}

void Uplink::setLink(LinkStatus link) {
    StateLock lock(state_.mutex);
    if (state_.link == link) return;
    state_.link = link;
    Serial.printf("[зв'язок] %s\r\n", describe(link));
}
