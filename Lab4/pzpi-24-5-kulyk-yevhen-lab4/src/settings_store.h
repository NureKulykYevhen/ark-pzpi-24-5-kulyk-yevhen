#pragma once

#include <Arduino.h>

#include "settings.h"

/// Налаштування в енергонезалежній пам'яті ESP32.
class SettingsStore {
public:
    core::Settings load();
    bool save(const core::Settings& settings);

    /// PIN-код вебсторінки; створюється під час першого запуску.
    String loadPin();

    /// Вилучає налаштування разом із PIN-кодом.
    void clear();
};
