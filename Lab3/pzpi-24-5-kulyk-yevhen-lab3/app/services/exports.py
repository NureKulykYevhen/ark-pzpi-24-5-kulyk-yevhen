"""Експорт вимірювань і копія персональних даних."""

import csv
import io
import json
from collections.abc import Iterator
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.models import (
    Appliance,
    Base,
    DischargeSession,
    Forecast,
    LoadProfile,
    Measurement,
    Outage,
    PowerSource,
    Site,
    SiteMember,
    User,
)
from app.schemas.account import UserRead
from app.schemas.administration import DataFormat
from app.schemas.measurement import MeasurementRead

FIELDS = tuple(MeasurementRead.model_fields)
CHUNK_SIZE = 1000


def stream_measurements(
    db: Session, statement: Select[tuple[Measurement]], data_format: DataFormat
) -> Iterator[str]:
    """Передає вимірювання частинами, щоб не тримати весь архів у пам'яті."""
    records = db.scalars(statement.execution_options(yield_per=CHUNK_SIZE))
    rows = (MeasurementRead.model_validate(item).model_dump(mode="json") for item in records)
    if data_format is DataFormat.JSON:
        return _stream_json(rows)
    return _stream_csv(rows)


def _stream_json(rows: Iterator[dict[str, Any]]) -> Iterator[str]:
    separator = "["
    for row in rows:
        yield separator + json.dumps(row)
        separator = ",\n"
    yield "[]" if separator == "[" else "]"


def _stream_csv(rows: Iterator[dict[str, Any]]) -> Iterator[str]:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, FIELDS)
    writer.writeheader()
    for row in rows:
        writer.writerow(row)
        yield buffer.getvalue()
        buffer.seek(0)
        buffer.truncate()
    yield buffer.getvalue()


def _to_dict(entity: Base) -> dict[str, Any]:
    return {column.key: getattr(entity, column.key) for column in entity.__table__.columns}


def export_personal_data(db: Session, user: User) -> dict[str, Any]:
    """Збирає профіль користувача та дані його об'єктів (GDPR)."""
    site_ids = select(SiteMember.site_id).where(SiteMember.user_id == user.id)
    source_ids = select(PowerSource.id).where(PowerSource.site_id.in_(site_ids))
    statements = {
        "sites": select(Site).where(Site.id.in_(site_ids)),
        "sources": select(PowerSource).where(PowerSource.site_id.in_(site_ids)),
        "appliances": select(Appliance).where(Appliance.site_id.in_(site_ids)),
        "load_profiles": select(LoadProfile).where(LoadProfile.site_id.in_(site_ids)),
        "outages": select(Outage).where(Outage.site_id.in_(site_ids)),
        "sessions": select(DischargeSession).where(DischargeSession.source_id.in_(source_ids)),
        "forecasts": select(Forecast).where(Forecast.source_id.in_(source_ids)),
    }
    data = {name: [_to_dict(item) for item in db.scalars(sql)] for name, sql in statements.items()}
    return jsonable_encoder({"profile": UserRead.model_validate(user), **data})
