"""Виявлення відключень, малого залишку часу та втрати зв'язку."""

from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import NamedTuple, Protocol

from sqlalchemy import exists, select
from sqlalchemy.orm import Session

from app.models import (
    Device,
    DischargeSession,
    Event,
    EventType,
    Measurement,
    Outage,
    OutageOrigin,
    PowerSource,
    SessionKind,
    Site,
)
from app.services import calculation_settings, discharge, forecasts
from app.services.activity import add_outage_event


class MainsRecord(Protocol):
    """Частина вимірювання, потрібна для визначення стану електромережі."""

    measured_at: datetime
    is_mains_present: bool | None
    is_time_approximate: bool


class MainsState(NamedTuple):
    """Останній відомий стан електромережі за даними пристрою."""

    measured_at: datetime
    is_present: bool


def get_last_mains_state(db: Session, device_id: int) -> MainsState | None:
    """Повертає стан мережі з найновішого запису пристрою."""
    statement = (
        select(Measurement.measured_at, Measurement.is_mains_present)
        .where(
            Measurement.device_id == device_id,
            Measurement.is_mains_present.is_not(None),
            Measurement.is_time_approximate.is_(False),
        )
        .order_by(Measurement.measured_at.desc())
        .limit(1)
    )
    row = db.execute(statement).one_or_none()
    return MainsState(*row) if row else None


def track_mains(
    db: Session, device: Device, records: Sequence[MainsRecord], last_state: MainsState | None
) -> None:
    """Веде журнал відключень за змінами стану мережі.

    Пакет із буфера може містити ціле відключення, тому записи розглядаються
    послідовно. Запізнілі записи й записи з наближеним часом не враховуються.
    """
    usable = [
        record
        for record in records
        if record.is_mains_present is not None
        and not record.is_time_approximate
        and (last_state is None or record.measured_at > last_state.measured_at)
    ]
    is_present = last_state.is_present if last_state else True
    for record in sorted(usable, key=lambda item: item.measured_at):
        if record.is_mains_present == is_present:
            continue
        is_present = record.is_mains_present
        if is_present:
            _finish_outage(db, device.source, record.measured_at)
        else:
            _start_outage(db, device.source, record.measured_at)


def _get_active_outage(db: Session, site_id: int) -> Outage | None:
    """Блокує об'єкт, щоб кілька пристроїв не створили різних відключень."""
    db.execute(select(Site.id).where(Site.id == site_id).with_for_update())
    return db.scalar(select(Outage).where(Outage.site_id == site_id, Outage.ended_at.is_(None)))


def _start_outage(db: Session, source: PowerSource, started_at: datetime) -> None:
    """Починає сеанс джерела в межах наявного або нового відключення."""
    outage = _get_active_outage(db, source.site_id)
    if outage is None:
        outage = Outage(site_id=source.site_id, origin=OutageOrigin.DEVICE, started_at=started_at)
        db.add(outage)
        db.flush()
        add_outage_event(db, outage, EventType.OUTAGE_STARTED, started_at)
    if discharge.get_active_session(db, source.id) is None:
        session = DischargeSession(
            source_id=source.id,
            outage_id=outage.id,
            kind=SessionKind.OUTAGE,
            started_at=started_at,
        )
        db.add(session)
        db.flush()


def _finish_outage(db: Session, source: PowerSource, ended_at: datetime) -> None:
    """Завершує сеанс джерела та відключення, яке виявив пристрій."""
    outage = _get_active_outage(db, source.site_id)
    session = discharge.get_active_session(db, source.id)
    if session and session.kind is SessionKind.OUTAGE and session.started_at < ended_at:
        session.ended_at = ended_at
    if outage and outage.origin is OutageOrigin.DEVICE and outage.started_at < ended_at:
        outage.ended_at = ended_at
        add_outage_event(db, outage, EventType.OUTAGE_ENDED, ended_at)
    db.flush()


def check_low_runtime(db: Session, source: PowerSource, now: datetime) -> None:
    """Один раз за сеанс створює подію про малий залишок часу."""
    session = discharge.get_active_session(db, source.id)
    if session is None or _has_event(
        db, source.id, EventType.LOW_RUNTIME, since=session.started_at
    ):
        return
    runtime = forecasts.estimate_active_runtime(db, source, session, now)
    limit = calculation_settings.load(db).low_runtime_minutes
    if runtime is not None and runtime.minutes < limit:
        db.add(
            Event(
                site_id=source.site_id,
                source_id=source.id,
                outage_id=session.outage_id,
                type=EventType.LOW_RUNTIME,
                occurred_at=now,
            )
        )


def _has_event(db: Session, source_id: int, event_type: EventType, since: datetime) -> bool:
    condition = exists().where(
        Event.source_id == source_id, Event.type == event_type, Event.occurred_at >= since
    )
    return db.scalar(select(condition))


def find_offline_devices(db: Session, now: datetime) -> int:
    """Створює події про пристрої, які перестали надсилати дані."""
    limit = timedelta(minutes=calculation_settings.load(db).device_offline_minutes)
    statement = select(Device).where(Device.revoked_at.is_(None), Device.last_seen_at < now - limit)
    created = 0
    for device in db.scalars(statement):
        if _has_event(db, device.source_id, EventType.DEVICE_OFFLINE, since=device.last_seen_at):
            continue
        db.add(
            Event(
                site_id=device.site_id,
                source_id=device.source_id,
                type=EventType.DEVICE_OFFLINE,
                occurred_at=now,
            )
        )
        created += 1
    db.commit()
    return created
