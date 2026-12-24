"""Маршрути джерел живлення, пристроїв і калібрувань."""

from typing import Any

from fastapi import APIRouter, status
from sqlalchemy import select

from app.dependencies import CurrentUser, Database, PageParams
from app.models import Calibration, Device, PowerSource
from app.schemas.common import Page
from app.schemas.equipment import (
    CalibrationCreate,
    CalibrationRead,
    DeviceCreate,
    DeviceRead,
    DeviceRegistered,
    DeviceUpdate,
    SourceCreate,
    SourceRead,
    SourceUpdate,
)
from app.services import devices, sources
from app.services.common import (
    check_site_access,
    delete,
    get_accessible,
    order_by_name,
    paginate,
    save,
    update,
)

source_router = APIRouter(tags=["Джерела живлення"])
device_router = APIRouter(tags=["Пристрої та калібрування"])


@source_router.get(
    "/sites/{site_id}/sources",
    response_model=Page[SourceRead],
    summary="Переглянути джерела об'єкта",
)
def list_sources(site_id: int, user: CurrentUser, db: Database, page: PageParams) -> dict[str, Any]:
    check_site_access(db, user, site_id)
    statement = (
        select(PowerSource)
        .where(PowerSource.site_id == site_id)
        .order_by(order_by_name(PowerSource.name, user), PowerSource.id)
    )
    return paginate(db, statement, page.limit, page.offset)


@source_router.post(
    "/sites/{site_id}/sources",
    response_model=SourceRead,
    status_code=status.HTTP_201_CREATED,
    summary="Додати джерело",
)
def create_source(site_id: int, data: SourceCreate, user: CurrentUser, db: Database) -> PowerSource:
    check_site_access(db, user, site_id, write=True)
    return sources.create_source(db, user, site_id, data)


@source_router.get("/sources/{source_id}", response_model=SourceRead, summary="Отримати джерело")
def read_source(source_id: int, user: CurrentUser, db: Database) -> PowerSource:
    return get_accessible(db, user, PowerSource, source_id)


@source_router.patch("/sources/{source_id}", response_model=SourceRead, summary="Змінити джерело")
def update_source(
    source_id: int, data: SourceUpdate, user: CurrentUser, db: Database
) -> PowerSource:
    return update(db, get_accessible(db, user, PowerSource, source_id, write=True), data)


@source_router.delete(
    "/sources/{source_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Вилучити джерело з його історією",
)
def delete_source(source_id: int, user: CurrentUser, db: Database) -> None:
    delete(db, get_accessible(db, user, PowerSource, source_id, write=True))


@device_router.get(
    "/sources/{source_id}/devices",
    response_model=list[DeviceRead],
    summary="Переглянути пристрої джерела",
)
def list_devices(source_id: int, user: CurrentUser, db: Database) -> list[Device]:
    get_accessible(db, user, PowerSource, source_id)
    statement = select(Device).where(Device.source_id == source_id).order_by(Device.id.desc())
    return list(db.scalars(statement))


@device_router.post(
    "/sources/{source_id}/devices",
    status_code=status.HTTP_201_CREATED,
    summary="Зареєструвати пристрій і отримати ключ",
)
def register_device(
    source_id: int, data: DeviceCreate, user: CurrentUser, db: Database
) -> DeviceRegistered:
    source = get_accessible(db, user, PowerSource, source_id, write=True)
    return devices.register_device(db, source, data)


@device_router.get("/devices/{device_id}", response_model=DeviceRead, summary="Отримати пристрій")
def read_device(device_id: int, user: CurrentUser, db: Database) -> Device:
    return get_accessible(db, user, Device, device_id)


@device_router.patch("/devices/{device_id}", response_model=DeviceRead, summary="Змінити пристрій")
def update_device(device_id: int, data: DeviceUpdate, user: CurrentUser, db: Database) -> Device:
    return update(db, get_accessible(db, user, Device, device_id, write=True), data)


@device_router.post(
    "/devices/{device_id}/revoke",
    response_model=DeviceRead,
    summary="Відкликати доступ пристрою",
)
def revoke_device(device_id: int, user: CurrentUser, db: Database) -> Device:
    return devices.revoke_device(db, user, get_accessible(db, user, Device, device_id, write=True))


@device_router.get(
    "/devices/{device_id}/calibrations",
    response_model=list[CalibrationRead],
    summary="Переглянути калібрування",
)
def list_calibrations(device_id: int, user: CurrentUser, db: Database) -> list[Calibration]:
    get_accessible(db, user, Device, device_id)
    statement = (
        select(Calibration)
        .where(Calibration.device_id == device_id)
        .order_by(Calibration.performed_at.desc(), Calibration.id.desc())
    )
    return list(db.scalars(statement))


@device_router.post(
    "/devices/{device_id}/calibrations",
    response_model=CalibrationRead,
    status_code=status.HTTP_201_CREATED,
    summary="Додати калібрування",
)
def create_calibration(
    device_id: int, data: CalibrationCreate, user: CurrentUser, db: Database
) -> Calibration:
    get_accessible(db, user, Device, device_id, write=True)
    return save(db, Calibration(device_id=device_id, **data.model_dump()))
