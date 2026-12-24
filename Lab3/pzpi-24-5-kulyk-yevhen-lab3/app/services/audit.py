"""Журнал дій адміністраторів і подій безпеки."""

from datetime import datetime
from typing import Any

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.models import AuditAction, AuditRecord


def record(
    db: Session,
    action: AuditAction,
    *,
    actor_id: int | None,
    target: str | None = None,
    **details: Any,
) -> None:
    """Додає запис до поточної транзакції: дія та її слід зберігаються разом."""
    db.add(AuditRecord(action=action, actor_id=actor_id, target=target, details=details))


def list_statement(
    action: AuditAction | None,
    actor_id: int | None,
    start: datetime | None,
    end: datetime | None,
) -> Select[tuple[AuditRecord]]:
    """Формує запит на записи журналу за період [start, end)."""
    statement = select(AuditRecord).order_by(AuditRecord.id.desc())
    if action is not None:
        statement = statement.where(AuditRecord.action == action)
    if actor_id is not None:
        statement = statement.where(AuditRecord.actor_id == actor_id)
    if start is not None:
        statement = statement.where(AuditRecord.occurred_at >= start)
    if end is not None:
        statement = statement.where(AuditRecord.occurred_at < end)
    return statement
