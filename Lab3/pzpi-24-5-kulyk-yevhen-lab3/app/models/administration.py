"""Журнал дій, тарифи та довідник приладів."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, Index, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, IdMixin, enum_type


class AuditAction(StrEnum):
    """Дія адміністратора або подія безпеки."""

    LOGIN_SUCCEEDED = "login_succeeded"
    LOGIN_FAILED = "login_failed"
    PASSWORD_CHANGED = "password_changed"
    ACCOUNT_DELETED = "account_deleted"
    USER_CHANGED = "user_changed"
    DEVICE_REVOKED = "device_revoked"
    SETTING_CHANGED = "setting_changed"
    TARIFF_CHANGED = "tariff_changed"
    CATALOG_CHANGED = "catalog_changed"
    BACKUP_CREATED = "backup_created"
    BACKUP_RESTORED = "backup_restored"
    CERTIFICATE_REPLACED = "certificate_replaced"


class AuditRecord(IdMixin, Base):
    """Запис журналу дій.

    Зовнішнього ключа на користувача немає навмисно: журнал зберігається після
    вилучення облікового запису та відновлення бази з резервної копії.
    """

    __tablename__ = "audit_log"
    __table_args__ = (Index("ix_audit_log_occurred", "occurred_at"),)

    occurred_at: Mapped[datetime] = mapped_column(server_default=func.now())
    actor_id: Mapped[int | None] = mapped_column(BigInteger)
    action: Mapped[AuditAction] = mapped_column(enum_type(AuditAction, "action"))
    target: Mapped[str | None] = mapped_column(String(120))
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict)


class Tariff(Base):
    """Тариф і кількість джерел, доступна його власникові."""

    __tablename__ = "tariffs"
    __table_args__ = (
        CheckConstraint("monthly_price_uah >= 0", name="price_not_negative"),
        CheckConstraint("max_sources > 0", name="max_sources_positive"),
    )

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name_uk: Mapped[str] = mapped_column(String(120))
    name_en: Mapped[str] = mapped_column(String(120))
    monthly_price_uah: Mapped[Decimal] = mapped_column(Numeric(10, 2))
    max_sources: Mapped[int]


class ApplianceType(Base):
    """Типовий прилад, параметри якого підставляє клієнт."""

    __tablename__ = "appliance_types"
    __table_args__ = (
        CheckConstraint("power_w > 0", name="power_positive"),
        CheckConstraint(
            "power_uncertainty >= 0 AND power_uncertainty < 1", name="uncertainty_range"
        ),
    )

    code: Mapped[str] = mapped_column(String(32), primary_key=True)
    name_uk: Mapped[str] = mapped_column(String(120))
    name_en: Mapped[str] = mapped_column(String(120))
    power_w: Mapped[float]
    power_uncertainty: Mapped[float]
