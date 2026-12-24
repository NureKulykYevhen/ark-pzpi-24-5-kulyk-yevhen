"""Схеми приладів і профілів навантаження."""

from datetime import datetime
from typing import Annotated

from pydantic import Field

from app.schemas.common import InputModel, Name, OutputModel, PositiveFloat

MAX_PROFILE_MINUTES = 7 * 24 * 60

Uncertainty = Annotated[float, Field(ge=0, lt=1)]


class ApplianceCreate(InputModel):
    """Новий прилад."""

    name: Name
    power_w: PositiveFloat
    power_uncertainty: Uncertainty = 0.05


class ApplianceUpdate(InputModel):
    """Зміни приладу."""

    name: Name = None
    power_w: PositiveFloat = None
    power_uncertainty: Uncertainty = None


class ApplianceRead(OutputModel):
    """Прилад."""

    id: int
    site_id: int
    name: str
    power_w: float
    power_uncertainty: float
    created_at: datetime


class ProfileItemWrite(InputModel):
    """Робота приладу в межах сценарію."""

    appliance_id: int
    quantity: Annotated[int, Field(ge=1, le=1000)] = 1
    start_minute: Annotated[int, Field(ge=0, le=MAX_PROFILE_MINUTES)] = 0
    duration_minutes: Annotated[int, Field(ge=1, le=MAX_PROFILE_MINUTES)]


ProfileItems = Annotated[list[ProfileItemWrite], Field(min_length=1, max_length=100)]


class ProfileCreate(InputModel):
    """Новий профіль навантаження."""

    name: Name
    items: ProfileItems


class ProfileUpdate(InputModel):
    """Зміни профілю; переданий список замінює попередній повністю."""

    name: Name = None
    items: ProfileItems = None


class ProfileItemRead(OutputModel):
    """Елемент профілю навантаження."""

    appliance_id: int
    quantity: int
    start_minute: int
    duration_minutes: int


class ProfileRead(OutputModel):
    """Профіль навантаження."""

    id: int
    site_id: int
    name: str
    items: list[ProfileItemRead]
    created_at: datetime
