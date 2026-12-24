"""Приймання, узагальнення та зчитування вимірювань."""

from datetime import UTC, datetime

from sqlalchemy import Select, func, literal, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import AggregatePeriod, Device, Measurement, MeasurementAggregate
from app.schemas.measurement import BatchResult, MeasurementBatch, MeasurementWrite
from app.services import monitoring

SECONDS_PER_HOUR = 3600
# Межі вимірювання INA226 із шунтом 0,02 Ом і температурного давача DS18B20.
MAX_VOLTAGE_V = 36.0
MAX_CURRENT_A = 4.1
MIN_TEMPERATURE_C = -55.0
MAX_TEMPERATURE_C = 125.0


def is_plausible(record: MeasurementWrite) -> bool:
    """Перевіряє, чи могли давачі виміряти надіслані значення."""
    is_temperature_valid = (
        record.temperature_c is None
        or MIN_TEMPERATURE_C <= record.temperature_c <= MAX_TEMPERATURE_C
    )
    return (
        0 <= record.avg_voltage_v <= MAX_VOLTAGE_V
        and abs(record.avg_current_a) <= MAX_CURRENT_A
        and abs(record.avg_power_w) <= MAX_VOLTAGE_V * MAX_CURRENT_A
        and is_temperature_valid
    )


def save_batch(db: Session, device: Device, batch: MeasurementBatch) -> BatchResult:
    """В одній транзакції зберігає пакет, оновлює агрегати й журнал відключень.

    Повторно надіслані записи пропускає СУБД за первинним ключем. Недостовірні
    записи зберігаються з позначкою, але до агрегатів не потрапляють.
    """
    rows = [
        {
            **record.model_dump(),
            "device_id": device.id,
            "boot_id": batch.boot_id,
            "is_valid": is_plausible(record),
        }
        for record in batch.records
    ]
    last_state = monitoring.get_last_mains_state(db, device.id)
    statement = insert(Measurement).values(rows).on_conflict_do_nothing()
    inserted = db.execute(
        statement.returning(
            Measurement.measured_at, Measurement.is_mains_present, Measurement.is_time_approximate
        )
    ).all()
    inserted_times = [record.measured_at for record in inserted]
    if inserted:
        for period in AggregatePeriod:
            _refresh_aggregates(db, device.id, period, min(inserted_times), max(inserted_times))
        monitoring.track_mains(db, device, inserted, last_state)
        monitoring.check_low_runtime(db, device.source, datetime.now(UTC))
    device.last_seen_at = datetime.now(UTC)
    db.commit()
    return BatchResult(
        received=len(rows),
        inserted=len(inserted),
        duplicates=len(rows) - len(inserted),
    )


def _refresh_aggregates(
    db: Session, device_id: int, period: AggregatePeriod, first: datetime, last: datetime
) -> None:
    """Повністю переобчислює інтервали, яких торкнувся пакет."""
    bucket = func.date_trunc(literal(period.value), Measurement.measured_at, "UTC")
    start = func.date_trunc(literal(period.value), literal(first), "UTC")
    end = func.date_trunc(literal(period.value), literal(last), "UTC") + func.make_interval(
        0, 0, 0, *((1, 0) if period is AggregatePeriod.DAY else (0, 1))
    )
    covered_s = func.sum(Measurement.duration_s)
    power_seconds = func.sum(Measurement.avg_power_w * Measurement.duration_s)
    source = (
        select(
            Measurement.device_id,
            literal(period.value),
            bucket.label("bucket_start"),
            func.count(),
            covered_s,
            power_seconds / SECONDS_PER_HOUR,
            power_seconds / covered_s,
            func.min(Measurement.avg_voltage_v),
            func.max(Measurement.temperature_c),
        )
        .where(
            Measurement.device_id == device_id,
            Measurement.measured_at >= start,
            Measurement.measured_at < end,
            Measurement.is_valid,
        )
        .group_by(Measurement.device_id, "bucket_start")
    )
    columns = [column.name for column in MeasurementAggregate.__table__.columns]
    statement = insert(MeasurementAggregate).from_select(columns, source)
    keys = [column.name for column in MeasurementAggregate.__table__.primary_key]
    db.execute(
        statement.on_conflict_do_update(
            index_elements=keys,
            set_={name: statement.excluded[name] for name in columns if name not in keys},
        )
    )


def list_measurements(
    source_id: int, start: datetime | None, end: datetime | None
) -> Select[tuple[Measurement]]:
    """Формує запит на вимірювання всіх пристроїв джерела за період [start, end)."""
    statement = (
        select(Measurement)
        .join(Device, Device.id == Measurement.device_id)
        .where(Device.source_id == source_id)
        .order_by(Measurement.measured_at, Measurement.sequence_no)
    )
    if start is not None:
        statement = statement.where(Measurement.measured_at >= start)
    if end is not None:
        statement = statement.where(Measurement.measured_at < end)
    return statement


def list_aggregates(
    source_id: int, period: AggregatePeriod, start: datetime | None, end: datetime | None
) -> Select[tuple[MeasurementAggregate]]:
    """Формує запит на агрегати джерела за період [start, end)."""
    statement = (
        select(MeasurementAggregate)
        .join(Device, Device.id == MeasurementAggregate.device_id)
        .where(Device.source_id == source_id, MeasurementAggregate.period == period)
        .order_by(MeasurementAggregate.bucket_start, MeasurementAggregate.device_id)
    )
    if start is not None:
        statement = statement.where(MeasurementAggregate.bucket_start >= start)
    if end is not None:
        statement = statement.where(MeasurementAggregate.bucket_start < end)
    return statement
