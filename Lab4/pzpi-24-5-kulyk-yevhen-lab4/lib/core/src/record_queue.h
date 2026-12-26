#pragma once

#include <cstdint>
#include <optional>
#include <vector>

#include "record.h"

namespace core {

/// Частина буфера: записи одного запуску пристрою.
struct Segment {
    BootId boot_id{};
    std::vector<Record> records;
};

/// Енергонезалежне сховище сегментів. На пристрої це файли LittleFS.
class SegmentStorage {
public:
    virtual ~SegmentStorage() = default;

    /// Номери сегментів від найстарішого до найновішого.
    virtual std::vector<uint32_t> list() = 0;
    virtual bool load(uint32_t id, Segment& segment) = 0;
    /// Створює сегмент або неподільно замінює наявний.
    virtual bool save(uint32_t id, const Segment& segment) = 0;
    virtual bool append(uint32_t id, const Record& record) = 0;
    virtual void remove(uint32_t id) = 0;
};

/// Найстаріші непідтверджені записи одного запуску.
struct Batch {
    uint32_t segment_id = 0;
    BootId boot_id{};
    std::vector<Record> records;
};

/// Кільцевий буфер: у разі переповнення вилучає найстаріший сегмент.
class RecordQueue {
public:
    /// Сегмент із заголовком займає один блок флешпам'яті обсягом 4096 байтів.
    static constexpr size_t RECORDS_PER_SEGMENT = 170;
    /// 180 · 170 записів по 10 с – це 85 годин роботи без зв'язку.
    static constexpr size_t MAX_SEGMENTS = 180;

    RecordQueue(SegmentStorage& storage, const BootId& boot_id, size_t max_segments = MAX_SEGMENTS)
        : storage_(storage), boot_id_(boot_id), max_segments_(max_segments) {}

    /// Читає перелік сегментів, які залишилися після попередніх запусків.
    void begin();

    /// Додає запис і призначає йому порядковий номер.
    bool push(Record record);

    /// Повертає до limit записів із визначеним часом UTC.
    Batch peek(size_t limit);

    /// Вилучає підтверджені записи.
    void confirm(const Batch& batch);

    /// Замінює час від запуску на UTC, коли годинник синхронізовано.
    void resolveTimes(uint32_t boot_started_utc_s);

    size_t size() const { return size_; }
    size_t capacity() const { return max_segments_ * RECORDS_PER_SEGMENT; }
    uint32_t lostCount() const { return lost_; }

private:
    struct SegmentInfo {
        uint32_t id;
        size_t size;
        /// Скільки перших записів уже підтвердив сервер.
        size_t confirmed;
    };

    bool startSegment(const Record& record);
    void dropOldest();
    void removeFront();

    /// Обчислює час записів; невідомий початок запуску оцінює за його завершенням.
    bool resolveSegment(Segment& segment, std::optional<uint32_t>& started_utc_s,
                        uint32_t limit_utc_s) const;

    SegmentStorage& storage_;
    BootId boot_id_;
    size_t max_segments_;
    std::vector<SegmentInfo> segments_;
    size_t size_ = 0;
    uint32_t next_id_ = 1;
    uint32_t next_sequence_no_ = 0;
    uint32_t lost_ = 0;
    /// Чи належить останній сегмент поточному запуску.
    bool is_open_ = false;
};

}  // namespace core
