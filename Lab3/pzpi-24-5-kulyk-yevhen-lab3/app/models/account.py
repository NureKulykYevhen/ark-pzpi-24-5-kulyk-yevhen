"""Облікові записи та сеанси користувачів."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.administration import Tariff
from app.models.base import Base, CreatedAtMixin, IdMixin, enum_type

DEFAULT_TARIFF = "basic"


class SystemRole(StrEnum):
    """Роль користувача в системі загалом."""

    USER = "user"
    DATA_ADMIN = "data_admin"
    SYSTEM_ADMIN = "system_admin"


class Locale(StrEnum):
    """Мова інтерфейсу."""

    UK = "uk"
    EN = "en"


class TemperatureUnit(StrEnum):
    """Одиниця, у якій клієнт показує температуру."""

    CELSIUS = "celsius"
    FAHRENHEIT = "fahrenheit"


class User(IdMixin, CreatedAtMixin, Base):
    """Користувач системи."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(120))
    system_role: Mapped[SystemRole] = mapped_column(
        enum_type(SystemRole, "system_role"), default=SystemRole.USER
    )
    locale: Mapped[Locale] = mapped_column(enum_type(Locale, "locale"), default=Locale.UK)
    time_zone: Mapped[str] = mapped_column(String(64), default="Europe/Kyiv")
    temperature_unit: Mapped[TemperatureUnit] = mapped_column(
        enum_type(TemperatureUnit, "temperature_unit"), default=TemperatureUnit.CELSIUS
    )
    is_active: Mapped[bool] = mapped_column(default=True)
    tariff_code: Mapped[str] = mapped_column(ForeignKey("tariffs.code"), default=DEFAULT_TARIFF)

    tariff: Mapped[Tariff] = relationship()


class UserSession(IdMixin, CreatedAtMixin, Base):
    """Сеанс автентифікації; зберігається лише геш маркера оновлення."""

    __tablename__ = "user_sessions"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]

    user: Mapped[User] = relationship()
