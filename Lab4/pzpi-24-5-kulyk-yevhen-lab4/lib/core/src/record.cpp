#include "record.h"

namespace core {

namespace {

/// CRC-8 з поліномом x^8 + x^2 + x + 1.
uint8_t crc8(const uint8_t* data, size_t size) {
    constexpr uint8_t POLYNOMIAL = 0x07;
    // Ненульове початкове значення відрізняє справжній запис від стертих нулів.
    uint8_t crc = 0xFF;
    for (size_t i = 0; i < size; i++) {
        crc ^= data[i];
        for (int bit = 0; bit < 8; bit++) {
            crc = static_cast<uint8_t>((crc & 0x80) ? (crc << 1) ^ POLYNOMIAL : crc << 1);
        }
    }
    return crc;
}

uint8_t computeChecksum(const Record& record) {
    return crc8(reinterpret_cast<const uint8_t*>(&record), offsetof(Record, checksum));
}

}  // namespace

void Record::set(Flag flag, bool value) {
    flags = static_cast<uint8_t>(value ? flags | flag : flags & ~flag);
}

void Record::seal() { checksum = computeChecksum(*this); }

bool Record::isIntact() const { return checksum == computeChecksum(*this); }

}  // namespace core
