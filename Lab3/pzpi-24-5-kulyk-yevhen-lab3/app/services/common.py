"""Спільні операції: перевірка доступу, сторінки списків, зміна записів."""

from typing import Any

from pydantic import BaseModel
from sqlalchemy import ColumnElement, Select, collate, func, select
from sqlalchemy.orm import InstrumentedAttribute, Session

from app.errors import ForbiddenError, NotFoundError
from app.models import Base, Locale, SiteMember, SiteRole, User

# Правила сортування ICU, які входять до складу PostgreSQL.
COLLATIONS = {Locale.UK: "uk-x-icu", Locale.EN: "en-x-icu"}


def check_site_access(db: Session, user: User, site_id: int, *, write: bool = False) -> None:
    """Перевіряє роль користувача на об'єкті.

    Сторонній користувач отримує «не знайдено», щоб відповідь не розкривала
    існування чужого об'єкта. Змінювати дані може лише власник.
    """
    membership = db.get(SiteMember, (site_id, user.id))
    if membership is None:
        raise NotFoundError
    if write and membership.role is not SiteRole.OWNER:
        raise ForbiddenError


def get_accessible[ModelT: Base](
    db: Session, user: User, model: type[ModelT], entity_id: int, *, write: bool = False
) -> ModelT:
    """Повертає запис, що належить доступному користувачеві об'єкту."""
    entity = db.get(model, entity_id)
    if entity is None:
        raise NotFoundError
    check_site_access(db, user, entity.site_id, write=write)
    return entity


def order_by_name(column: InstrumentedAttribute[str], user: User) -> ColumnElement[str]:
    """Сортує текст за правилами мови користувача."""
    return collate(column, COLLATIONS[user.locale])


def paginate(db: Session, statement: Select[Any], limit: int, offset: int) -> dict[str, Any]:
    """Повертає сторінку записів і їх загальну кількість."""
    count_statement = select(func.count()).select_from(statement.order_by(None).subquery())
    total = db.scalar(count_statement)
    items = db.scalars(statement.limit(limit).offset(offset)).all()
    return {"items": items, "total": total, "limit": limit, "offset": offset}


def save[ModelT: Base](db: Session, entity: ModelT) -> ModelT:
    """Зберігає новий або змінений запис і зчитує значення, установлені СУБД."""
    db.add(entity)
    db.commit()
    db.refresh(entity)
    return entity


def assign(entity: Base, changes: BaseModel) -> None:
    """Змінює лише ті поля, які надіслав клієнт, але не зберігає запису."""
    for field, value in changes.model_dump(exclude_unset=True).items():
        setattr(entity, field, value)


def update[ModelT: Base](db: Session, entity: ModelT, changes: BaseModel) -> ModelT:
    """Змінює і зберігає запис."""
    assign(entity, changes)
    return save(db, entity)


def delete(db: Session, entity: Base) -> None:
    """Вилучає запис; залежні дані вилучає СУБД за правилами каскаду."""
    db.delete(entity)
    db.commit()
