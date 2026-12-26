#pragma once

#include <HTTPClient.h>
#include <WiFiClientSecure.h>

#include "device_state.h"
#include "protocol.h"

/// Підтримує з'єднання Wi-Fi, час і передавання записів на сервер.
class Uplink {
public:
    /// access_point_password захищає точку доступу для налаштування.
    Uplink(DeviceState& state, const String& access_point_password)
        : state_(state), access_point_password_(access_point_password) {}

    void step();

private:
    void applySettings();
    void maintainWifi();
    void connectWifi();
    void startAccessPoint();
    void switchWifiOff();
    void synchronizeClock();

    bool isSendDue();
    void sendQueue();
    core::SendResult sendBatch(const core::Batch& batch);
    void handleResult(core::SendResult result, const core::Batch& batch);
    void setLink(LinkStatus link);

    DeviceState& state_;
    String access_point_password_;
    /// Копія, з якою працює це завдання: обмін триває без м'ютекса.
    core::Settings settings_;
    uint32_t settings_version_ = UINT32_MAX;
    WiFiClientSecure client_;
    HTTPClient http_;
    core::RetryPolicy retry_;
    uint64_t next_send_ms_ = 0;
    /// Після збою позачергове передавання також чекає на паузу.
    bool is_retrying_ = false;
    uint64_t wifi_started_ms_ = 0;
    bool is_wifi_on_ = false;
    bool is_connected_ = false;
    bool is_access_point_on_ = false;
};
