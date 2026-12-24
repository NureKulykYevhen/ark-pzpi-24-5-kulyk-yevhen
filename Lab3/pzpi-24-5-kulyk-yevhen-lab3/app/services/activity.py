"""Журнал відключень і сеанси роботи джерел."""

from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app.errors import UnprocessableError
from app.models import (
    DischargeSession,
    Event,
    EventType,
    LoadProfile,
    Outage,
    OutageOrigin,
    PowerSource,
)
from app.schemas.activity import OutageCreate, OutageUpdate, SessionCreate, SessionUpdate
from app.services import calculation_settings, discharge, forecasts
from app.services.common import assign, save, update


def add_outage_event(
    db: Session, outage: Outage, event_type: EventType, occurred_at: datetime
) -> None:
    """Додає подію про початок або завершення відключення."""
    db.add(
        Event(
            site_id=outage.site_id,
            outage_id=outage.id,
            type=event_type,
            occurred_at=occurred_at,
        )
    )


def create_outage(db: Session, site_id: int, data: OutageCreate) -> Outage:
    """Вносить відключення вручну; про поточне відключення створює подію."""
    outage = Outage(site_id=site_id, origin=OutageOrigin.MANUAL, **data.model_dump())
    db.add(outage)
    db.flush()
    if outage.ended_at is None:
        add_outage_event(db, outage, EventType.OUTAGE_STARTED, outage.started_at)
    return save(db, outage)


def update_outage(db: Session, outage: Outage, data: OutageUpdate) -> Outage:
    """Уточнює відключення; перше зазначення часу завершення створює подію."""
    if outage.ended_at is None and data.ended_at is not None:
        add_outage_event(db, outage, EventType.OUTAGE_ENDED, data.ended_at)
    return update(db, outage, data)


def _check_references(db: Session, site_id: int, data: SessionCreate | SessionUpdate) -> None:
    """Перевіряє, що пов'язані записи належать тому самому об'єкту."""
    references = ((Outage, data.outage_id), (LoadProfile, data.load_profile_id))
    for model, entity_id in references:
        if entity_id is None:
            continue
        entity = db.get(model, entity_id)
        if entity is None or entity.site_id != site_id:
            raise UnprocessableError("invalid_reference")


def create_session(db: Session, source: PowerSource, data: SessionCreate) -> DischargeSession:
    """Починає сеанс або вносить уже завершений."""
    _check_references(db, source.site_id, data)
    session = DischargeSession(source_id=source.id, **data.model_dump())
    db.add(session)
    db.flush()
    _process_completion(db, session, was_full_test=False)
    return save(db, session)


def update_session(db: Session, session: DischargeSession, data: SessionUpdate) -> DischargeSession:
    """Змінює або завершує сеанс і оновлює залежні від нього результати."""
    _check_references(db, session.site_id, data)
    was_full_test = discharge.is_full_test(session)
    assign(session, data)
    db.flush()
    _process_completion(db, session, was_full_test=was_full_test)
    return save(db, session)


def _process_completion(db: Session, session: DischargeSession, *, was_full_test: bool) -> None:
    """Порівнює прогнози з фактом і перевіряє результат нового повного тесту."""
    forecasts.compare_with_actual(db, session)
    if was_full_test or not discharge.is_full_test(session):
        return
    settings = calculation_settings.load(db)
    if discharge.is_test_degraded(db, session, settings, datetime.now(UTC)):
        db.add(
            Event(
                site_id=session.site_id,
                source_id=session.source_id,
                type=EventType.TEST_DEGRADATION,
                occurred_at=session.ended_at,
            )
        )
