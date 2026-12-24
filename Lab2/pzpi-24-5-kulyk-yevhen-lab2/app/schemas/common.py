"""Спільні типи схем."""

from typing import Annotated
from zoneinfo import available_timezones

from pydantic import (
    AfterValidator,
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)


def _check_time_zone(value: str) -> str:
    if value not in available_timezones():
        raise ValueError("unknown time zone")
    return value


Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
TimeZone = Annotated[str, AfterValidator(_check_time_zone)]
PositiveFloat = Annotated[float, Field(gt=0, allow_inf_nan=False)]
FiniteFloat = Annotated[float, Field(allow_inf_nan=False)]
UtcDateTime = AwareDatetime


class InputModel(BaseModel):
    """Вхідні дані; невідомі поля відхиляються."""

    model_config = ConfigDict(extra="forbid")


class OutputModel(BaseModel):
    """Вихідні дані, сформовані з моделей ORM."""

    model_config = ConfigDict(from_attributes=True)


class Page[ItemT](BaseModel):
    """Сторінка списку."""

    items: list[ItemT]
    total: int
    limit: int
    offset: int


class ErrorBody(BaseModel):
    """Опис помилки: сталий код і локалізований текст."""

    code: str
    message: str
    details: list[dict]


class ErrorResponse(BaseModel):
    """Відповідь з описом помилки."""

    error: ErrorBody
