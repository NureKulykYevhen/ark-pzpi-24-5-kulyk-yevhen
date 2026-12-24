"""Маршрути прогнозів, підсумків сеансів і стану джерел."""

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, status
from sqlalchemy import select

from app.dependencies import CurrentUser, Database, PageParams
from app.models import DischargeSession, Forecast, PowerSource
from app.schemas.common import Page
from app.schemas.forecast import (
    ForecastCreate,
    ForecastRead,
    SessionSummaryRead,
    SourceConditionRead,
)
from app.services import calculation_settings, discharge, explanations, forecasts
from app.services.common import get_accessible, paginate

router = APIRouter(tags=["Прогноз автономії"])


def _to_summary(summary: discharge.DischargeSummary) -> SessionSummaryRead:
    session = summary.session
    return SessionSummaryRead(
        session_id=session.id,
        started_at=session.started_at,
        ended_at=session.ended_at,
        duration_s=summary.duration_s,
        covered_s=summary.covered_s,
        completeness=summary.completeness,
        energy_wh=summary.energy_wh,
        average_power_w=summary.average_power_w,
        average_temperature_c=summary.average_temperature_c,
        invalid_records=summary.invalid_records,
    )


@router.get("/sessions/{session_id}/summary", summary="Обчислити енергію та повноту сеансу")
def read_session_summary(session_id: int, user: CurrentUser, db: Database) -> SessionSummaryRead:
    session = get_accessible(db, user, DischargeSession, session_id)
    return _to_summary(discharge.summarize(db, session, datetime.now(UTC)))


@router.get("/sources/{source_id}/condition", summary="Оцінити стан джерела за тестами")
def read_condition(source_id: int, user: CurrentUser, db: Database) -> SourceConditionRead:
    source = get_accessible(db, user, PowerSource, source_id)
    settings = calculation_settings.load(db)
    condition = discharge.assess_condition(db, source, settings, datetime.now(UTC))
    reference = condition.reference
    return SourceConditionRead(
        reference_energy_wh=reference.energy_wh,
        reference_uncertainty=reference.uncertainty,
        is_preliminary=reference.is_preliminary,
        change=condition.change,
        lower_change=condition.lower_change,
        upper_change=condition.upper_change,
        tests=[_to_summary(test) for test in reference.tests],
    )


@router.post(
    "/sources/{source_id}/forecasts",
    response_model=ForecastRead,
    status_code=status.HTTP_201_CREATED,
    summary="Обчислити прогноз автономії",
)
def create_forecast(
    source_id: int, data: ForecastCreate, user: CurrentUser, db: Database
) -> Forecast:
    source = get_accessible(db, user, PowerSource, source_id)
    return forecasts.create_forecast(db, source, data, datetime.now(UTC))


@router.get(
    "/sources/{source_id}/forecasts",
    response_model=Page[ForecastRead],
    summary="Переглянути історію прогнозів",
)
def list_forecasts(
    source_id: int, user: CurrentUser, db: Database, page: PageParams
) -> dict[str, Any]:
    get_accessible(db, user, PowerSource, source_id)
    statement = select(Forecast).where(Forecast.source_id == source_id).order_by(Forecast.id.desc())
    return paginate(db, statement, page.limit, page.offset)


@router.get("/forecasts/{forecast_id}", response_model=ForecastRead, summary="Отримати прогноз")
def read_forecast(forecast_id: int, user: CurrentUser, db: Database) -> Forecast:
    return get_accessible(db, user, Forecast, forecast_id)


@router.post(
    "/forecasts/{forecast_id}/explanation",
    response_model=ForecastRead,
    summary="Пояснити прогноз мовою користувача",
)
def explain_forecast(forecast_id: int, user: CurrentUser, db: Database) -> Forecast:
    forecast = get_accessible(db, user, Forecast, forecast_id)
    return explanations.explain(db, forecast, user.locale)
