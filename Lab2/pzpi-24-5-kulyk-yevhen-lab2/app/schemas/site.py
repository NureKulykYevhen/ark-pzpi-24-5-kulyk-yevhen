"""Схеми об'єктів і доступу до них."""

from datetime import datetime
from typing import Annotated

from pydantic import StringConstraints

from app.models import SiteRole
from app.schemas.account import Email
from app.schemas.common import InputModel, Name, OutputModel, TimeZone

Address = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]


class SiteCreate(InputModel):
    """Новий об'єкт."""

    name: Name
    address: Address | None = None
    time_zone: TimeZone = "Europe/Kyiv"


class SiteUpdate(InputModel):
    """Зміни об'єкта."""

    name: Name = None
    address: Address | None = None
    time_zone: TimeZone = None


class SiteRead(OutputModel):
    """Об'єкт."""

    id: int
    name: str
    address: str | None
    time_zone: str
    created_at: datetime


class MemberWrite(InputModel):
    """Надання або зміна доступу до об'єкта."""

    email: Email
    role: SiteRole


class MemberRead(OutputModel):
    """Користувач, який має доступ до об'єкта."""

    user_id: int
    email: str
    full_name: str
    role: SiteRole
