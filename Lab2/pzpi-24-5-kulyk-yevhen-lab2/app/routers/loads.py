"""Маршрути приладів і профілів навантаження."""

from typing import Any

from fastapi import APIRouter, status
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.dependencies import CurrentUser, Database, PageParams
from app.models import Appliance, LoadProfile
from app.schemas.common import Page
from app.schemas.load import (
    ApplianceCreate,
    ApplianceRead,
    ApplianceUpdate,
    ProfileCreate,
    ProfileRead,
    ProfileUpdate,
)
from app.services import loads
from app.services.common import (
    check_site_access,
    delete,
    get_accessible,
    order_by_name,
    paginate,
    save,
    update,
)

appliance_router = APIRouter(tags=["Прилади"])
profile_router = APIRouter(tags=["Профілі навантаження"])


@appliance_router.get(
    "/sites/{site_id}/appliances",
    response_model=Page[ApplianceRead],
    summary="Переглянути прилади об'єкта",
)
def list_appliances(
    site_id: int, user: CurrentUser, db: Database, page: PageParams
) -> dict[str, Any]:
    check_site_access(db, user, site_id)
    statement = (
        select(Appliance)
        .where(Appliance.site_id == site_id)
        .order_by(order_by_name(Appliance.name, user), Appliance.id)
    )
    return paginate(db, statement, page.limit, page.offset)


@appliance_router.post(
    "/sites/{site_id}/appliances",
    response_model=ApplianceRead,
    status_code=status.HTTP_201_CREATED,
    summary="Додати прилад",
)
def create_appliance(
    site_id: int, data: ApplianceCreate, user: CurrentUser, db: Database
) -> Appliance:
    check_site_access(db, user, site_id, write=True)
    return save(db, Appliance(site_id=site_id, **data.model_dump()))


@appliance_router.patch(
    "/appliances/{appliance_id}", response_model=ApplianceRead, summary="Змінити прилад"
)
def update_appliance(
    appliance_id: int, data: ApplianceUpdate, user: CurrentUser, db: Database
) -> Appliance:
    return update(db, get_accessible(db, user, Appliance, appliance_id, write=True), data)


@appliance_router.delete(
    "/appliances/{appliance_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Вилучити прилад",
)
def delete_appliance(appliance_id: int, user: CurrentUser, db: Database) -> None:
    delete(db, get_accessible(db, user, Appliance, appliance_id, write=True))


@profile_router.get(
    "/sites/{site_id}/load-profiles",
    response_model=Page[ProfileRead],
    summary="Переглянути профілі навантаження",
)
def list_profiles(
    site_id: int, user: CurrentUser, db: Database, page: PageParams
) -> dict[str, Any]:
    check_site_access(db, user, site_id)
    statement = (
        select(LoadProfile)
        .options(selectinload(LoadProfile.items))
        .where(LoadProfile.site_id == site_id)
        .order_by(order_by_name(LoadProfile.name, user), LoadProfile.id)
    )
    return paginate(db, statement, page.limit, page.offset)


@profile_router.post(
    "/sites/{site_id}/load-profiles",
    response_model=ProfileRead,
    status_code=status.HTTP_201_CREATED,
    summary="Створити профіль навантаження",
)
def create_profile(
    site_id: int, data: ProfileCreate, user: CurrentUser, db: Database
) -> LoadProfile:
    check_site_access(db, user, site_id, write=True)
    return loads.create_profile(db, site_id, data)


@profile_router.get(
    "/load-profiles/{profile_id}", response_model=ProfileRead, summary="Отримати профіль"
)
def read_profile(profile_id: int, user: CurrentUser, db: Database) -> LoadProfile:
    return get_accessible(db, user, LoadProfile, profile_id)


@profile_router.patch(
    "/load-profiles/{profile_id}", response_model=ProfileRead, summary="Змінити профіль"
)
def update_profile(
    profile_id: int, data: ProfileUpdate, user: CurrentUser, db: Database
) -> LoadProfile:
    profile = get_accessible(db, user, LoadProfile, profile_id, write=True)
    return loads.update_profile(db, profile, data)


@profile_router.delete(
    "/load-profiles/{profile_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Вилучити профіль",
)
def delete_profile(profile_id: int, user: CurrentUser, db: Database) -> None:
    delete(db, get_accessible(db, user, LoadProfile, profile_id, write=True))
