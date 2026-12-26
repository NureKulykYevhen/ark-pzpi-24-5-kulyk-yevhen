#pragma once

#include "device_state.h"
#include "settings_store.h"

/// Кнопка та світлодіод.
///
/// Коротке натискання вмикає Wi-Fi на 5 хвилин у режимі економії,
/// утримання протягом 5 с повертає початкові налаштування.
class Controls {
public:
    Controls(DeviceState& state, SettingsStore& store) : state_(state), store_(store) {}

    void begin();
    void step();

private:
    void updateLed(bool is_pressed);

    DeviceState& state_;
    SettingsStore& store_;
    uint64_t pressed_ms_ = 0;
    bool was_pressed_ = false;
};
