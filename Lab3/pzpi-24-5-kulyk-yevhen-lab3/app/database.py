"""Під'єднання до бази даних і сеанси ORM."""

from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session

from app.config import get_settings


@lru_cache
def get_engine() -> Engine:
    """Створює пул з'єднань; непридатні з'єднання замінюються перед запитом."""
    return create_engine(get_settings().database_url, pool_pre_ping=True)


def get_db() -> Iterator[Session]:
    """Надає запиту окремий сеанс; незавершена транзакція скасовується."""
    with Session(get_engine()) as db:
        yield db
