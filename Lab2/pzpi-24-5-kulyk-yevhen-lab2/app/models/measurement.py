"""Сирі вимірювання та їхні агрегати."""

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, enum_type


class AggregatePeriod(StrEnum):
    """Тривалість інтервалу агрегування; значення збігаються з date_trunc."""

    HOUR = "hour"
    DAY = "day"


class Measurement(Base):
    """Запис пристрою із середніми значеннями за короткий інтервал.

    Таблицю секціоновано за часом, тому measured_at входить до первинного
    ключа. Ключ також не дає записати той самий інтервал двічі.
    """

    __tablename__ = "measurements"
    __table_args__ = (
        CheckConstraint("duration_s > 0", name="duration_positive"),
        {"postgresql_partition_by": "RANGE (measured_at)"},
    )

    device_id: Mapped[int] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True
    )
    measured_at: Mapped[datetime] = mapped_column(primary_key=True)
    boot_id: Mapped[UUID] = mapped_column(primary_key=True)
    sequence_no: Mapped[int] = mapped_column(primary_key=True, autoincrement=False)
    duration_s: Mapped[float]
    avg_voltage_v: Mapped[float]
    avg_current_a: Mapped[float]
    avg_power_w: Mapped[float]
    temperature_c: Mapped[float | None]
    is_mains_present: Mapped[bool | None]
    is_time_approximate: Mapped[bool]
    is_valid: Mapped[bool]


class MeasurementAggregate(Base):
    """Погодинне або добове узагальнення достовірних вимірювань."""

    __tablename__ = "measurement_aggregates"

    device_id: Mapped[int] = mapped_column(
        ForeignKey("devices.id", ondelete="CASCADE"), primary_key=True
    )
    period: Mapped[AggregatePeriod] = mapped_column(
        enum_type(AggregatePeriod, "period"), primary_key=True
    )
    bucket_start: Mapped[datetime] = mapped_column(primary_key=True)
    record_count: Mapped[int]
    covered_s: Mapped[float]
    energy_wh: Mapped[float]
    avg_power_w: Mapped[float]
    min_voltage_v: Mapped[float]
    max_temperature_c: Mapped[float | None]
