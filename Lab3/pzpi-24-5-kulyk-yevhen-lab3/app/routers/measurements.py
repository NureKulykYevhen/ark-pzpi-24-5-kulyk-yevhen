"""Маршрути приймання та перегляду вимірювань."""

from typing import Annotated, Any

from fastapi import APIRouter, Query
from fastapi.responses import StreamingResponse

from app.dependencies import CurrentDevice, CurrentUser, Database, FormatParam, PageParams
from app.models import AggregatePeriod, PowerSource
from app.schemas.administration import MEDIA_TYPES
from app.schemas.common import Page, UtcDateTime
from app.schemas.measurement import (
    AggregateRead,
    BatchResult,
    MeasurementBatch,
    MeasurementRead,
)
from app.services import exports, measurements
from app.services.common import get_accessible, paginate

router = APIRouter(tags=["Вимірювання"])

PeriodStart = Annotated[UtcDateTime | None, Query(alias="from", description="Початок періоду")]
PeriodEnd = Annotated[UtcDateTime | None, Query(alias="to", description="Кінець періоду")]


@router.post("/measurements/batch", summary="Передати пакет вимірювань пристрою")
def ingest_batch(data: MeasurementBatch, device: CurrentDevice, db: Database) -> BatchResult:
    return measurements.save_batch(db, device, data)


@router.get(
    "/sources/{source_id}/measurements",
    response_model=Page[MeasurementRead],
    summary="Переглянути сирі вимірювання",
)
def list_measurements(
    source_id: int,
    user: CurrentUser,
    db: Database,
    page: PageParams,
    start: PeriodStart = None,
    end: PeriodEnd = None,
) -> dict[str, Any]:
    get_accessible(db, user, PowerSource, source_id)
    statement = measurements.list_measurements(source_id, start, end)
    return paginate(db, statement, page.limit, page.offset)


@router.get(
    "/sources/{source_id}/aggregates",
    response_model=Page[AggregateRead],
    summary="Переглянути погодинні або добові агрегати",
)
def list_aggregates(
    source_id: int,
    period: AggregatePeriod,
    user: CurrentUser,
    db: Database,
    page: PageParams,
    start: PeriodStart = None,
    end: PeriodEnd = None,
) -> dict[str, Any]:
    get_accessible(db, user, PowerSource, source_id)
    statement = measurements.list_aggregates(source_id, period, start, end)
    return paginate(db, statement, page.limit, page.offset)


@router.get("/sources/{source_id}/measurements/export", summary="Експортувати вимірювання")
def export_measurements(
    source_id: int,
    user: CurrentUser,
    db: Database,
    data_format: FormatParam,
    start: PeriodStart = None,
    end: PeriodEnd = None,
) -> StreamingResponse:
    get_accessible(db, user, PowerSource, source_id)
    statement = measurements.list_measurements(source_id, start, end)
    rows = exports.stream_measurements(db, statement, data_format)
    return StreamingResponse(rows, media_type=MEDIA_TYPES[data_format])
