#pragma once

#include "record_queue.h"

/// Сегменти буфера у файлах LittleFS: ідентифікатор запуску, а за ним записи.
class SegmentFiles : public core::SegmentStorage {
public:
    bool begin();
    /// Стирає всі записи.
    void format();

    std::vector<uint32_t> list() override;
    bool load(uint32_t id, core::Segment& segment) override;
    bool save(uint32_t id, const core::Segment& segment) override;
    bool append(uint32_t id, const core::Record& record) override;
    void remove(uint32_t id) override;
};
