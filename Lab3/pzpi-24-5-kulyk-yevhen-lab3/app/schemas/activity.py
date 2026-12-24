"""Схеми відключень, сеансів роботи джерел і подій."""

from datetime import datetime

from app.models import EventType, OutageOrigin, SessionKind
from app.schemas.common import InputModel, Note, OutputModel, UtcDateTime


class OutageCreate(InputModel):
    """Відключення, яке користувач вносить до журналу."""

    started_at: UtcDateTime
    ended_at: UtcDateTime | None = None
    note: Note | None = None


class OutageUpdate(InputModel):
    """Уточнення або завершення відключення."""

    started_at: UtcDateTime = None
    ended_at: UtcDateTime = None
    note: Note | None = None


class OutageRead(OutputModel):
    """Запис журналу відключень."""

    id: int
    site_id: int
    origin: OutageOrigin
    started_at: datetime
    ended_at: datetime | None
    note: str | None
    created_at: datetime


class SessionCreate(InputModel):
    """Новий сеанс роботи джерела."""

    kind: SessionKind
    started_at: UtcDateTime
    ended_at: UtcDateTime | None = None
    outage_id: int | None = None
    load_profile_id: int | None = None
    is_fully_charged: bool = False
    is_full_discharge: bool = False
    note: Note | None = None


class SessionUpdate(InputModel):
    """Зміни сеансу; тип і джерело після створення не змінюються."""

    started_at: UtcDateTime = None
    ended_at: UtcDateTime = None
    outage_id: int | None = None
    load_profile_id: int | None = None
    is_fully_charged: bool = None
    is_full_discharge: bool = None
    note: Note | None = None


class SessionRead(OutputModel):
    """Сеанс роботи джерела."""

    id: int
    source_id: int
    kind: SessionKind
    started_at: datetime
    ended_at: datetime | None
    outage_id: int | None
    load_profile_id: int | None
    is_fully_charged: bool
    is_full_discharge: bool
    note: str | None
    created_at: datetime


class EventRead(OutputModel):
    """Подія об'єкта."""

    id: int
    site_id: int
    source_id: int | None
    outage_id: int | None
    type: EventType
    occurred_at: datetime
