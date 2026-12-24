"""Схеми облікових записів і автентифікації."""

from datetime import datetime
from typing import Annotated

from pydantic import AfterValidator, EmailStr, Field

from app.models import Locale, SystemRole, TemperatureUnit
from app.schemas.common import InputModel, Name, OutputModel, TimeZone

# Адреси зберігаються в нижньому регістрі, щоб не створювати дублікатів.
Email = Annotated[EmailStr, AfterValidator(str.lower)]
Password = Annotated[str, Field(min_length=10, max_length=128)]


class UserCreate(InputModel):
    """Дані для реєстрації."""

    email: Email
    password: Password
    full_name: Name
    locale: Locale = Locale.UK
    time_zone: TimeZone = "Europe/Kyiv"


class UserUpdate(InputModel):
    """Зміни профілю; незазначені поля лишаються без змін."""

    full_name: Name = None
    locale: Locale = None
    time_zone: TimeZone = None
    temperature_unit: TemperatureUnit = None


class PasswordChange(InputModel):
    """Зміна пароля."""

    current_password: str
    new_password: Password


class AccountDeletion(InputModel):
    """Підтвердження вилучення облікового запису."""

    password: str


class UserRead(OutputModel):
    """Профіль користувача."""

    id: int
    email: str
    full_name: str
    system_role: SystemRole
    locale: Locale
    time_zone: str
    temperature_unit: TemperatureUnit
    tariff_code: str
    created_at: datetime


class LoginRequest(InputModel):
    """Облікові дані для входу."""

    email: Email
    password: str


class RefreshRequest(InputModel):
    """Маркер оновлення."""

    refresh_token: str


class TokenPair(OutputModel):
    """Маркери доступу та оновлення."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
