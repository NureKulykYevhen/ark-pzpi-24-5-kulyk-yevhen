#include <ArduinoJson.h>
#include <unity.h>

#include <algorithm>
#include <cmath>

#include "protocol.h"

using namespace core;

void setUp() {}
void tearDown() {}

namespace {

const char* const CERTIFICATE =
    "-----BEGIN CERTIFICATE-----\nMIIB\n-----END CERTIFICATE-----\n";

bool hasError(const Settings& settings, const std::string& field) {
    const auto errors = validate(settings);
    return std::find(errors.begin(), errors.end(), field) != errors.end();
}

void test_server_url_is_split() {
    const ServerAddress address = parseServerUrl("https://host.wokwi.internal:8443/api/v1/");
    TEST_ASSERT_EQUAL_STRING("host.wokwi.internal", address.host.c_str());
    TEST_ASSERT_EQUAL(8443, address.port);
    TEST_ASSERT_EQUAL_STRING("/api/v1", address.base_path.c_str());
    TEST_ASSERT_EQUAL(443, parseServerUrl("https://example.com").port);
}

void test_uuid_has_version_and_variant() {
    BootId bytes;
    bytes.fill(0xFF);
    TEST_ASSERT_EQUAL_STRING("ffffffff-ffff-4fff-bfff-ffffffffffff",
                             formatUuid(makeUuid(bytes)).c_str());
}

void test_utc_format() {
    TEST_ASSERT_EQUAL_STRING("2027-01-15T08:00:00Z", formatUtc(1800000000).c_str());
}

void test_batch_matches_server_schema() {
    Record record;
    record.sequence_no = 7;
    record.time_s = 1800000000;
    record.duration_ds = 100;
    record.voltage_mv = 5012;
    record.current_ma = 1999;
    record.power_mw = 10019;
    record.temperature_centi = 2525;
    record.set(Record::MAINS_PRESENT, true);
    Record without_temperature = record;
    without_temperature.temperature_centi = NO_TEMPERATURE;
    without_temperature.set(Record::TIME_APPROXIMATE, true);

    JsonDocument document;
    TEST_ASSERT_FALSE(
        deserializeJson(document, buildBatch({1, BootId{}, {record, without_temperature}})));
    const JsonObject first = document["records"][0];
    TEST_ASSERT_EQUAL(9, first.size());
    TEST_ASSERT_EQUAL(7, first["sequence_no"].as<int>());
    TEST_ASSERT_EQUAL_STRING("2027-01-15T08:00:00Z", first["measured_at"]);
    TEST_ASSERT_DOUBLE_WITHIN(1e-6, 10.0, first["duration_s"].as<double>());
    TEST_ASSERT_DOUBLE_WITHIN(1e-6, 5.012, first["avg_voltage_v"].as<double>());
    TEST_ASSERT_DOUBLE_WITHIN(1e-6, 1.999, first["avg_current_a"].as<double>());
    TEST_ASSERT_DOUBLE_WITHIN(1e-6, 10.019, first["avg_power_w"].as<double>());
    TEST_ASSERT_DOUBLE_WITHIN(1e-6, 25.25, first["temperature_c"].as<double>());
    TEST_ASSERT_TRUE(first["is_mains_present"].as<bool>());
    TEST_ASSERT_FALSE(first["is_time_approximate"].as<bool>());
    TEST_ASSERT_TRUE(document["records"][1]["temperature_c"].isNull());
    TEST_ASSERT_TRUE(document["records"][1]["is_time_approximate"].as<bool>());
}

void test_response_classification() {
    const std::string confirmed = R"({"received":3,"inserted":1,"duplicates":2})";
    TEST_ASSERT_TRUE(classifyResponse(200, confirmed, 3) == SendResult::CONFIRMED);
    TEST_ASSERT_TRUE(classifyResponse(200, confirmed, 4) == SendResult::FAILED);
    TEST_ASSERT_TRUE(classifyResponse(200, "<html>", 3) == SendResult::FAILED);
    TEST_ASSERT_TRUE(classifyResponse(401, "", 3) == SendResult::UNAUTHORIZED);
    TEST_ASSERT_TRUE(classifyResponse(422, "", 3) == SendResult::REJECTED);
    TEST_ASSERT_TRUE(classifyResponse(502, "", 3) == SendResult::FAILED);
    TEST_ASSERT_TRUE(classifyResponse(-1, "", 3) == SendResult::FAILED);
}

void test_retry_delay_grows_and_resets() {
    RetryPolicy policy;
    TEST_ASSERT_EQUAL(5000, policy.nextDelayMs(0));
    TEST_ASSERT_EQUAL(10000, policy.nextDelayMs(0));
    for (int i = 0; i < 20; i++) policy.nextDelayMs(0);
    TEST_ASSERT_EQUAL(300000, policy.nextDelayMs(0));
    policy.reset();
    TEST_ASSERT_GREATER_THAN(4000, policy.nextDelayMs(999));
}

void test_default_settings_are_valid() { TEST_ASSERT_TRUE(validate(Settings{}).empty()); }

void test_invalid_settings_are_reported() {
    Settings settings;
    settings.server_url = "http://example.com";
    settings.wifi_password = "short";
    settings.record_interval_s = 1;
    settings.calibration.voltage_gain = NAN;
    settings.device_key = "key\r\nX-Header: 1";
    settings.certificate_pem = "text";
    TEST_ASSERT_TRUE(hasError(settings, "server_url"));
    TEST_ASSERT_TRUE(hasError(settings, "wifi_password"));
    TEST_ASSERT_TRUE(hasError(settings, "record_interval_s"));
    TEST_ASSERT_TRUE(hasError(settings, "voltage_gain"));
    TEST_ASSERT_TRUE(hasError(settings, "device_key"));
    TEST_ASSERT_TRUE(hasError(settings, "certificate_pem"));
}

void test_settings_json_hides_secrets() {
    Settings settings;
    settings.wifi_password = "wifi-secret";
    settings.device_key = "device-secret";
    settings.certificate_pem = CERTIFICATE;
    const std::string json = settingsToJson(settings);
    TEST_ASSERT_TRUE(json.find("secret") == std::string::npos);
    TEST_ASSERT_TRUE(json.find("\"has_device_key\":true") != std::string::npos);
}

void test_partial_update_keeps_other_fields() {
    Settings settings;
    settings.device_key = "key";
    TEST_ASSERT_TRUE(applySettingsJson(R"({"record_interval_s":30,"voltage_gain":1})", settings));
    TEST_ASSERT_EQUAL(30, settings.record_interval_s);
    TEST_ASSERT_EQUAL_STRING("key", settings.device_key.c_str());
}

void test_wrong_type_changes_nothing() {
    Settings settings;
    TEST_ASSERT_FALSE(
        applySettingsJson(R"({"send_interval_s":60,"record_interval_s":"x"})", settings));
    TEST_ASSERT_FALSE(applySettingsJson(R"({"record_interval_s":-5})", settings));
    TEST_ASSERT_FALSE(applySettingsJson("[]", settings));
    TEST_ASSERT_EQUAL(10, settings.send_interval_s);
}

}  // namespace

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_server_url_is_split);
    RUN_TEST(test_uuid_has_version_and_variant);
    RUN_TEST(test_utc_format);
    RUN_TEST(test_batch_matches_server_schema);
    RUN_TEST(test_response_classification);
    RUN_TEST(test_retry_delay_grows_and_resets);
    RUN_TEST(test_default_settings_are_valid);
    RUN_TEST(test_invalid_settings_are_reported);
    RUN_TEST(test_settings_json_hides_secrets);
    RUN_TEST(test_partial_update_keeps_other_fields);
    RUN_TEST(test_wrong_type_changes_nothing);
    return UNITY_END();
}
