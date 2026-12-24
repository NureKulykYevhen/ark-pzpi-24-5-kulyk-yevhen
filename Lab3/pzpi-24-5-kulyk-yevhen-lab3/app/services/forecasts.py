"""Прогноз автономії та його порівняння з фактичним часом роботи."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import UnprocessableError
from app.models import Appliance, DischargeSession, Forecast, LoadProfile, PowerSource
from app.schemas.forecast import ForecastCreate
from app.services import calculation_settings, discharge
from app.services.calculations import (
    SECONDS_PER_MINUTE,
    ApplianceUse,
    Load,
    Runtime,
    constant_load,
    predict_runtime,
    profile_load,
)
from app.services.common import save

RECENT_POWER_WINDOW = timedelta(minutes=15)


@dataclass(frozen=True)
class Estimate:
    """Прогноз разом із даними, на яких він ґрунтується."""

    runtime: Runtime
    load: Load
    reference: discharge.ReferenceEnergy
    session: discharge.DischargeSummary | None
    warnings: list[str]


def build_profile_load(db: Session, profile: LoadProfile) -> Load:
    """Поєднує елементи профілю з параметрами приладів."""
    appliance_ids = {item.appliance_id for item in profile.items}
    statement = select(Appliance).where(Appliance.id.in_(appliance_ids))
    appliances = {appliance.id: appliance for appliance in db.scalars(statement)}
    return profile_load(
        [
            ApplianceUse(
                appliance_id=item.appliance_id,
                power_w=appliances[item.appliance_id].power_w * item.quantity,
                uncertainty=appliances[item.appliance_id].power_uncertainty,
                start_minute=item.start_minute,
                duration_minutes=item.duration_minutes,
            )
            for item in profile.items
        ]
    )


def measured_load(
    db: Session, session: DischargeSession, metering_uncertainty: float, now: datetime
) -> Load | None:
    """Описує поточне навантаження за останніми вимірюваннями сеансу."""
    recent = discharge.measure_recent_power(db, session, now, RECENT_POWER_WINDOW)
    if recent is None:
        return None
    power_w, deviation = recent
    return constant_load(power_w, max(deviation, metering_uncertainty))


def estimate(
    db: Session,
    source: PowerSource,
    session: DischargeSession | None,
    load: Load,
    now: datetime,
    *,
    is_fully_charged: bool,
) -> Estimate:
    """Обчислює прогноз часу роботи, що лишився від now."""
    settings = calculation_settings.load(db)
    reference = discharge.get_reference_energy(db, source, settings, now)
    summary = discharge.summarize(db, session, now) if session else None
    runtime = predict_runtime(
        load,
        reference_wh=reference.energy_wh,
        reference_uncertainty=reference.uncertainty,
        delivered_wh=summary.energy_wh if summary else 0.0,
        metering_uncertainty=settings.metering_uncertainty,
        offset_minutes=summary.duration_s / SECONDS_PER_MINUTE if summary else 0.0,
    )
    checks = {
        "charge_not_confirmed": not is_fully_charged,
        "data_gaps": summary is not None
        and summary.completeness < settings.min_session_completeness,
        "reference_exceeded": runtime.minutes == 0,
        "too_few_tests": reference.is_preliminary,
    }
    warnings = [code for code, is_raised in checks.items() if is_raised]
    return Estimate(runtime, load, reference, summary, warnings)


def _select_load(
    db: Session,
    source: PowerSource,
    session: DischargeSession | None,
    data: ForecastCreate,
    now: datetime,
) -> tuple[Load, int | None]:
    """Вибирає навантаження: із запиту, профілю сеансу або вимірювань."""
    if data.power_w is not None:
        return constant_load(data.power_w, data.power_uncertainty), None
    profile_id = data.load_profile_id or (session.load_profile_id if session else None)
    if profile_id is not None:
        profile = db.get(LoadProfile, profile_id)
        if profile is None or profile.site_id != source.site_id:
            raise UnprocessableError("invalid_reference")
        return build_profile_load(db, profile), profile.id
    if session is not None:
        settings = calculation_settings.load(db)
        load = measured_load(db, session, settings.metering_uncertainty, now)
        if load is not None:
            return load, None
    raise UnprocessableError("load_required")


def create_forecast(
    db: Session, source: PowerSource, data: ForecastCreate, now: datetime
) -> Forecast:
    """Обчислює і зберігає прогноз для поточного сеансу або майбутнього розряду."""
    session = discharge.get_active_session(db, source.id)
    load, profile_id = _select_load(db, source, session, data, now)
    is_fully_charged = session.is_fully_charged if session else data.is_fully_charged
    result = estimate(db, source, session, load, now, is_fully_charged=is_fully_charged)
    unreliable = set(result.warnings) - {"too_few_tests"}
    forecast = Forecast(
        source_id=source.id,
        session_id=session.id if session else None,
        load_profile_id=profile_id,
        reference_energy_wh=result.reference.energy_wh,
        reference_test_count=len(result.reference.tests),
        delivered_energy_wh=result.session.energy_wh if result.session else 0.0,
        completeness=result.session.completeness if result.session else None,
        average_power_w=load.average_power_w,
        predicted_minutes=result.runtime.minutes,
        lower_minutes=result.runtime.lower_minutes,
        upper_minutes=result.runtime.upper_minutes,
        relative_uncertainty=result.runtime.uncertainty,
        is_preliminary=result.reference.is_preliminary,
        is_reliable=not unreliable,
        warnings=result.warnings,
        created_at=now,
    )
    return save(db, forecast)


def estimate_active_runtime(
    db: Session, source: PowerSource, session: DischargeSession, now: datetime
) -> Runtime | None:
    """Оцінює залишок часу поточного сеансу для сповіщення."""
    if session.load_profile_id is not None:
        load = build_profile_load(db, db.get(LoadProfile, session.load_profile_id))
    else:
        settings = calculation_settings.load(db)
        load = measured_load(db, session, settings.metering_uncertainty, now)
    if load is None:
        return None
    is_charged = session.is_fully_charged
    return estimate(db, source, session, load, now, is_fully_charged=is_charged).runtime


def compare_with_actual(db: Session, session: DischargeSession) -> None:
    """Записує похибку прогнозів сеансу.

    Якщо джерело не розрядилося до кінця, фактична автономія невідома, тому
    похибка не визначається.
    """
    for forecast in db.scalars(select(Forecast).where(Forecast.session_id == session.id)):
        forecast.actual_minutes = forecast.relative_error = None
        if session.ended_at is None or not session.is_full_discharge:
            continue
        actual = (session.ended_at - forecast.created_at).total_seconds() / SECONDS_PER_MINUTE
        if actual > 0:
            forecast.actual_minutes = actual
            forecast.relative_error = (forecast.predicted_minutes - actual) / actual
