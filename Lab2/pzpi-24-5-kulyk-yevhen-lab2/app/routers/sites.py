"""Маршрути об'єктів, доступу до них і подій."""

from typing import Any

from fastapi import APIRouter, status
from sqlalchemy import select

from app.dependencies import CurrentUser, Database, PageParams
from app.models import Event, Site
from app.schemas.activity import EventRead
from app.schemas.common import Page
from app.schemas.site import MemberRead, MemberWrite, SiteCreate, SiteRead, SiteUpdate
from app.services import sites
from app.services.common import check_site_access, delete, paginate, update

router = APIRouter(prefix="/sites", tags=["Об'єкти та доступ"])


@router.get("", response_model=Page[SiteRead], summary="Переглянути доступні об'єкти")
def list_sites(user: CurrentUser, db: Database, page: PageParams) -> dict[str, Any]:
    return paginate(db, sites.list_statement(user), page.limit, page.offset)


@router.post(
    "",
    response_model=SiteRead,
    status_code=status.HTTP_201_CREATED,
    summary="Створити об'єкт",
)
def create_site(data: SiteCreate, user: CurrentUser, db: Database) -> Site:
    return sites.create_site(db, user, data)


@router.get("/{site_id}", response_model=SiteRead, summary="Отримати об'єкт")
def read_site(site_id: int, user: CurrentUser, db: Database) -> Site:
    return sites.get_site(db, user, site_id)


@router.patch("/{site_id}", response_model=SiteRead, summary="Змінити об'єкт")
def update_site(site_id: int, data: SiteUpdate, user: CurrentUser, db: Database) -> Site:
    return update(db, sites.get_site(db, user, site_id, write=True), data)


@router.delete(
    "/{site_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Вилучити об'єкт з усіма даними",
)
def delete_site(site_id: int, user: CurrentUser, db: Database) -> None:
    delete(db, sites.get_site(db, user, site_id, write=True))


@router.get("/{site_id}/members", summary="Переглянути учасників об'єкта")
def list_members(site_id: int, user: CurrentUser, db: Database) -> list[MemberRead]:
    return sites.list_members(db, user, site_id)


@router.put("/{site_id}/members", summary="Надати доступ або змінити роль")
def set_member(site_id: int, data: MemberWrite, user: CurrentUser, db: Database) -> MemberRead:
    return sites.set_member(db, user, site_id, data)


@router.delete(
    "/{site_id}/members/{member_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Відкликати доступ",
)
def remove_member(site_id: int, member_id: int, user: CurrentUser, db: Database) -> None:
    sites.remove_member(db, user, site_id, member_id)


@router.get(
    "/{site_id}/events", response_model=Page[EventRead], summary="Переглянути події об'єкта"
)
def list_events(site_id: int, user: CurrentUser, db: Database, page: PageParams) -> dict[str, Any]:
    check_site_access(db, user, site_id)
    statement = (
        select(Event)
        .where(Event.site_id == site_id)
        .order_by(Event.occurred_at.desc(), Event.id.desc())
    )
    return paginate(db, statement, page.limit, page.offset)
