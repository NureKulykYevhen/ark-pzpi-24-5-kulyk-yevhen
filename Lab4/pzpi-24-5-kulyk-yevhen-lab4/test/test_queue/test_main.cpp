#include <unity.h>

#include <map>

#include "record_queue.h"

using namespace core;

void setUp() {}
void tearDown() {}

namespace {

constexpr uint32_t UTC_S = 1800000000;
const BootId FIRST_BOOT{1};
const BootId SECOND_BOOT{2};
const BootId THIRD_BOOT{3};

/// Замінює файлову систему; вміст зберігається між «запусками».
class MemoryStorage : public SegmentStorage {
public:
    std::map<uint32_t, Segment> segments;
    bool is_failing = false;

    std::vector<uint32_t> list() override {
        std::vector<uint32_t> ids;
        for (const auto& item : segments) ids.push_back(item.first);
        return ids;
    }
    bool load(uint32_t id, Segment& segment) override {
        const auto item = segments.find(id);
        if (item == segments.end()) return false;
        segment = item->second;
        return true;
    }
    bool save(uint32_t id, const Segment& segment) override {
        if (!is_failing) segments[id] = segment;
        return !is_failing;
    }
    bool append(uint32_t id, const Record& record) override {
        if (!is_failing) segments[id].records.push_back(record);
        return !is_failing;
    }
    void remove(uint32_t id) override { segments.erase(id); }
};

Record makeRecord(uint32_t time_s, bool is_uptime = false) {
    Record record;
    record.time_s = time_s;
    record.duration_ds = 100;
    record.set(Record::TIME_IS_UPTIME, is_uptime);
    return record;
}

void fill(RecordQueue& queue, size_t count) {
    for (size_t i = 0; i < count; i++) queue.push(makeRecord(UTC_S + i * 10));
}

void test_record_checksum_detects_damage() {
    Record record = makeRecord(UTC_S);
    record.seal();
    TEST_ASSERT_TRUE(record.isIntact());
    record.power_mw ^= 1;
    TEST_ASSERT_FALSE(record.isIntact());
    TEST_ASSERT_FALSE(Record{}.isIntact());
}

void test_capacity_covers_72_hours() {
    MemoryStorage storage;
    const RecordQueue queue(storage, FIRST_BOOT);
    TEST_ASSERT_GREATER_OR_EQUAL(72 * 3600 / 10, queue.capacity());
}

void test_records_stay_until_confirmed() {
    MemoryStorage storage;
    RecordQueue queue(storage, FIRST_BOOT);
    fill(queue, 5);
    const Batch batch = queue.peek(3);
    TEST_ASSERT_EQUAL(3, batch.records.size());
    TEST_ASSERT_EQUAL(5, queue.size());
    queue.confirm(batch);
    TEST_ASSERT_EQUAL(2, queue.size());
    TEST_ASSERT_EQUAL(3, queue.peek(10).records.front().sequence_no);
}

void test_confirmed_segment_is_removed() {
    MemoryStorage storage;
    RecordQueue queue(storage, FIRST_BOOT);
    fill(queue, 2);
    queue.confirm(queue.peek(10));
    TEST_ASSERT_TRUE(storage.segments.empty());
    queue.push(makeRecord(UTC_S));
    TEST_ASSERT_EQUAL(2, queue.peek(10).records.front().sequence_no);
}

void test_record_added_during_exchange_is_kept() {
    MemoryStorage storage;
    RecordQueue queue(storage, FIRST_BOOT);
    fill(queue, 2);
    const Batch batch = queue.peek(10);
    queue.push(makeRecord(UTC_S + 20));
    queue.confirm(batch);
    TEST_ASSERT_EQUAL(1, queue.size());
    TEST_ASSERT_EQUAL(2, queue.peek(10).records.front().sequence_no);
}

void test_overflow_drops_oldest_segment() {
    MemoryStorage storage;
    RecordQueue queue(storage, FIRST_BOOT, 2);
    fill(queue, 2 * RecordQueue::RECORDS_PER_SEGMENT + 1);
    TEST_ASSERT_EQUAL(RecordQueue::RECORDS_PER_SEGMENT, queue.lostCount());
    TEST_ASSERT_EQUAL(RecordQueue::RECORDS_PER_SEGMENT + 1, queue.size());
    TEST_ASSERT_EQUAL(RecordQueue::RECORDS_PER_SEGMENT, queue.peek(1).records[0].sequence_no);
}

void test_confirm_after_overflow_keeps_new_records() {
    MemoryStorage storage;
    RecordQueue queue(storage, FIRST_BOOT, 1);
    fill(queue, RecordQueue::RECORDS_PER_SEGMENT);
    const Batch batch = queue.peek(10);
    queue.push(makeRecord(UTC_S));
    queue.confirm(batch);
    TEST_ASSERT_EQUAL(1, queue.size());
}

void test_records_survive_restart() {
    MemoryStorage storage;
    RecordQueue before(storage, FIRST_BOOT);
    fill(before, 3);
    RecordQueue after(storage, SECOND_BOOT);
    after.begin();
    after.push(makeRecord(UTC_S + 100));
    const Batch batch = after.peek(10);
    // Пакет містить записи лише одного запуску.
    TEST_ASSERT_EQUAL(3, batch.records.size());
    TEST_ASSERT_TRUE(batch.boot_id == FIRST_BOOT);
    after.confirm(batch);
    TEST_ASSERT_TRUE(after.peek(10).boot_id == SECOND_BOOT);
}

void test_unsynchronized_records_wait_for_clock() {
    MemoryStorage storage;
    RecordQueue queue(storage, FIRST_BOOT);
    queue.push(makeRecord(10, true));
    TEST_ASSERT_TRUE(queue.peek(10).records.empty());
    queue.resolveTimes(UTC_S);
    const Batch batch = queue.peek(10);
    TEST_ASSERT_EQUAL(UTC_S + 10, batch.records[0].time_s);
    TEST_ASSERT_FALSE(batch.records[0].has(Record::TIME_APPROXIMATE));
    TEST_ASSERT_TRUE(batch.records[0].isIntact());
}

void test_time_of_previous_boots_is_approximate() {
    MemoryStorage storage;
    RecordQueue first(storage, FIRST_BOOT);
    first.push(makeRecord(0, true));
    first.push(makeRecord(10, true));
    RecordQueue second(storage, SECOND_BOOT);
    second.begin();
    second.push(makeRecord(30, true));
    RecordQueue third(storage, THIRD_BOOT);
    third.begin();
    third.resolveTimes(UTC_S);

    // Другий запуск завершився в UTC_S, а почався на 40 с раніше.
    const Batch oldest = third.peek(10);
    TEST_ASSERT_EQUAL(UTC_S - 10 - 20, oldest.records[0].time_s);
    TEST_ASSERT_EQUAL(UTC_S - 10 - 10, oldest.records[1].time_s);
    TEST_ASSERT_TRUE(oldest.records[0].has(Record::TIME_APPROXIMATE));
    third.confirm(oldest);
    TEST_ASSERT_EQUAL(UTC_S - 10, third.peek(10).records[0].time_s);
}

void test_resolved_time_does_not_change_again() {
    MemoryStorage storage;
    RecordQueue queue(storage, FIRST_BOOT);
    queue.push(makeRecord(10, true));
    queue.resolveTimes(UTC_S);
    queue.resolveTimes(UTC_S + 5);
    TEST_ASSERT_EQUAL(UTC_S + 10, queue.peek(1).records[0].time_s);
}

void test_interrupted_resolution_can_continue() {
    MemoryStorage storage;
    // Живлення зникло, коли новіший сегмент запуску вже мав час UTC.
    storage.segments[1] = {FIRST_BOOT, {makeRecord(0, true), makeRecord(10, true)}};
    storage.segments[2] = {FIRST_BOOT, {makeRecord(UTC_S)}};
    RecordQueue queue(storage, SECOND_BOOT);
    queue.begin();
    queue.resolveTimes(UTC_S + 500);
    TEST_ASSERT_EQUAL(UTC_S - 10, queue.peek(10).records[1].time_s);
}

void test_storage_failure_is_counted() {
    MemoryStorage storage;
    RecordQueue queue(storage, FIRST_BOOT);
    storage.is_failing = true;
    TEST_ASSERT_FALSE(queue.push(makeRecord(UTC_S)));
    TEST_ASSERT_EQUAL(1, queue.lostCount());
    TEST_ASSERT_EQUAL(0, queue.size());
}

void test_unreadable_segment_does_not_block_queue() {
    MemoryStorage storage;
    RecordQueue queue(storage, FIRST_BOOT);
    fill(queue, RecordQueue::RECORDS_PER_SEGMENT + 1);
    storage.segments.erase(storage.segments.begin());
    TEST_ASSERT_EQUAL(1, queue.peek(10).records.size());
    TEST_ASSERT_EQUAL(RecordQueue::RECORDS_PER_SEGMENT, queue.lostCount());
}

}  // namespace

int main() {
    UNITY_BEGIN();
    RUN_TEST(test_record_checksum_detects_damage);
    RUN_TEST(test_capacity_covers_72_hours);
    RUN_TEST(test_records_stay_until_confirmed);
    RUN_TEST(test_confirmed_segment_is_removed);
    RUN_TEST(test_record_added_during_exchange_is_kept);
    RUN_TEST(test_overflow_drops_oldest_segment);
    RUN_TEST(test_confirm_after_overflow_keeps_new_records);
    RUN_TEST(test_records_survive_restart);
    RUN_TEST(test_unsynchronized_records_wait_for_clock);
    RUN_TEST(test_time_of_previous_boots_is_approximate);
    RUN_TEST(test_resolved_time_does_not_change_again);
    RUN_TEST(test_interrupted_resolution_can_continue);
    RUN_TEST(test_storage_failure_is_counted);
    RUN_TEST(test_unreadable_segment_does_not_block_queue);
    return UNITY_END();
}
