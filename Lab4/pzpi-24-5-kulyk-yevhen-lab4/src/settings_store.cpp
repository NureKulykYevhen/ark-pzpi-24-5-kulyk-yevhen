#include "settings_store.h"

#include <Preferences.h>

#ifndef DEFAULT_WIFI_SSID
#define DEFAULT_WIFI_SSID ""
#endif

namespace {

constexpr const char* NAMESPACE = "reservewatch";
constexpr bool READ_WRITE = false;

/// Викликає action(ключ, поле) для кожного параметра. Ключ NVS – до 15 символів.
template <typename SettingsT, typename Action>
void forEachField(SettingsT& settings, Action action) {
    action("wifi_ssid", settings.wifi_ssid);
    action("wifi_password", settings.wifi_password);
    action("server_url", settings.server_url);
    action("serial_number", settings.serial_number);
    action("device_key", settings.device_key);
    action("certificate", settings.certificate_pem);
    action("sample_ms", settings.sample_interval_ms);
    action("record_s", settings.record_interval_s);
    action("send_s", settings.send_interval_s);
    action("session_a", settings.session_current_a);
    action("session_hold_s", settings.session_hold_s);
    action("voltage_gain", settings.calibration.voltage_gain);
    action("voltage_offset", settings.calibration.voltage_offset_v);
    action("current_gain", settings.calibration.current_gain);
    action("current_offset", settings.calibration.current_offset_a);
    action("power_saving", settings.power_saving);
}

struct Reader {
    Preferences& preferences;

    void operator()(const char* key, std::string& value) const {
        value = preferences.getString(key, value.c_str()).c_str();
    }
    void operator()(const char* key, uint16_t& value) const {
        value = preferences.getUShort(key, value);
    }
    void operator()(const char* key, float& value) const {
        value = preferences.getFloat(key, value);
    }
    void operator()(const char* key, bool& value) const {
        value = preferences.getBool(key, value);
    }
};

struct Writer {
    Preferences& preferences;
    bool& is_successful;

    void operator()(const char* key, const std::string& value) const {
        // Для порожнього рядка бібліотека повертає 0 навіть після успішного запису.
        is_successful &= preferences.putString(key, value.c_str()) == value.size();
    }
    void operator()(const char* key, uint16_t value) const {
        is_successful &= preferences.putUShort(key, value) > 0;
    }
    void operator()(const char* key, float value) const {
        is_successful &= preferences.putFloat(key, value) > 0;
    }
    void operator()(const char* key, bool value) const {
        is_successful &= preferences.putBool(key, value) > 0;
    }
};

}  // namespace

core::Settings SettingsStore::load() {
    core::Settings settings;
    settings.wifi_ssid = DEFAULT_WIFI_SSID;
    Preferences preferences;
    if (preferences.begin(NAMESPACE, READ_WRITE)) {
        const Reader read{preferences};
        forEachField(settings, [&](const char* key, auto& value) {
            if (preferences.isKey(key)) read(key, value);
        });
        preferences.end();
    }
    return settings;
}

bool SettingsStore::save(const core::Settings& settings) {
    Preferences preferences;
    if (!preferences.begin(NAMESPACE, READ_WRITE)) return false;
    bool is_successful = true;
    forEachField(settings, Writer{preferences, is_successful});
    preferences.end();
    return is_successful;
}

String SettingsStore::loadPin() {
    constexpr const char* KEY = "pin";
    constexpr uint32_t PIN_RANGE = 100000000;
    Preferences preferences;
    preferences.begin(NAMESPACE, READ_WRITE);
    String pin;
    if (preferences.isKey(KEY)) {
        pin = preferences.getString(KEY);
    } else {
        char digits[9];
        snprintf(digits, sizeof(digits), "%08u", static_cast<unsigned>(esp_random() % PIN_RANGE));
        pin = digits;
        preferences.putString(KEY, pin);
    }
    preferences.end();
    return pin;
}

void SettingsStore::clear() {
    Preferences preferences;
    preferences.begin(NAMESPACE, READ_WRITE);
    preferences.clear();
    preferences.end();
}
