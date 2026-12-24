"""Залежності маршрутів: сеанс БД, поточний користувач і пристрій."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Query, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.errors import ForbiddenError, UnauthorizedError
from app.models import Device, SystemRole, User, UserSession
from app.schemas.administration import DataFormat
from app.services import accounts, devices

bearer_scheme = HTTPBearer(auto_error=False, description="Маркер доступу користувача")
serial_scheme = APIKeyHeader(name="X-Device-Serial", scheme_name="DeviceSerial", auto_error=False)
key_scheme = APIKeyHeader(name="X-Device-Key", scheme_name="DeviceKey", auto_error=False)

Database = Annotated[Session, Depends(get_db)]


def get_current_session(
    db: Database,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> UserSession:
    """Визначає чинний сеанс користувача за маркером доступу."""
    if credentials is None:
        raise UnauthorizedError("not_authenticated")
    return accounts.get_active_session(db, credentials.credentials)


CurrentSession = Annotated[UserSession, Depends(get_current_session)]


def get_current_user(session: CurrentSession) -> User:
    """Повертає користувача поточного сеансу."""
    return session.user


def require_role(role: SystemRole) -> Callable[[User], None]:
    """Створює перевірку системної ролі для групи маршрутів."""

    def check(user: Annotated[User, Depends(get_current_user)]) -> None:
        if user.system_role is not role:
            raise ForbiddenError("admin_required")

    return check


def get_current_device(
    db: Database,
    serial_number: Annotated[str | None, Security(serial_scheme)],
    device_key: Annotated[str | None, Security(key_scheme)],
) -> Device:
    """Визначає пристрій за серійним номером і ключем."""
    if not serial_number or not device_key:
        raise UnauthorizedError("invalid_device_key")
    return devices.authenticate_device(db, serial_number, device_key)


class Pagination:
    """Параметри сторінки списку."""

    def __init__(
        self,
        limit: Annotated[int, Query(ge=1, le=500, description="Розмір сторінки")] = 50,
        offset: Annotated[int, Query(ge=0, description="Кількість пропущених записів")] = 0,
    ) -> None:
        self.limit = limit
        self.offset = offset


CurrentUser = Annotated[User, Depends(get_current_user)]
CurrentDevice = Annotated[Device, Depends(get_current_device)]
PageParams = Annotated[Pagination, Depends()]
FormatParam = Annotated[DataFormat, Query(alias="format", description="Формат даних")]
