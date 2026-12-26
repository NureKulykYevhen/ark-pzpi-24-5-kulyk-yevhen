#pragma once

#include <cstddef>
#include <cstdint>
#include <string>

#include "record.h"
#include "record_queue.h"
#include "settings.h"

namespace core {

/// Адреса сервера з параметра server_url.
struct ServerAddress {
    std::string host;
    uint16_t port = 443;
    std::string base_path;
};

ServerAddress parseServerUrl(const std::string& url);

/// Робить із випадкових байтів ідентифікатор UUID версії 4.
BootId makeUuid(BootId random_bytes);
std::string formatUuid(const BootId& id);
std::string formatUtc(uint32_t time_s);

/// Тіло запиту POST /measurements/batch.
std::string buildBatch(const Batch& batch);

/// Що робити із записами після відповіді сервера.
enum class SendResult {
    /// Записи збережено, їх можна вилучити.
    CONFIRMED,
    /// Сервер ніколи не прийме цей пакет.
    REJECTED,
    /// Ключ недійсний: потрібна дія користувача.
    UNAUTHORIZED,
    /// Тимчасовий збій.
    FAILED,
};

SendResult classifyResponse(int status, const std::string& body, size_t sent_count);

/// Паузи між спробами: 5, 10, 20… до 300 с із випадковим відхиленням.
class RetryPolicy {
public:
    /// random – рівномірно розподілене випадкове число.
    uint32_t nextDelayMs(uint32_t random);
    void reset() { attempt_ = 0; }

    static constexpr uint32_t FIRST_DELAY_MS = 5000;
    static constexpr uint32_t MAX_DELAY_MS = 300000;

private:
    uint32_t attempt_ = 0;
};

/// Налаштування для вебсторінки. Секретні значення не передаються.
std::string settingsToJson(const Settings& settings);

/// Змінює лише наявні поля. Повертає false, якщо JSON або тип поля хибний.
bool applySettingsJson(const std::string& json, Settings& settings);

}  // namespace core
