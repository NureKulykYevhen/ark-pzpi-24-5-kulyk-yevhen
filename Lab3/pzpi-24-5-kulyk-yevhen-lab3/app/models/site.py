"""Об'єкти та доступ користувачів до них."""

from enum import StrEnum

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.account import User
from app.models.base import Base, CreatedAtMixin, IdMixin, enum_type


class SiteRole(StrEnum):
    """Роль користувача в межах одного об'єкта."""

    VIEWER = "viewer"
    OWNER = "owner"


class Site(IdMixin, CreatedAtMixin, Base):
    """Об'єкт, де розміщено джерела живлення: оселя, офіс, будинок."""

    __tablename__ = "sites"

    name: Mapped[str] = mapped_column(String(120))
    address: Mapped[str | None] = mapped_column(String(255))
    time_zone: Mapped[str] = mapped_column(String(64), default="Europe/Kyiv")


class SiteMember(CreatedAtMixin, Base):
    """Доступ користувача до об'єкта (зв'язок «багато до багатьох»)."""

    __tablename__ = "site_members"

    site_id: Mapped[int] = mapped_column(
        ForeignKey("sites.id", ondelete="CASCADE"), primary_key=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[SiteRole] = mapped_column(enum_type(SiteRole, "role"))

    user: Mapped[User] = relationship()
