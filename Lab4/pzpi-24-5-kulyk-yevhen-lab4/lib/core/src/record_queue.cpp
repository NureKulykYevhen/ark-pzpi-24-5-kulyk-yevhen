#include "record_queue.h"

#include <algorithm>

namespace core {

void RecordQueue::begin() {
    for (uint32_t id : storage_.list()) {
        next_id_ = id + 1;
        Segment segment;
        if (!storage_.load(id, segment) || segment.records.empty()) {
            storage_.remove(id);
            continue;
        }
        segments_.push_back({id, segment.records.size(), 0});
        size_ += segment.records.size();
    }
}

bool RecordQueue::push(Record record) {
    record.sequence_no = next_sequence_no_++;
    record.seal();
    if (is_open_ && !segments_.empty() && segments_.back().size < RECORDS_PER_SEGMENT) {
        if (!storage_.append(segments_.back().id, record)) {
            lost_++;
            return false;
        }
        segments_.back().size++;
        size_++;
        return true;
    }
    return startSegment(record);
}

bool RecordQueue::startSegment(const Record& record) {
    if (segments_.size() >= max_segments_) dropOldest();
    if (!storage_.save(next_id_, {boot_id_, {record}})) {
        lost_++;
        return false;
    }
    segments_.push_back({next_id_++, 1, 0});
    size_++;
    is_open_ = true;
    return true;
}

Batch RecordQueue::peek(size_t limit) {
    while (!segments_.empty()) {
        const SegmentInfo& front = segments_.front();
        Segment segment;
        if (!storage_.load(front.id, segment) || segment.records.size() <= front.confirmed) {
            // Пошкоджений сегмент не повинен зупиняти передавання решти.
            dropOldest();
            continue;
        }
        Batch batch{front.id, segment.boot_id, {}};
        for (size_t i = front.confirmed; i < segment.records.size(); i++) {
            const Record& record = segment.records[i];
            if (batch.records.size() == limit || record.has(Record::TIME_IS_UPTIME)) break;
            batch.records.push_back(record);
        }
        return batch;
    }
    return {};
}

void RecordQueue::confirm(const Batch& batch) {
    // Доки тривав обмін, переповнений буфер міг вилучити цей сегмент.
    if (segments_.empty() || segments_.front().id != batch.segment_id) return;
    SegmentInfo& front = segments_.front();
    const size_t count = std::min(batch.records.size(), front.size - front.confirmed);
    front.confirmed += count;
    size_ -= count;
    if (front.confirmed == front.size) removeFront();
}

void RecordQueue::dropOldest() {
    const size_t unconfirmed = segments_.front().size - segments_.front().confirmed;
    lost_ += unconfirmed;
    size_ -= unconfirmed;
    removeFront();
}

void RecordQueue::removeFront() {
    storage_.remove(segments_.front().id);
    segments_.erase(segments_.begin());
    if (segments_.empty()) is_open_ = false;
}

void RecordQueue::resolveTimes(uint32_t boot_started_utc_s) {
    BootId boot_id = boot_id_;
    std::optional<uint32_t> started_utc_s = boot_started_utc_s;
    // Від найновішого сегмента до найстарішого: попередній запуск
    // завершився не пізніше, ніж почався наступний.
    uint32_t limit_utc_s = boot_started_utc_s;
    for (auto info = segments_.rbegin(); info != segments_.rend(); ++info) {
        Segment segment;
        if (!storage_.load(info->id, segment) || segment.records.empty()) continue;
        if (segment.boot_id != boot_id) {
            boot_id = segment.boot_id;
            started_utc_s.reset();
        }
        if (resolveSegment(segment, started_utc_s, limit_utc_s)) storage_.save(info->id, segment);
        limit_utc_s = std::min(limit_utc_s, segment.records.front().time_s);
    }
}

bool RecordQueue::resolveSegment(Segment& segment, std::optional<uint32_t>& started_utc_s,
                                 uint32_t limit_utc_s) const {
    std::vector<Record>& records = segment.records;
    const auto last = std::find_if(records.rbegin(), records.rend(), [](const Record& record) {
        return record.has(Record::TIME_IS_UPTIME);
    });
    if (last == records.rend()) return false;
    if (!started_utc_s) {
        const uint32_t end_utc_s = last == records.rbegin() ? limit_utc_s : (last - 1)->time_s;
        started_utc_s = end_utc_s - last->endTimeS();
    }
    for (Record& record : records) {
        if (!record.has(Record::TIME_IS_UPTIME)) continue;
        record.time_s += *started_utc_s;
        record.set(Record::TIME_IS_UPTIME, false);
        record.set(Record::TIME_APPROXIMATE, segment.boot_id != boot_id_);
        record.seal();
    }
    return true;
}

}  // namespace core
