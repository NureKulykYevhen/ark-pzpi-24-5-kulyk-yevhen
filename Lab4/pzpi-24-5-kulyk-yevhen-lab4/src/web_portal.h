#pragma once

#include <WebServer.h>

#include "device_state.h"
#include "settings_store.h"

/// Локальна вебсторінка стану та налаштувань.
class WebPortal {
public:
    WebPortal(DeviceState& state, SettingsStore& store, const String& pin)
        : state_(state), store_(store), pin_(pin) {}

    void begin();
    void step() { server_.handleClient(); }

private:
    using Handler = void (WebPortal::*)();

    /// Реєструє маршрут, доступний лише за PIN-кодом.
    void route(const char* path, HTTPMethod method, Handler handler);

    void sendPage();
    void sendStatus();
    void sendSettings();
    void updateSettings();
    void requestSend();
    void restart();
    void resetToFactory();
    void respond(int status, const String& json);

    DeviceState& state_;
    SettingsStore& store_;
    String pin_;
    WebServer server_{80};
};

/// Вилучає налаштування та записи й перезапускає пристрій.
[[noreturn]] void factoryReset(DeviceState& state, SettingsStore& store);
