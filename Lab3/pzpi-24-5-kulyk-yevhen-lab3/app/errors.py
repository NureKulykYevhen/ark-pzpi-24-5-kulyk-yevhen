"""Помилки предметної області та їх перетворення на відповіді HTTP."""

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError

from app.i18n import parse_locale, translate

# Коди SQLSTATE, за якими розрізняють порушення обмежень PostgreSQL.
FOREIGN_KEY_VIOLATION = "23503"
CHECK_VIOLATION = "23514"

# Правила, які гарантує сама СУБД навіть за одночасних запитів.
CONSTRAINT_ERROR_CODES = {
    "uq_users_email": "email_taken",
    "uq_devices_active_source": "device_already_assigned",
    "uq_outages_active_site": "outage_already_active",
    "uq_discharge_sessions_active_source": "session_already_active",
    "ck_outages_period": "invalid_period",
    "ck_discharge_sessions_period": "invalid_period",
    "ck_discharge_sessions_outage_kind": "outage_kind_mismatch",
}


class AppError(Exception):
    """Очікувана помилка з кодом, за яким добирається локалізований текст."""

    status_code = status.HTTP_400_BAD_REQUEST

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class UnauthorizedError(AppError):
    """Особу користувача або пристрою не підтверджено."""

    status_code = status.HTTP_401_UNAUTHORIZED


class ForbiddenError(AppError):
    """Ролі користувача недостатньо для дії."""

    status_code = status.HTTP_403_FORBIDDEN

    def __init__(self, code: str = "forbidden") -> None:
        super().__init__(code)


class NotFoundError(AppError):
    """Ресурс не існує або недоступний користувачеві."""

    status_code = status.HTTP_404_NOT_FOUND

    def __init__(self, code: str = "not_found") -> None:
        super().__init__(code)


class ConflictError(AppError):
    """Дія суперечить поточному стану даних."""

    status_code = status.HTTP_409_CONFLICT


class UnprocessableError(AppError):
    """Значення правильні окремо, але несумісні між собою."""

    status_code = 422


class ServiceError(AppError):
    """Допоміжна програма або сервіс не виконали операції."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE


def error_response(
    request: Request, status_code: int, code: str, details: list[dict] | None = None
) -> JSONResponse:
    """Формує відповідь єдиної структури мовою клієнта."""
    locale = parse_locale(request.headers.get("Accept-Language"))
    body = {"code": code, "message": translate(code, locale), "details": details or []}
    headers = {"Content-Language": locale.value}
    if status_code == status.HTTP_401_UNAUTHORIZED:
        headers["WWW-Authenticate"] = "Bearer"
    return JSONResponse({"error": body}, status_code=status_code, headers=headers)


def handle_app_error(request: Request, error: AppError) -> JSONResponse:
    """Обробляє очікувані помилки застосунку."""
    return error_response(request, error.status_code, error.code)


def handle_validation_error(request: Request, error: RequestValidationError) -> JSONResponse:
    """Указує некоректні поля, не повертаючи надісланих значень."""
    details = [
        {"field": ".".join(str(part) for part in item["loc"]), "type": item["type"]}
        for item in error.errors()
    ]
    return error_response(request, 422, "validation_error", details)


def handle_integrity_error(request: Request, error: IntegrityError) -> JSONResponse:
    """Перетворює порушення обмеження БД на зрозумілу клієнтові помилку."""
    diagnostics = error.orig.diag
    if diagnostics.sqlstate == CHECK_VIOLATION:
        status_code, default_code = 422, "validation_error"
    elif diagnostics.sqlstate == FOREIGN_KEY_VIOLATION:
        status_code, default_code = status.HTTP_409_CONFLICT, "resource_in_use"
    else:
        status_code, default_code = status.HTTP_409_CONFLICT, "conflict"
    code = CONSTRAINT_ERROR_CODES.get(diagnostics.constraint_name, default_code)
    return error_response(request, status_code, code)


def register_error_handlers(app: FastAPI) -> None:
    """Під'єднує оброблювачі помилок до застосунку."""
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(IntegrityError, handle_integrity_error)
