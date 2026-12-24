"""Спільні елементи моделей."""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import BigInteger, DateTime, Enum, Identity, MetaData, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

# Сталі назви обмежень потрібні для відтворюваних міграцій.
NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Базовий клас моделей; увесь час зберігається з часовим поясом (UTC)."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)
    type_annotation_map = {datetime: DateTime(timezone=True)}


class IdMixin:
    """Сурогатний первинний ключ."""

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)


class CreatedAtMixin:
    """Час створення запису, який установлює СУБД."""

    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


def enum_type(enum_class: type[StrEnum], name: str) -> Enum:
    """Подає перелік рядком з обмеженням CHECK, а не окремим типом СУБД."""
    return Enum(
        enum_class,
        name=name,
        native_enum=False,
        create_constraint=True,
        length=32,
        values_callable=lambda items: [item.value for item in items],
    )
