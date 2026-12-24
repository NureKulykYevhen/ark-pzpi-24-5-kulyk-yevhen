"""Енергія сеансів, сумірні контрольні тести та опорна енергія джерела."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, and_, func, literal, select
from sqlalchemy.orm import Session

from app.models import Device, DischargeSession, Measurement, PowerSource, SessionKind
from app.services.calculation_settings import CalculationSettings
from app.services.calculations import (
    completeness,
    delivered_energy_wh,
    reference_energy,
    relative_change,
)

# Старіші тести не описують поточного стану джерела.
MAX_ANALYZED_TESTS = 20


@dataclass(frozen=True)
class DischargeSummary:
    """Підсумок сеансу, обчислений за достовірними вимірюваннями."""

    session: DischargeSession
    duration_s: float
    covered_s: float
    completeness: float
    energy_wh: float
    average_power_w: float | None
    average_temperature_c: float | None
    invalid_records: int


@dataclass(frozen=True)
class ReferenceEnergy:
    """Опорна енергія та тести, за якими її визначено."""

    energy_wh: float
    uncertainty: float
    is_preliminary: bool
    tests: list[DischargeSummary]


@dataclass(frozen=True)
class SourceCondition:
    """Зміна відданої енергії від першого до останнього сумірного тесту."""

    reference: ReferenceEnergy
    change: float | None
    lower_change: float | None
    upper_change: float | None


def get_active_session(db: Session, source_id: int) -> DischargeSession | None:
    """Повертає незавершений сеанс джерела."""
    return db.scalar(
        select(DischargeSession).where(
            DischargeSession.source_id == source_id, DischargeSession.ended_at.is_(None)
        )
    )


def summarize(db: Session, session: DischargeSession, now: datetime) -> DischargeSummary:
    """Обчислює підсумок одного сеансу; незавершений триває до now."""
    return _summarize(db, DischargeSession.id == session.id, now)[0]


def _summarize(
    db: Session, condition: ColumnElement[bool], now: datetime
) -> list[DischargeSummary]:
    """Одним запитом підсумовує вимірювання вибраних сеансів, від новіших до давніших."""
    end = func.coalesce(DischargeSession.ended_at, literal(now))
    valid = Measurement.is_valid
    power_seconds = Measurement.avg_power_w * Measurement.duration_s
    degree_seconds = Measurement.temperature_c * Measurement.duration_s
    has_temperature = and_(valid, Measurement.temperature_c.is_not(None))
    statement = (
        select(
            DischargeSession,
            func.coalesce(func.sum(Measurement.duration_s).filter(valid), 0.0),
            func.coalesce(func.sum(power_seconds).filter(valid), 0.0),
            func.sum(degree_seconds).filter(has_temperature)
            / func.sum(Measurement.duration_s).filter(has_temperature),
            func.count().filter(valid.is_(False)),
        )
        .outerjoin(Device, Device.source_id == DischargeSession.source_id)
        .outerjoin(
            Measurement,
            and_(
                Measurement.device_id == Device.id,
                Measurement.measured_at >= DischargeSession.started_at,
                Measurement.measured_at < end,
            ),
        )
        .where(condition)
        .group_by(DischargeSession.id)
        .order_by(DischargeSession.started_at.desc())
        .limit(MAX_ANALYZED_TESTS)
    )
    return [
        _build_summary(session, now, covered_s, energy_ws, temperature_c, invalid_records)
        for session, covered_s, energy_ws, temperature_c, invalid_records in db.execute(statement)
    ]


def _build_summary(
    session: DischargeSession,
    now: datetime,
    covered_s: float,
    power_seconds: float,
    temperature_c: float | None,
    invalid_records: int,
) -> DischargeSummary:
    duration = (session.ended_at or now) - session.started_at
    duration_s = max(duration.total_seconds(), 0.0)
    return DischargeSummary(
        session=session,
        duration_s=duration_s,
        covered_s=covered_s,
        completeness=completeness(covered_s, duration_s),
        energy_wh=delivered_energy_wh(power_seconds),
        average_power_w=power_seconds / covered_s if covered_s else None,
        average_temperature_c=temperature_c,
        invalid_records=invalid_records,
    )


def is_full_test(session: DischargeSession) -> bool:
    """Повний тест починається із зарядженого джерела й триває до його вимкнення."""
    return (
        session.kind is SessionKind.CONTROL_TEST
        and session.ended_at is not None
        and session.is_fully_charged
        and session.is_full_discharge
    )


def _are_conditions_close(
    test: DischargeSummary, base: DischargeSummary, settings: CalculationSettings
) -> bool:
    """Порівнює потужність і температуру; без температури умови невідомі."""
    if test.average_temperature_c is None or base.average_temperature_c is None:
        return False
    power_deviation = abs(test.average_power_w / base.average_power_w - 1)
    temperature_deviation = abs(test.average_temperature_c - base.average_temperature_c)
    return (
        power_deviation <= settings.max_test_power_deviation
        and temperature_deviation <= settings.max_test_temperature_deviation_c
    )


def find_comparable_tests(
    db: Session, source_id: int, settings: CalculationSettings, now: datetime
) -> list[DischargeSummary]:
    """Повертає тести, сумірні з останнім придатним, від новіших до давніших."""
    condition = and_(
        DischargeSession.source_id == source_id,
        DischargeSession.kind == SessionKind.CONTROL_TEST,
        DischargeSession.ended_at.is_not(None),
        DischargeSession.is_fully_charged,
        DischargeSession.is_full_discharge,
    )
    tests = [
        test
        for test in _summarize(db, condition, now)
        if test.completeness >= settings.min_test_completeness and test.energy_wh > 0
    ]
    return [test for test in tests if _are_conditions_close(test, tests[0], settings)]


def get_reference_energy(
    db: Session, source: PowerSource, settings: CalculationSettings, now: datetime
) -> ReferenceEnergy:
    """Визначає опорну енергію за тестами або за значенням користувача."""
    tests = find_comparable_tests(db, source.id, settings, now)
    return _to_reference(source, tests, settings)


def _to_reference(
    source: PowerSource, tests: list[DischargeSummary], settings: CalculationSettings
) -> ReferenceEnergy:
    if len(tests) < settings.min_comparable_tests:
        return ReferenceEnergy(
            source.usable_energy_wh, settings.default_energy_uncertainty, True, tests
        )
    energy_wh, uncertainty = reference_energy(
        [test.energy_wh for test in tests], settings.metering_uncertainty
    )
    return ReferenceEnergy(energy_wh, uncertainty, False, tests)


def assess_condition(
    db: Session, source: PowerSource, settings: CalculationSettings, now: datetime
) -> SourceCondition:
    """Оцінює, як змінилася віддана енергія за серією сумірних тестів."""
    reference = get_reference_energy(db, source, settings, now)
    if reference.is_preliminary:
        return SourceCondition(reference, None, None, None)
    change, margin = relative_change(
        first=reference.tests[-1].energy_wh,
        last=reference.tests[0].energy_wh,
        uncertainty=settings.metering_uncertainty,
    )
    return SourceCondition(reference, change, change - margin, change + margin)


def is_test_degraded(
    db: Session, session: DischargeSession, settings: CalculationSettings, now: datetime
) -> bool:
    """Перевіряє, чи новий тест віддав помітно менше енергії за попередні."""
    tests = find_comparable_tests(db, session.source_id, settings, now)
    if not tests or tests[0].session.id != session.id:
        return False
    previous = tests[1:]
    if len(previous) < settings.min_comparable_tests:
        return False
    expected_wh, _ = reference_energy(
        [test.energy_wh for test in previous], settings.metering_uncertainty
    )
    return tests[0].energy_wh < expected_wh * (1 - settings.test_degradation_threshold)


def measure_recent_power(
    db: Session, session: DischargeSession, now: datetime, window: timedelta
) -> tuple[float, float] | None:
    """Повертає середню потужність за останній час і її відносний розкид."""
    statement = (
        select(
            func.sum(Measurement.avg_power_w * Measurement.duration_s)
            / func.sum(Measurement.duration_s),
            func.coalesce(func.stddev_samp(Measurement.avg_power_w), 0.0),
        )
        .join(Device, Device.id == Measurement.device_id)
        .where(
            Device.source_id == session.source_id,
            Measurement.measured_at >= max(session.started_at, now - window),
            Measurement.measured_at < now,
            Measurement.is_valid,
        )
    )
    power_w, deviation_w = db.execute(statement).one()
    if power_w is None or power_w <= 0:
        return None
    return power_w, deviation_w / power_w
