"""Запуск міграцій Alembic."""

from alembic import context

from app.database import get_engine
from app.models import Base


def is_included(name: str, type_: str, _parent_names: dict) -> bool:
    """Пропускає секції вимірювань, бо їх створює сама міграція."""
    return not (type_ == "table" and name.startswith("measurements_"))


def run_migrations() -> None:
    """Виконує міграції в одній транзакції."""
    with get_engine().connect() as connection:
        context.configure(
            connection=connection, target_metadata=Base.metadata, include_name=is_included
        )
        with context.begin_transaction():
            context.run_migrations()


run_migrations()
