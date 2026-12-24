"""Параметри обчислень, які змінює адміністратор предметних даних."""

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import NotFoundError, UnprocessableError
from app.models import AuditAction, CalculationSetting
from app.services import audit
from app.services.common import save


@dataclass(frozen=True)
class CalculationSettings:
    """Чинні значення параметрів; назви полів збігаються з ключами в БД."""

    min_session_completeness: float
    min_test_completeness: float
    max_test_power_deviation: float
    max_test_temperature_deviation_c: float
    min_comparable_tests: float
    default_energy_uncertainty: float
    metering_uncertainty: float
    low_runtime_minutes: float
    device_offline_minutes: float
    test_degradation_threshold: float


# Допустимі межі не дають адміністраторові зробити обчислення безглуздими.
LIMITS = {
    "min_session_completeness": (0.5, 1),
    "min_test_completeness": (0.5, 1),
    "max_test_power_deviation": (0.01, 0.5),
    "max_test_temperature_deviation_c": (1, 20),
    "min_comparable_tests": (2, 20),
    "default_energy_uncertainty": (0.05, 0.5),
    "metering_uncertainty": (0.001, 0.2),
    "low_runtime_minutes": (1, 1440),
    "device_offline_minutes": (1, 1440),
    "test_degradation_threshold": (0.05, 0.9),
}


def load(db: Session) -> CalculationSettings:
    """Зчитує всі параметри одним запитом."""
    rows = db.execute(select(CalculationSetting.key, CalculationSetting.value))
    return CalculationSettings(**{key: value for key, value in rows if key in LIMITS})


def change(db: Session, actor_id: int, key: str, value: float) -> CalculationSetting:
    """Змінює параметр у допустимих межах і записує попереднє значення до журналу."""
    setting = db.get(CalculationSetting, key)
    if setting is None:
        raise NotFoundError
    lower, upper = LIMITS[key]
    if not lower <= value <= upper:
        raise UnprocessableError("setting_out_of_range")
    audit.record(
        db,
        AuditAction.SETTING_CHANGED,
        actor_id=actor_id,
        target=key,
        old=setting.value,
        new=value,
    )
    setting.value = value
    return save(db, setting)
