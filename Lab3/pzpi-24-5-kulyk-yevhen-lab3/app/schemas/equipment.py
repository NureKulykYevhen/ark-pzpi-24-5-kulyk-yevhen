"""Схеми джерел живлення, пристроїв і калібрувань."""

from datetime import datetime
from typing import Annotated

from pydantic import StringConstraints

from app.schemas.common import (
    FiniteFloat,
    InputModel,
    Name,
    Note,
    OutputModel,
    PositiveFloat,
    UtcDateTime,
)

SerialNumber = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{4,64}$")]
FirmwareVersion = Annotated[str, StringConstraints(min_length=1, max_length=32)]


class SourceCreate(InputModel):
    """Нове джерело живлення."""

    name: Name
    manufacturer: Name | None = None
    model: Name | None = None
    nominal_energy_wh: PositiveFloat
    usable_energy_wh: PositiveFloat
    output_voltage_v: PositiveFloat


class SourceUpdate(InputModel):
    """Зміни джерела живлення."""

    name: Name = None
    manufacturer: Name | None = None
    model: Name | None = None
    nominal_energy_wh: PositiveFloat = None
    usable_energy_wh: PositiveFloat = None
    output_voltage_v: PositiveFloat = None


class SourceRead(OutputModel):
    """Джерело живлення."""

    id: int
    site_id: int
    name: str
    manufacturer: str | None
    model: str | None
    nominal_energy_wh: float
    usable_energy_wh: float
    output_voltage_v: float
    created_at: datetime


class DeviceCreate(InputModel):
    """Реєстрація вимірювального пристрою."""

    serial_number: SerialNumber
    name: Name
    firmware_version: FirmwareVersion | None = None


class DeviceUpdate(InputModel):
    """Зміни пристрою."""

    name: Name = None
    firmware_version: FirmwareVersion | None = None


class DeviceRead(OutputModel):
    """Вимірювальний пристрій."""

    id: int
    source_id: int
    serial_number: str
    name: str
    firmware_version: str | None
    last_seen_at: datetime | None
    revoked_at: datetime | None
    created_at: datetime


class DeviceRegistered(DeviceRead):
    """Зареєстрований пристрій із ключем, який показується лише один раз."""

    device_key: str


class CalibrationCreate(InputModel):
    """Результат калібрування."""

    performed_at: UtcDateTime
    voltage_gain: PositiveFloat = 1.0
    voltage_offset_v: FiniteFloat = 0.0
    current_gain: PositiveFloat = 1.0
    current_offset_a: FiniteFloat = 0.0
    note: Note | None = None


class CalibrationRead(OutputModel):
    """Калібрування пристрою."""

    id: int
    device_id: int
    performed_at: datetime
    voltage_gain: float
    voltage_offset_v: float
    current_gain: float
    current_offset_a: float
    note: str | None
