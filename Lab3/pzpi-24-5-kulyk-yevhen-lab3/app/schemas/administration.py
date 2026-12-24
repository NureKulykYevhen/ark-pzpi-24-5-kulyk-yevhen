"""Схеми адміністрування."""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Any

from pydantic import Field, StringConstraints

from app.models import AuditAction, SystemRole
from app.schemas.account import UserRead
from app.schemas.common import FiniteFloat, InputModel, Name, OutputModel, PositiveFloat
from app.schemas.load import Uncertainty

Code = Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{2,32}$")]
Price = Annotated[Decimal, Field(ge=0, max_digits=10, decimal_places=2)]


class DataFormat(StrEnum):
    """Формат експорту та імпорту."""

    CSV = "csv"
    JSON = "json"


MEDIA_TYPES = {DataFormat.CSV: "text/csv", DataFormat.JSON: "application/json"}


class UserAdminUpdate(InputModel):
    """Зміни облікового запису, доступні адміністраторові."""

    system_role: SystemRole = None
    is_active: bool = None
    tariff_code: Code = None


class UserAdminRead(UserRead):
    """Обліковий запис із даними для адміністратора."""

    is_active: bool


class SettingRead(OutputModel):
    """Параметр обчислень."""

    key: str
    value: float


class SettingUpdate(InputModel):
    """Нове значення параметра."""

    value: FiniteFloat


class TariffRead(OutputModel):
    """Тариф."""

    code: str
    name_uk: str
    name_en: str
    monthly_price_uah: float
    max_sources: int


class TariffUpdate(InputModel):
    """Зміни тарифу."""

    name_uk: Name = None
    name_en: Name = None
    monthly_price_uah: Price = None
    max_sources: Annotated[int, Field(ge=1, le=1000)] = None


class ApplianceTypeWrite(InputModel):
    """Запис довідника приладів."""

    code: Code
    name_uk: Name
    name_en: Name
    power_w: PositiveFloat
    power_uncertainty: Uncertainty


class ApplianceTypeRead(OutputModel):
    """Типовий прилад."""

    code: str
    name_uk: str
    name_en: str
    power_w: float
    power_uncertainty: float


class ImportResult(OutputModel):
    """Кількість доданих і оновлених записів."""

    created: int
    updated: int


class AuditRead(OutputModel):
    """Запис журналу дій."""

    id: int
    occurred_at: datetime
    actor_id: int | None
    action: AuditAction
    target: str | None
    details: dict[str, Any]


class BackupRead(OutputModel):
    """Резервна копія."""

    name: str
    created_at: datetime
    schema_version: str
    size_bytes: int


class CertificateWrite(InputModel):
    """Новий сертифікат і закритий ключ у форматі PEM."""

    certificate_pem: Annotated[str, Field(max_length=65536)]
    private_key_pem: Annotated[str, Field(max_length=16384)]


class CertificateRead(OutputModel):
    """Відомості про сертифікат."""

    subject: str
    issuer: str
    serial_number: str
    valid_from: datetime
    valid_to: datetime
    days_left: int
    needs_renewal: bool


class SystemStatus(OutputModel):
    """Показники роботи системи."""

    users: int
    blocked_users: int
    sites: int
    devices: int
    devices_online: int
    active_outages: int
    measurements_last_day: int
    events_last_day: int
    database_size_bytes: int
    last_backup_at: datetime | None
    certificate_days_left: int | None
