"""Джерела живлення, вимірювальні пристрої та калібрування."""

from datetime import datetime

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, IdMixin


class PowerSource(IdMixin, CreatedAtMixin, Base):
    """Джерело резервного живлення."""

    __tablename__ = "power_sources"
    __table_args__ = (
        CheckConstraint("nominal_energy_wh > 0", name="nominal_energy_positive"),
        CheckConstraint("usable_energy_wh > 0", name="usable_energy_positive"),
        CheckConstraint("output_voltage_v > 0", name="output_voltage_positive"),
    )

    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    manufacturer: Mapped[str | None] = mapped_column(String(120))
    model: Mapped[str | None] = mapped_column(String(120))
    nominal_energy_wh: Mapped[float]
    usable_energy_wh: Mapped[float]
    output_voltage_v: Mapped[float]


class Device(IdMixin, CreatedAtMixin, Base):
    """Вимірювальний пристрій, закріплений за одним джерелом."""

    __tablename__ = "devices"
    __table_args__ = (
        # Відкликані пристрої лишаються в історії, а чинний може бути лише один.
        Index(
            "uq_devices_active_source",
            "source_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    source_id: Mapped[int] = mapped_column(
        ForeignKey("power_sources.id", ondelete="CASCADE"), index=True
    )
    serial_number: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    firmware_version: Mapped[str | None] = mapped_column(String(32))
    key_hash: Mapped[str] = mapped_column(String(64))
    last_seen_at: Mapped[datetime | None]
    revoked_at: Mapped[datetime | None]

    source: Mapped[PowerSource] = relationship()

    @property
    def site_id(self) -> int:
        """Об'єкт визначається через джерело живлення."""
        return self.source.site_id


class Calibration(IdMixin, Base):
    """Калібрувальні коефіцієнти: виміряне значення · gain + offset."""

    __tablename__ = "calibrations"
    __table_args__ = (
        CheckConstraint("voltage_gain > 0 AND current_gain > 0", name="gains_positive"),
    )

    device_id: Mapped[int] = mapped_column(ForeignKey("devices.id", ondelete="CASCADE"), index=True)
    performed_at: Mapped[datetime]
    voltage_gain: Mapped[float] = mapped_column(default=1.0)
    voltage_offset_v: Mapped[float] = mapped_column(default=0.0)
    current_gain: Mapped[float] = mapped_column(default=1.0)
    current_offset_a: Mapped[float] = mapped_column(default=0.0)
    note: Mapped[str | None] = mapped_column(String(500))
