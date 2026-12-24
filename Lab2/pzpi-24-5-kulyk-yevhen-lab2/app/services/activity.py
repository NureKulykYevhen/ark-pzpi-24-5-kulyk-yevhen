"""Журнал відключень і сеанси роботи джерел."""

from datetime import datetime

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
from app.services.common import save, update


def _add_outage_event(
    db: Session, outage: Outage, event_type: EventType, occurred_at: datetime
) -> None:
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
        _add_outage_event(db, outage, EventType.OUTAGE_STARTED, outage.started_at)
    return save(db, outage)


def update_outage(db: Session, outage: Outage, data: OutageUpdate) -> Outage:
    """Уточнює відключення; перше зазначення часу завершення створює подію."""
    if outage.ended_at is None and data.ended_at is not None:
        _add_outage_event(db, outage, EventType.OUTAGE_ENDED, data.ended_at)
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
    return save(db, DischargeSession(source_id=source.id, **data.model_dump()))


def update_session(db: Session, session: DischargeSession, data: SessionUpdate) -> DischargeSession:
    """Змінює або завершує сеанс."""
    _check_references(db, session.site_id, data)
    return update(db, session, data)
