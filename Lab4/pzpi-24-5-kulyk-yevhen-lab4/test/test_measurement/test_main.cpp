#include <unity.h>

#include <cmath>

#include "measurement.h"

using namespace core;

void setUp() {}
void tearDown() {}

namespace {

constexpr uint32_t STEP_MS = 500;

Sample makeSample(uint64_t uptime_ms, float voltage_v, float current_a) {
    Sample sample;
    sample.uptime_ms = uptime_ms;
    sample.voltage_v = voltage_v;
    sample.current_a = current_a;
    sample.temperature_c = 25.0f;
    return sample;
}

void test_filter_replaces_single_spike() {
    OutlierFilter filter(0.05f);
    for (float value : {2.00f, 2.01f, 1.99f, 2.00f}) filter.apply(value);
    TEST_ASSERT_FLOAT_WITHIN(0.02f, 2.0f, filter.apply(3.8f));
    TEST_ASSERT_EQUAL(1, filter.replacedCount());
}

void test_filter_works_soon_after_reset() {
    OutlierFilter filter(0.05f);
    for (int i = 0; i < 7; i++) filter.apply(1.0f);
    filter.reset();
    filter.apply(2.00f);
    filter.apply(2.01f);
    TEST_ASSERT_FLOAT_WITHIN(0.02f, 2.0f, filter.apply(3.8f));
}

void test_filter_follows_real_load_change() {
    OutlierFilter filter(0.05f);
    for (int i = 0; i < 5; i++) filter.apply(1.0f);
    filter.apply(2.0f);
    filter.apply(2.0f);
    // Третє однакове значення поспіль – уже не викид.
    TEST_ASSERT_EQUAL_FLOAT(2.0f, filter.apply(2.0f));
}

void test_filter_keeps_ordinary_noise() {
    OutlierFilter filter(0.05f);
    for (float value : {1.00f, 1.00f, 1.00f, 1.00f, 1.04f}) {
        TEST_ASSERT_EQUAL_FLOAT(value, filter.apply(value));
    }
}

void test_calibration_applies_gain_and_offset() {
    TEST_ASSERT_FLOAT_WITHIN(0.0001f, 5.15f, calibrate(5.0f, 1.02f, 0.05f));
}

void test_temperature_rejects_service_values() {
    TEST_ASSERT_FALSE(checkTemperature(-127.0f).has_value());
    TEST_ASSERT_FALSE(checkTemperature(85.0f).has_value());
    TEST_ASSERT_FALSE(checkTemperature(NAN).has_value());
    TEST_ASSERT_EQUAL_FLOAT(24.5f, *checkTemperature(24.5f));
}

void test_mains_change_needs_confirmation() {
    MainsDetector detector;
    detector.update(3000, 0);
    TEST_ASSERT_FALSE(detector.update(0, 1000));
    TEST_ASSERT_FALSE(detector.update(0, 2000));
    TEST_ASSERT_TRUE(detector.update(0, 3000));
    TEST_ASSERT_FALSE(detector.isPresent());
}

void test_mains_ignores_short_drop_and_middle_voltage() {
    MainsDetector detector;
    detector.update(3000, 0);
    detector.update(0, 1000);
    detector.update(3000, 1500);
    TEST_ASSERT_FALSE(detector.update(0, 3100));
    TEST_ASSERT_FALSE(detector.update(1900, 9000));
    TEST_ASSERT_TRUE(detector.isPresent());
}

void test_mains_starts_without_adapter() {
    MainsDetector detector;
    TEST_ASSERT_FALSE(detector.update(0, 0));
    TEST_ASSERT_FALSE(detector.isPresent());
}

void test_interval_averages_constant_load() {
    IntervalAggregator aggregator(3000);
    for (int i = 0; i <= 20; i++) aggregator.add(makeSample(1000 + i * STEP_MS, 5.0f, 2.0f));
    const auto record = aggregator.finish();
    TEST_ASSERT_TRUE(record.has_value());
    TEST_ASSERT_EQUAL(1, record->time_s);
    TEST_ASSERT_EQUAL(100, record->duration_ds);
    TEST_ASSERT_EQUAL(5000, record->voltage_mv);
    TEST_ASSERT_EQUAL(2000, record->current_ma);
    TEST_ASSERT_EQUAL(10000, record->power_mw);
    TEST_ASSERT_EQUAL(2500, record->temperature_centi);
}

void test_interval_integrates_by_trapezoids() {
    IntervalAggregator aggregator(3000);
    // Струм рівномірно зростає від 0 до 2 А за 10 с: E = 5 · 1 · 10 = 50 Вт·с.
    for (int i = 0; i <= 10; i++) aggregator.add(makeSample(i * 1000, 5.0f, i * 0.2f));
    const auto record = aggregator.finish();
    TEST_ASSERT_EQUAL(5000, record->power_mw);
    TEST_ASSERT_EQUAL(1000, record->current_ma);
}

void test_intervals_share_boundary_sample() {
    IntervalAggregator aggregator(3000);
    for (int i = 0; i <= 10; i++) aggregator.add(makeSample(i * 1000, 5.0f, 1.0f));
    aggregator.finish();
    for (int i = 11; i <= 20; i++) aggregator.add(makeSample(i * 1000, 5.0f, 1.0f));
    const auto second = aggregator.finish();
    TEST_ASSERT_EQUAL(10, second->time_s);
    TEST_ASSERT_EQUAL(100, second->duration_ds);
}

void test_gap_is_not_counted_as_consumption() {
    IntervalAggregator aggregator(3000);
    aggregator.add(makeSample(0, 5.0f, 2.0f));
    aggregator.add(makeSample(1000, 5.0f, 2.0f));
    aggregator.add(makeSample(61000, 5.0f, 2.0f));
    TEST_ASSERT_EQUAL_DOUBLE(0.0, aggregator.lastEnergyWs());
    TEST_ASSERT_EQUAL(1000, aggregator.coveredMs());
}

void test_interval_without_samples_is_empty() {
    IntervalAggregator aggregator(3000);
    TEST_ASSERT_FALSE(aggregator.finish().has_value());
    aggregator.add(makeSample(0, 5.0f, 1.0f));
    TEST_ASSERT_FALSE(aggregator.finish().has_value());
}

void test_interval_after_gap_starts_with_new_data() {
    IntervalAggregator aggregator(3000);
    aggregator.add(makeSample(0, 5.0f, 1.0f));
    aggregator.add(makeSample(60000, 5.0f, 1.0f));
    aggregator.add(makeSample(61000, 5.0f, 1.0f));
    TEST_ASSERT_EQUAL(60, aggregator.finish()->time_s);
}

/// Подає сталий струм від from_s до to_s включно.
SessionDetector::Change feed(SessionDetector& detector, int from_s, int to_s, float current_a) {
    auto last_change = SessionDetector::Change::NONE;
    for (int second = from_s; second <= to_s; second++) {
        const Sample sample = makeSample(second * 1000, 5.0f, current_a);
        const auto change = detector.update(sample, sample.powerW(), 0.1f, 5000);
        if (change != SessionDetector::Change::NONE) last_change = change;
    }
    return last_change;
}

void test_session_ignores_short_load() {
    SessionDetector detector;
    TEST_ASSERT_TRUE(feed(detector, 0, 3, 2.0f) == SessionDetector::Change::NONE);
    feed(detector, 4, 20, 0.0f);
    TEST_ASSERT_FALSE(detector.isActive());
}

void test_session_measures_energy_and_duration() {
    SessionDetector detector;
    feed(detector, 0, 9, 0.0f);
    TEST_ASSERT_TRUE(feed(detector, 10, 370, 2.0f) == SessionDetector::Change::STARTED);
    TEST_ASSERT_TRUE(feed(detector, 371, 380, 0.0f) == SessionDetector::Change::FINISHED);
    // 10 Вт протягом 360 с – це 1 Вт·год.
    TEST_ASSERT_DOUBLE_WITHIN(0.01, 1.0, detector.energyWh());
    TEST_ASSERT_INT_WITHIN(1, 361, detector.durationS());
}

void test_session_survives_short_pause() {
    SessionDetector detector;
    feed(detector, 0, 10, 1.0f);
    feed(detector, 11, 13, 0.0f);
    feed(detector, 14, 20, 1.0f);
    TEST_ASSERT_TRUE(detector.isActive());
    TEST_ASSERT_EQUAL(20, detector.durationS());
}

}  // namespace

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_filter_replaces_single_spike);
    RUN_TEST(test_filter_works_soon_after_reset);
    RUN_TEST(test_filter_follows_real_load_change);
    RUN_TEST(test_filter_keeps_ordinary_noise);
    RUN_TEST(test_calibration_applies_gain_and_offset);
    RUN_TEST(test_temperature_rejects_service_values);
    RUN_TEST(test_mains_change_needs_confirmation);
    RUN_TEST(test_mains_ignores_short_drop_and_middle_voltage);
    RUN_TEST(test_mains_starts_without_adapter);
    RUN_TEST(test_interval_averages_constant_load);
    RUN_TEST(test_interval_integrates_by_trapezoids);
    RUN_TEST(test_intervals_share_boundary_sample);
    RUN_TEST(test_gap_is_not_counted_as_consumption);
    RUN_TEST(test_interval_without_samples_is_empty);
    RUN_TEST(test_interval_after_gap_starts_with_new_data);
    RUN_TEST(test_session_ignores_short_load);
    RUN_TEST(test_session_measures_energy_and_duration);
    RUN_TEST(test_session_survives_short_pause);
    return UNITY_END();
}
