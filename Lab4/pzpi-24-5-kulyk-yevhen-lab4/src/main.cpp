#include <Arduino.h>
#include <WiFi.h>

#include "board.h"
#include "controls.h"
#include "device_state.h"
#include "measuring.h"
#include "protocol.h"
#include "settings_store.h"
#include "uplink.h"
#include "web_portal.h"

namespace {

constexpr uint32_t PORTAL_TIME_MS = 300000;
constexpr uint32_t UPLINK_PERIOD_MS = 100;
constexpr uint32_t LOOP_PERIOD_MS = 10;
constexpr uint32_t STACK_BYTES = 8192;
/// Рукостискання TLS потребує більшого стека.
constexpr uint32_t UPLINK_STACK_BYTES = 16384;
constexpr UBaseType_t MEASURING_PRIORITY = 3;
constexpr UBaseType_t UPLINK_PRIORITY = 1;
/// Ядро 0 обслуговує радіомодуль. Довге рукостискання TLS зупинило б на ньому
/// фонове завдання, і сторожовий таймер перезапустив би пристрій.
constexpr BaseType_t APPLICATION_CORE = 1;

/// Пристрій працює до вимкнення живлення, тому ці об'єкти не звільняються.
DeviceState* state;
SettingsStore store;
WebPortal* portal;
Controls* controls;

void runMeasuring(void*) {
    static Measuring measuring(*state);
    measuring.begin();
    TickType_t woken_at = xTaskGetTickCount();
    while (true) {
        const uint32_t period_ms = measuring.step();
        vTaskDelayUntil(&woken_at, pdMS_TO_TICKS(period_ms));
    }
}

void runUplink(void* pin) {
    static Uplink uplink(*state, *static_cast<String*>(pin));
    while (true) {
        uplink.step();
        vTaskDelay(pdMS_TO_TICKS(UPLINK_PERIOD_MS));
    }
}

core::BootId createBootId() {
    core::BootId bytes;
    esp_fill_random(bytes.data(), bytes.size());
    return core::makeUuid(bytes);
}

}  // namespace

void setup() {
    Serial.begin(115200);
    // Генератор випадкових чисел отримує ентропію від увімкненого радіомодуля.
    WiFi.persistent(false);
    WiFi.mode(WIFI_STA);

    static String pin = store.loadPin();
    state = new DeviceState(createBootId());
    state->settings = store.load();
    state->portal_until_ms = PORTAL_TIME_MS;
    if (!state->files.begin()) Serial.println("[буфер] файлова система недоступна");
    state->queue.begin();
    Serial.printf("\r\nReserveWatch %s\r\nPIN-код вебсторінки: %s\r\nЗаписів у буфері: %u\r\n",
                  board::FIRMWARE_VERSION, pin.c_str(),
                  static_cast<unsigned>(state->queue.size()));

    portal = new WebPortal(*state, store, pin);
    portal->begin();
    controls = new Controls(*state, store);
    controls->begin();
    xTaskCreatePinnedToCore(runMeasuring, "measuring", STACK_BYTES, nullptr, MEASURING_PRIORITY,
                            nullptr, APPLICATION_CORE);
    xTaskCreatePinnedToCore(runUplink, "uplink", UPLINK_STACK_BYTES, &pin, UPLINK_PRIORITY,
                            nullptr, APPLICATION_CORE);
}

void loop() {
    portal->step();
    controls->step();
    delay(LOOP_PERIOD_MS);
}
