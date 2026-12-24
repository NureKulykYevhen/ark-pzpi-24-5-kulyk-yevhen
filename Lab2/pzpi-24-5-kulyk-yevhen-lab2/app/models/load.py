"""Прилади та профілі навантаження."""

from sqlalchemy import CheckConstraint, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, CreatedAtMixin, IdMixin


class Appliance(IdMixin, CreatedAtMixin, Base):
    """Прилад, який живиться від резервного джерела."""

    __tablename__ = "appliances"
    __table_args__ = (
        CheckConstraint("power_w > 0", name="power_positive"),
        CheckConstraint(
            "power_uncertainty >= 0 AND power_uncertainty < 1", name="uncertainty_range"
        ),
    )

    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))
    power_w: Mapped[float]
    power_uncertainty: Mapped[float] = mapped_column(default=0.05)


class LoadProfile(IdMixin, CreatedAtMixin, Base):
    """Сценарій навантаження: які прилади й коли працюють."""

    __tablename__ = "load_profiles"

    site_id: Mapped[int] = mapped_column(ForeignKey("sites.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(120))

    items: Mapped[list["LoadProfileItem"]] = relationship(
        cascade="all, delete-orphan",
        passive_deletes=True,
        order_by="(LoadProfileItem.start_minute, LoadProfileItem.id)",
    )


class LoadProfileItem(IdMixin, Base):
    """Робота приладу в межах сценарію; інтервали можуть перекриватися."""

    __tablename__ = "load_profile_items"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("start_minute >= 0", name="start_not_negative"),
        CheckConstraint("duration_minutes > 0", name="duration_positive"),
    )

    profile_id: Mapped[int] = mapped_column(
        ForeignKey("load_profiles.id", ondelete="CASCADE"), index=True
    )
    # Прилад зі сценарію не можна вилучити окремо. Перевірку відкладено до кінця
    # транзакції, щоб вилучення об'єкта спершу каскадно прибрало самі сценарії.
    appliance_id: Mapped[int] = mapped_column(
        ForeignKey("appliances.id", deferrable=True, initially="DEFERRED"), index=True
    )
    quantity: Mapped[int] = mapped_column(default=1)
    start_minute: Mapped[int] = mapped_column(default=0)
    duration_minutes: Mapped[int]
