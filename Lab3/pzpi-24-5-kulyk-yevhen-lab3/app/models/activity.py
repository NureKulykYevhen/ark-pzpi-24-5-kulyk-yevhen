"""Відключення, сеанси роботи джерел, прогнози та події."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, IdMixin, enum_type
from app.models.equipment import PowerSource


class OutageOrigin(StrEnum):
    """Спосіб, у який відключення потрапило до журналу."""

    MANUAL = "manual"
    DEVICE = "device"


class SessionKind(StrEnum):
    """Призначення сеансу роботи джерела."""

    OUTAGE = "outage"
    CONTROL_TEST = "control_test"
    OTHER = "other"


class EventType(StrEnum):
    """Тип події, про яку сповіщають користувача."""

    OUTAGE_STARTED = "outage_started"
    OUTAGE_ENDED = "outage_ended"
    LOW_RUNTIME = "low_runtime"
    DEVICE_OFFLINE = "device_offline"
    TEST_DEGRADATION = "test_degradation"


class ExplanationSource(StrEnum):
    """Походження пояснення прогнозу."""

    LLM = "llm"
    TEMPLATE = "template"


class Outage(IdMixin, CreatedAtMixin, Base):
    """Відключення електропостачання на об'єкті."""

    __tablename__ = "outages"
    __table_args__ = (
        CheckConstraint("ended_at > started_at", name="period"),
        Index(
            "uq_outages_active_site",
            "site_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index("ix_outages_site_started", "site_id", "started_at"),
    )

    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"))
    origin: Mapped[OutageOrigin] = mapped_column(enum_type(OutageOrigin, "origin"))
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]
    note: Mapped[str | None] = mapped_column(String(500))


class DischargeSession(IdMixin, CreatedAtMixin, Base):
    """Безперервна робота джерела: під час відключення, тесту або інша."""

    __tablename__ = "discharge_sessions"
    __table_args__ = (
        CheckConstraint("ended_at > started_at", name="period"),
        CheckConstraint("outage_id IS NULL OR kind = 'outage'", name="outage_kind"),
        Index(
            "uq_discharge_sessions_active_source",
            "source_id",
            unique=True,
            postgresql_where=text("ended_at IS NULL"),
        ),
        Index("ix_discharge_sessions_source_started", "source_id", "started_at"),
    )

    source_id: Mapped[int] = mapped_column(ForeignKey("power_sources.id", ondelete="CASCADE"))
    outage_id: Mapped[int | None] = mapped_column(
        ForeignKey("outages.id", ondelete="SET NULL"), index=True
    )
    load_profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("load_profiles.id", ondelete="SET NULL"), index=True
    )
    kind: Mapped[SessionKind] = mapped_column(enum_type(SessionKind, "kind"))
    started_at: Mapped[datetime]
    ended_at: Mapped[datetime | None]
    is_fully_charged: Mapped[bool] = mapped_column(default=False)
    is_full_discharge: Mapped[bool] = mapped_column(default=False)
    note: Mapped[str | None] = mapped_column(String(500))

    source: Mapped[PowerSource] = relationship()

    @property
    def site_id(self) -> int:
        """Об'єкт визначається через джерело живлення."""
        return self.source.site_id


class Forecast(IdMixin, CreatedAtMixin, Base):
    """Прогноз автономії разом із вихідними даними, з яких його отримано."""

    __tablename__ = "forecasts"
    __table_args__ = (
        CheckConstraint("predicted_minutes >= 0", name="predicted_not_negative"),
        CheckConstraint("relative_uncertainty >= 0", name="uncertainty_not_negative"),
    )

    source_id: Mapped[int] = mapped_column(
        ForeignKey("power_sources.id", ondelete="CASCADE"), index=True
    )
    session_id: Mapped[int | None] = mapped_column(
        ForeignKey("discharge_sessions.id", ondelete="CASCADE"), index=True
    )
    load_profile_id: Mapped[int | None] = mapped_column(
        ForeignKey("load_profiles.id", ondelete="SET NULL"), index=True
    )
    reference_energy_wh: Mapped[float]
    reference_test_count: Mapped[int]
    delivered_energy_wh: Mapped[float]
    completeness: Mapped[float | None]
    average_power_w: Mapped[float]
    predicted_minutes: Mapped[float]
    lower_minutes: Mapped[float]
    upper_minutes: Mapped[float]
    relative_uncertainty: Mapped[float]
    is_preliminary: Mapped[bool]
    is_reliable: Mapped[bool]
    # Коди припущень, через які прогноз є попереднім або ненадійним.
    warnings: Mapped[list[str]] = mapped_column(JSONB)
    explanation: Mapped[str | None]
    explanation_source: Mapped[ExplanationSource | None] = mapped_column(
        enum_type(ExplanationSource, "explanation_source")
    )
    # Заповнюються після повного розряду джерела.
    actual_minutes: Mapped[float | None]
    relative_error: Mapped[float | None]

    source: Mapped[PowerSource] = relationship()

    @property
    def site_id(self) -> int:
        """Об'єкт визначається через джерело живлення."""
        return self.source.site_id


class Event(IdMixin, Base):
    """Подія об'єкта, з якої формується сповіщення."""

    __tablename__ = "events"
    __table_args__ = (Index("ix_events_site_occurred", "site_id", "occurred_at"),)

    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"))
    source_id: Mapped[int | None] = mapped_column(
        ForeignKey("power_sources.id", ondelete="CASCADE"), index=True
    )
    outage_id: Mapped[int | None] = mapped_column(
        ForeignKey("outages.id", ondelete="CASCADE"), index=True
    )
    type: Mapped[EventType] = mapped_column(enum_type(EventType, "type"))
    occurred_at: Mapped[datetime]


class CalculationSetting(Base):
    """Порогове значення обчислень, яке змінює адміністратор даних."""

    __tablename__ = "calculation_settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[float]
