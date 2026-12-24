"""Маршрути журналу відключень і сеансів роботи джерел."""

from typing import Any

from fastapi import APIRouter, status
from sqlalchemy import select

from app.dependencies import CurrentUser, Database, PageParams
from app.models import DischargeSession, Outage, PowerSource
from app.schemas.activity import (
    OutageCreate,
    OutageRead,
    OutageUpdate,
    SessionCreate,
    SessionRead,
    SessionUpdate,
)
from app.schemas.common import Page
from app.services import activity
from app.services.common import check_site_access, delete, get_accessible, paginate

outage_router = APIRouter(tags=["Журнал відключень"])
session_router = APIRouter(tags=["Сеанси та контрольні тести"])


@outage_router.get(
    "/sites/{site_id}/outages",
    response_model=Page[OutageRead],
    summary="Переглянути журнал відключень",
)
def list_outages(site_id: int, user: CurrentUser, db: Database, page: PageParams) -> dict[str, Any]:
    check_site_access(db, user, site_id)
    statement = (
        select(Outage)
        .where(Outage.site_id == site_id)
        .order_by(Outage.started_at.desc(), Outage.id.desc())
    )
    return paginate(db, statement, page.limit, page.offset)


@outage_router.post(
    "/sites/{site_id}/outages",
    response_model=OutageRead,
    status_code=status.HTTP_201_CREATED,
    summary="Внести відключення",
)
def create_outage(site_id: int, data: OutageCreate, user: CurrentUser, db: Database) -> Outage:
    check_site_access(db, user, site_id, write=True)
    return activity.create_outage(db, site_id, data)


@outage_router.patch(
    "/outages/{outage_id}",
    response_model=OutageRead,
    summary="Уточнити або завершити відключення",
)
def update_outage(outage_id: int, data: OutageUpdate, user: CurrentUser, db: Database) -> Outage:
    outage = get_accessible(db, user, Outage, outage_id, write=True)
    return activity.update_outage(db, outage, data)


@outage_router.delete(
    "/outages/{outage_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Вилучити відключення",
)
def delete_outage(outage_id: int, user: CurrentUser, db: Database) -> None:
    delete(db, get_accessible(db, user, Outage, outage_id, write=True))


@session_router.get(
    "/sources/{source_id}/sessions",
    response_model=Page[SessionRead],
    summary="Переглянути сеанси джерела",
)
def list_sessions(
    source_id: int, user: CurrentUser, db: Database, page: PageParams
) -> dict[str, Any]:
    get_accessible(db, user, PowerSource, source_id)
    statement = (
        select(DischargeSession)
        .where(DischargeSession.source_id == source_id)
        .order_by(DischargeSession.started_at.desc(), DischargeSession.id.desc())
    )
    return paginate(db, statement, page.limit, page.offset)


@session_router.post(
    "/sources/{source_id}/sessions",
    response_model=SessionRead,
    status_code=status.HTTP_201_CREATED,
    summary="Почати або внести сеанс",
)
def create_session(
    source_id: int, data: SessionCreate, user: CurrentUser, db: Database
) -> DischargeSession:
    source = get_accessible(db, user, PowerSource, source_id, write=True)
    return activity.create_session(db, source, data)


@session_router.get("/sessions/{session_id}", response_model=SessionRead, summary="Отримати сеанс")
def read_session(session_id: int, user: CurrentUser, db: Database) -> DischargeSession:
    return get_accessible(db, user, DischargeSession, session_id)


@session_router.patch(
    "/sessions/{session_id}",
    response_model=SessionRead,
    summary="Змінити або завершити сеанс",
)
def update_session(
    session_id: int, data: SessionUpdate, user: CurrentUser, db: Database
) -> DischargeSession:
    session = get_accessible(db, user, DischargeSession, session_id, write=True)
    return activity.update_session(db, session, data)


@session_router.delete(
    "/sessions/{session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Вилучити сеанс",
)
def delete_session(session_id: int, user: CurrentUser, db: Database) -> None:
    delete(db, get_accessible(db, user, DischargeSession, session_id, write=True))
