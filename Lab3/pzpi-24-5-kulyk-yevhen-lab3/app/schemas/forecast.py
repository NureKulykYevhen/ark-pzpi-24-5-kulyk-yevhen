"""Схеми підсумків сеансів, стану джерела та прогнозів."""

from datetime import datetime

from pydantic import model_validator

from app.models import ExplanationSource
from app.schemas.common import InputModel, OutputModel, PositiveFloat
from app.schemas.load import Uncertainty


class ForecastCreate(InputModel):
    """Навантаження для прогнозу: профіль, потужність або поточні вимірювання."""

    load_profile_id: int | None = None
    power_w: PositiveFloat | None = None
    power_uncertainty: Uncertainty = 0.05
    # Ураховується, лише коли незавершеного сеансу немає.
    is_fully_charged: bool = False

    @model_validator(mode="after")
    def check_single_load(self) -> "ForecastCreate":
        if self.load_profile_id is not None and self.power_w is not None:
            raise ValueError("specify either load_profile_id or power_w")
        return self


class ForecastRead(OutputModel):
    """Прогноз автономії з інтервалом і припущеннями."""

    id: int
    source_id: int
    session_id: int | None
    load_profile_id: int | None
    reference_energy_wh: float
    reference_test_count: int
    delivered_energy_wh: float
    completeness: float | None
    average_power_w: float
    predicted_minutes: float
    lower_minutes: float
    upper_minutes: float
    relative_uncertainty: float
    is_preliminary: bool
    is_reliable: bool
    warnings: list[str]
    explanation: str | None
    explanation_source: ExplanationSource | None
    actual_minutes: float | None
    relative_error: float | None
    created_at: datetime


class SessionSummaryRead(OutputModel):
    """Підсумок сеансу за достовірними вимірюваннями."""

    session_id: int
    started_at: datetime
    ended_at: datetime | None
    duration_s: float
    covered_s: float
    completeness: float
    energy_wh: float
    average_power_w: float | None
    average_temperature_c: float | None
    invalid_records: int


class SourceConditionRead(OutputModel):
    """Оцінка стану джерела за серією сумірних тестів."""

    reference_energy_wh: float
    reference_uncertainty: float
    is_preliminary: bool
    change: float | None
    lower_change: float | None
    upper_change: float | None
    tests: list[SessionSummaryRead]
