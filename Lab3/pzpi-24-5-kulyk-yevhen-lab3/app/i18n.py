"""Локалізовані тексти повідомлень API."""

from app.models import Locale

MESSAGES: dict[str, dict[Locale, str]] = {
    "validation_error": {
        Locale.UK: "Запит містить некоректні дані.",
        Locale.EN: "The request contains invalid data.",
    },
    "not_authenticated": {
        Locale.UK: "Потрібна автентифікація.",
        Locale.EN: "Authentication is required.",
    },
    "invalid_credentials": {
        Locale.UK: "Неправильна електронна пошта або пароль.",
        Locale.EN: "The email or password is incorrect.",
    },
    "invalid_refresh_token": {
        Locale.UK: "Маркер оновлення недійсний або прострочений.",
        Locale.EN: "The refresh token is invalid or expired.",
    },
    "invalid_device_key": {
        Locale.UK: "Пристрій не розпізнано або його доступ відкликано.",
        Locale.EN: "The device is unknown or its access has been revoked.",
    },
    "forbidden": {
        Locale.UK: "Для цієї дії потрібна роль власника об'єкта.",
        Locale.EN: "This action requires the site owner role.",
    },
    "not_found": {
        Locale.UK: "Запитаний ресурс не знайдено.",
        Locale.EN: "The requested resource was not found.",
    },
    "user_not_found": {
        Locale.UK: "Користувача з такою електронною поштою не знайдено.",
        Locale.EN: "No user with this email was found.",
    },
    "email_taken": {
        Locale.UK: "Обліковий запис із такою електронною поштою вже існує.",
        Locale.EN: "An account with this email already exists.",
    },
    "conflict": {
        Locale.UK: "Запис суперечить наявним даним.",
        Locale.EN: "The record conflicts with existing data.",
    },
    "resource_in_use": {
        Locale.UK: "Запис використовується іншими даними, тому його не можна вилучити.",
        Locale.EN: "The record is used by other data and cannot be deleted.",
    },
    "last_owner": {
        Locale.UK: "Об'єкт повинен мати щонайменше одного власника.",
        Locale.EN: "A site must have at least one owner.",
    },
    "device_already_assigned": {
        Locale.UK: "Джерело вже має чинний вимірювальний пристрій.",
        Locale.EN: "The power source already has an active device.",
    },
    "device_revoked": {
        Locale.UK: "Доступ пристрою вже відкликано.",
        Locale.EN: "The device has already been revoked.",
    },
    "outage_already_active": {
        Locale.UK: "На об'єкті вже є незавершене відключення.",
        Locale.EN: "The site already has an ongoing outage.",
    },
    "session_already_active": {
        Locale.UK: "Джерело вже має незавершений сеанс роботи.",
        Locale.EN: "The power source already has an ongoing session.",
    },
    "invalid_period": {
        Locale.UK: "Час завершення має бути пізнішим за час початку.",
        Locale.EN: "The end time must be later than the start time.",
    },
    "invalid_reference": {
        Locale.UK: "Пов'язаний запис не існує або належить іншому об'єкту.",
        Locale.EN: "A related record does not exist or belongs to another site.",
    },
    "outage_kind_mismatch": {
        Locale.UK: "Відключення можна вказати лише для сеансу типу «outage».",
        Locale.EN: "An outage can only be set for a session of the “outage” kind.",
    },
    "admin_required": {
        Locale.UK: "Для цієї дії потрібна роль адміністратора.",
        Locale.EN: "This action requires an administrator role.",
    },
    "own_account": {
        Locale.UK: "Власну роль або доступ змінити не можна.",
        Locale.EN: "You cannot change your own role or access.",
    },
    "unknown_tariff": {
        Locale.UK: "Указаного тарифу не існує.",
        Locale.EN: "The specified tariff does not exist.",
    },
    "source_limit_reached": {
        Locale.UK: "Тариф власника не дає змоги додати більше джерел.",
        Locale.EN: "The owner's tariff does not allow more power sources.",
    },
    "setting_out_of_range": {
        Locale.UK: "Значення параметра виходить за допустимі межі.",
        Locale.EN: "The setting value is outside the allowed range.",
    },
    "load_required": {
        Locale.UK: "Укажіть профіль або потужність навантаження: вимірювань сеансу ще немає.",
        Locale.EN: "Specify a load profile or power: there are no session measurements yet.",
    },
    "invalid_import": {
        Locale.UK: "Файл імпорту має неправильний формат або значення.",
        Locale.EN: "The import file has an invalid format or values.",
    },
    "invalid_certificate": {
        Locale.UK: "Сертифікат нечинний або не відповідає закритому ключу.",
        Locale.EN: "The certificate is not valid or does not match the private key.",
    },
    "backup_incompatible": {
        Locale.UK: "Копію створено для іншої версії структури бази даних.",
        Locale.EN: "The backup was created for a different database schema version.",
    },
    "backup_failed": {
        Locale.UK: "Операцію з резервною копією не виконано; дані не змінено.",
        Locale.EN: "The backup operation failed; no data was changed.",
    },
}


def parse_locale(accept_language: str | None) -> Locale:
    """Вибирає першу підтримувану мову із заголовка Accept-Language."""
    for item in (accept_language or "").split(","):
        language = item.split(";")[0].strip().lower().split("-")[0]
        if language in {locale.value for locale in Locale}:
            return Locale(language)
    return Locale.UK


def translate(code: str, locale: Locale) -> str:
    """Повертає текст повідомлення вибраною мовою."""
    return MESSAGES[code][locale]
