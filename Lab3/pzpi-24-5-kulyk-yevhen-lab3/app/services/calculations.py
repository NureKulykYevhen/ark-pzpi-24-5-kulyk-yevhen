"""Математичні методи: енергія, невизначеність і прогноз автономії.

Функції не звертаються до бази даних, тому їх легко перевірити окремо.
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from math import hypot, sqrt
from statistics import median, stdev

MINUTES_PER_HOUR = 60
SECONDS_PER_MINUTE = 60
SECONDS_PER_HOUR = 3600
# Інтервал t · (1 ± 2u) охоплює приблизно 95 % можливих значень.
COVERAGE_FACTOR = 2


@dataclass(frozen=True)
class ApplianceUse:
    """Робота приладу в профілі навантаження."""

    appliance_id: int
    power_w: float
    uncertainty: float
    start_minute: float
    duration_minutes: float


@dataclass(frozen=True)
class LoadSegment:
    """Проміжок профілю зі сталою потужністю."""

    duration_minutes: float
    power_w: float

    @property
    def energy_wh(self) -> float:
        return self.power_w * self.duration_minutes / MINUTES_PER_HOUR


@dataclass(frozen=True)
class Load:
    """Навантаження: проміжки, що повторюються, і відносна невизначеність."""

    segments: tuple[LoadSegment, ...]
    uncertainty: float

    @property
    def cycle_minutes(self) -> float:
        return sum(segment.duration_minutes for segment in self.segments)

    @property
    def cycle_energy_wh(self) -> float:
        return sum(segment.energy_wh for segment in self.segments)

    @property
    def average_power_w(self) -> float:
        return self.cycle_energy_wh * MINUTES_PER_HOUR / self.cycle_minutes


@dataclass(frozen=True)
class Runtime:
    """Прогнозований час роботи з межами інтервалу, хв."""

    minutes: float
    lower_minutes: float
    upper_minutes: float
    uncertainty: float


def delivered_energy_wh(power_seconds: float) -> float:
    """Формула (1): сума добутків потужності й тривалості, поділена на 3600."""
    return power_seconds / SECONDS_PER_HOUR


def completeness(covered_s: float, total_s: float) -> float:
    """Формула (2): частка сеансу, для якої є достовірні дані."""
    return min(covered_s / total_s, 1.0) if total_s > 0 else 0.0


def constant_load(power_w: float, uncertainty: float) -> Load:
    """Описує стале навантаження як профіль з одного проміжку."""
    return Load((LoadSegment(MINUTES_PER_HOUR, power_w),), uncertainty)


def profile_load(uses: Sequence[ApplianceUse]) -> Load:
    """Перетворює роботу приладів, що може перекриватися, на послідовні проміжки."""
    ends = [use.start_minute + use.duration_minutes for use in uses]
    bounds = sorted({0.0, *(use.start_minute for use in uses), *ends})
    segments = []
    for start, end in zip(bounds, bounds[1:], strict=False):
        power_w = sum(
            use.power_w
            for use, use_end in zip(uses, ends, strict=True)
            if use.start_minute <= start and use_end >= end
        )
        segments.append(LoadSegment(end - start, power_w))
    return Load(tuple(segments), _profile_uncertainty(uses))


def _profile_uncertainty(uses: Sequence[ApplianceUse]) -> float:
    """Додає похибки різних приладів квадратично, бо вони незалежні."""
    energy = defaultdict(float)
    uncertainty = {}
    for use in uses:
        energy[use.appliance_id] += use.power_w * use.duration_minutes
        uncertainty[use.appliance_id] = use.uncertainty
    errors = [energy[key] * uncertainty[key] for key in energy]
    return sqrt(sum(error**2 for error in errors)) / sum(energy.values())


def runtime_minutes(load: Load, energy_wh: float, offset_minutes: float = 0) -> float:
    """Послідовно віднімає енергію проміжків, доки залишок не вичерпається.

    Профіль повторюється циклічно й починається зі зсуву offset_minutes.
    Для сталого навантаження результат збігається з формулою (3).
    """
    if energy_wh <= 0:
        return 0.0
    full_cycles, remaining_wh = divmod(energy_wh, load.cycle_energy_wh)
    elapsed = full_cycles * load.cycle_minutes
    for segment in _rotate(load, offset_minutes):
        if segment.power_w > 0 and segment.energy_wh >= remaining_wh:
            return elapsed + remaining_wh / segment.power_w * MINUTES_PER_HOUR
        remaining_wh -= segment.energy_wh
        elapsed += segment.duration_minutes
    return elapsed


def _rotate(load: Load, offset_minutes: float) -> list[LoadSegment]:
    """Починає цикл профілю з потрібної хвилини."""
    skipped = offset_minutes % load.cycle_minutes
    for index, segment in enumerate(load.segments):
        if skipped < segment.duration_minutes:
            head = LoadSegment(segment.duration_minutes - skipped, segment.power_w)
            tail = LoadSegment(skipped, segment.power_w)
            return [head, *load.segments[index + 1 :], *load.segments[:index], tail]
        skipped -= segment.duration_minutes
    return list(load.segments)


def predict_runtime(
    load: Load,
    reference_wh: float,
    reference_uncertainty: float,
    delivered_wh: float,
    metering_uncertainty: float,
    offset_minutes: float = 0,
) -> Runtime:
    """Обчислює прогноз (3) та його відносну невизначеність (4)."""
    remaining_wh = reference_wh - delivered_wh
    energy_error_wh = hypot(
        reference_wh * reference_uncertainty, delivered_wh * metering_uncertainty
    )
    if remaining_wh <= 0:
        # Опорну енергію вичерпано: відома лише верхня межа залишку.
        upper = runtime_minutes(load, COVERAGE_FACTOR * energy_error_wh, offset_minutes)
        return Runtime(0.0, 0.0, upper, 1.0)
    uncertainty = hypot(energy_error_wh / remaining_wh, load.uncertainty)
    spread_wh = remaining_wh * COVERAGE_FACTOR * uncertainty
    return Runtime(
        minutes=runtime_minutes(load, remaining_wh, offset_minutes),
        lower_minutes=runtime_minutes(load, remaining_wh - spread_wh, offset_minutes),
        upper_minutes=runtime_minutes(load, remaining_wh + spread_wh, offset_minutes),
        uncertainty=uncertainty,
    )


def reference_energy(energies_wh: Sequence[float], min_uncertainty: float) -> tuple[float, float]:
    """Повертає медіану енергії тестів і її відносну невизначеність.

    Розкид тестів не може зробити оцінку точнішою за сам облік енергії.
    """
    middle = median(energies_wh)
    spread = stdev(energies_wh) / middle if len(energies_wh) > 1 else 0.0
    return middle, max(spread, min_uncertainty)


def relative_change(first: float, last: float, uncertainty: float) -> tuple[float, float]:
    """Повертає відносну зміну величини та половину ширини її інтервалу."""
    ratio = last / first
    return ratio - 1, COVERAGE_FACTOR * ratio * hypot(uncertainty, uncertainty)
