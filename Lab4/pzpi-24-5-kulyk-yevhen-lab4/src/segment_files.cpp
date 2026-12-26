#include "segment_files.h"

#include <LittleFS.h>

#include <algorithm>

namespace {

constexpr const char* PARTITION = "queue";
constexpr const char* DIRECTORY = "/q";
constexpr const char* TEMPORARY_FILE = "/segment.tmp";

String pathOf(uint32_t id) { return String(DIRECTORY) + "/" + id; }

template <typename T>
bool writeValue(File& file, const T& value) {
    return file.write(reinterpret_cast<const uint8_t*>(&value), sizeof(T)) == sizeof(T);
}

template <typename T>
bool readValue(File& file, T& value) {
    return file.read(reinterpret_cast<uint8_t*>(&value), sizeof(T)) == sizeof(T);
}

}  // namespace

bool SegmentFiles::begin() {
    constexpr bool FORMAT_ON_FAIL = true;
    constexpr uint8_t MAX_OPEN_FILES = 4;
    if (!LittleFS.begin(FORMAT_ON_FAIL, "/littlefs", MAX_OPEN_FILES, PARTITION)) return false;
    return LittleFS.mkdir(DIRECTORY);
}

void SegmentFiles::format() {
    LittleFS.format();
    LittleFS.mkdir(DIRECTORY);
}

std::vector<uint32_t> SegmentFiles::list() {
    std::vector<uint32_t> ids;
    File directory = LittleFS.open(DIRECTORY);
    for (File file = directory.openNextFile(); file; file = directory.openNextFile()) {
        ids.push_back(strtoul(file.name(), nullptr, 10));
    }
    std::sort(ids.begin(), ids.end());
    return ids;
}

bool SegmentFiles::load(uint32_t id, core::Segment& segment) {
    File file = LittleFS.open(pathOf(id), FILE_READ);
    if (!file || !readValue(file, segment.boot_id)) return false;
    segment.records.clear();
    segment.records.reserve(file.size() / sizeof(core::Record));
    core::Record record;
    // Недописаний під час вимкнення живлення запис відкидається.
    while (readValue(file, record) && record.isIntact()) segment.records.push_back(record);
    return true;
}

bool SegmentFiles::save(uint32_t id, const core::Segment& segment) {
    {
        File file = LittleFS.open(TEMPORARY_FILE, FILE_WRITE);
        if (!file || !writeValue(file, segment.boot_id)) return false;
        for (const core::Record& record : segment.records) {
            if (!writeValue(file, record)) return false;
        }
    }
    return LittleFS.rename(TEMPORARY_FILE, pathOf(id));
}

bool SegmentFiles::append(uint32_t id, const core::Record& record) {
    File file = LittleFS.open(pathOf(id), FILE_APPEND);
    return file && writeValue(file, record);
}

void SegmentFiles::remove(uint32_t id) { LittleFS.remove(pathOf(id)); }
