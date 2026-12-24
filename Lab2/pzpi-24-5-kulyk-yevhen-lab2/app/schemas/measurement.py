"""Схеми вимірювань."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, Field

from app.models import AggregatePeriod
from app.schemas.common import FiniteFloat, InputModel, OutputModel, UtcDateTime

MAX_BATCH_SIZE = 500
MAX_INTEGER = 2**31 - 1


class MeasurementWrite(InputModel):
    """Запис пристрою; measured_at указує на початок інтервалу."""

    sequence_no: Annotated[int, Field(ge=0, le=MAX_INTEGER)]
    measured_at: UtcDateTime
    duration_s: Annotated[float, Field(gt=0, le=3600)]
    avg_voltage_v: FiniteFloat
    avg_current_a: FiniteFloat
    avg_power_w: FiniteFloat
    temperature_c: FiniteFloat | None = None
    is_mains_present: bool | None = None
    is_time_approximate: bool = False


class MeasurementBatch(InputModel):
    """Пакет записів одного запуску пристрою."""

    boot_id: UUID
    records: Annotated[list[MeasurementWrite], Field(min_length=1, max_length=MAX_BATCH_SIZE)]


class BatchResult(BaseModel):
    """Підтвердження: після нього пристрій вилучає записи зі своєї черги."""

    received: int
    inserted: int
    duplicates: int


class MeasurementRead(OutputModel):
    """Збережене вимірювання."""

    device_id: int
    boot_id: UUID
    sequence_no: int
    measured_at: datetime
    duration_s: float
    avg_voltage_v: float
    avg_current_a: float
    avg_power_w: float
    temperature_c: float | None
    is_mains_present: bool | None
    is_time_approximate: bool
    is_valid: bool


class AggregateRead(OutputModel):
    """Погодинний або добовий агрегат; межі інтервалів визначено за UTC."""

    device_id: int
    period: AggregatePeriod
    bucket_start: datetime
    record_count: int
    covered_s: float
    energy_wh: float
    avg_power_w: float
    min_voltage_v: float
    max_temperature_c: float | None
