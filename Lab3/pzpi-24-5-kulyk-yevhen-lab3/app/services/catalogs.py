"""Довідник типових приладів: зміна, експорт та імпорт."""

import csv
import io
import json

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import NotFoundError, UnprocessableError
from app.models import ApplianceType, AuditAction, Tariff, User
from app.schemas.administration import ApplianceTypeWrite, DataFormat, ImportResult
from app.services import audit
from app.services.common import delete

FIELDS = tuple(ApplianceTypeWrite.model_fields)
_ITEMS = TypeAdapter(list[ApplianceTypeWrite])


def list_appliance_types(db: Session) -> list[ApplianceType]:
    """Повертає довідник, упорядкований за кодом."""
    return list(db.scalars(select(ApplianceType).order_by(ApplianceType.code)))


def list_tariffs(db: Session) -> list[Tariff]:
    """Повертає тарифи від дешевших до дорожчих."""
    return list(db.scalars(select(Tariff).order_by(Tariff.monthly_price_uah, Tariff.code)))


def export_appliance_types(db: Session, data_format: DataFormat) -> str:
    """Подає довідник у форматі, який приймає імпорт."""
    rows = [{field: getattr(item, field) for field in FIELDS} for item in list_appliance_types(db)]
    if data_format is DataFormat.JSON:
        return json.dumps(rows, ensure_ascii=False, indent=2)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, FIELDS)
    writer.writeheader()
    writer.writerows(rows)
    return buffer.getvalue()


def _parse(content: str, data_format: DataFormat) -> list[ApplianceTypeWrite]:
    try:
        if data_format is DataFormat.JSON:
            return _ITEMS.validate_json(content)
        return _ITEMS.validate_python(list(csv.DictReader(io.StringIO(content))))
    except (ValidationError, csv.Error) as error:
        raise UnprocessableError("invalid_import") from error


def import_appliance_types(
    db: Session, admin: User, content: str, data_format: DataFormat
) -> ImportResult:
    """Додає нові й оновлює наявні записи; помилка в одному скасовує все."""
    items = {item.code: item for item in _parse(content, data_format)}
    created = 0
    for item in items.values():
        entity = db.get(ApplianceType, item.code)
        if entity is None:
            entity = ApplianceType(code=item.code)
            db.add(entity)
            created += 1
        for field, value in item:
            setattr(entity, field, value)
    result = ImportResult(created=created, updated=len(items) - created)
    audit.record(
        db,
        AuditAction.CATALOG_CHANGED,
        actor_id=admin.id,
        target="appliance_types",
        **result.model_dump(),
    )
    db.commit()
    return result


def delete_appliance_type(db: Session, admin: User, code: str) -> None:
    """Вилучає типовий прилад; прилади користувачів не змінюються."""
    entity = db.get(ApplianceType, code)
    if entity is None:
        raise NotFoundError
    audit.record(db, AuditAction.CATALOG_CHANGED, actor_id=admin.id, target=code, deleted=True)
    delete(db, entity)
