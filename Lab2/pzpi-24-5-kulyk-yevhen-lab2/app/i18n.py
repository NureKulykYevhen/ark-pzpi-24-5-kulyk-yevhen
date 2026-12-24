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
