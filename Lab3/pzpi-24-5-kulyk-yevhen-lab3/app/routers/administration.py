"""Маршрути адміністрування.

Роль перевіряється для всього маршрутизатора, тому новий маршрут не можна
випадково залишити відкритим.
"""

from datetime import UTC, datetime
from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Query, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.dependencies import CurrentUser, Database, FormatParam, PageParams, require_role
from app.errors import NotFoundError
from app.models import AuditAction, CalculationSetting, SystemRole, Tariff, User
from app.routers.measurements import PeriodEnd, PeriodStart
from app.schemas.administration import (
    MEDIA_TYPES,
    AuditRead,
    BackupRead,
    CertificateRead,
    CertificateWrite,
    ImportResult,
    SettingRead,
    SettingUpdate,
    SystemStatus,
    TariffRead,
    TariffUpdate,
    UserAdminRead,
    UserAdminUpdate,
)
from app.schemas.common import Page
from app.services import (
    administration,
    audit,
    backups,
    calculation_settings,
    catalogs,
    certificates,
)
from app.services.common import paginate

data_router = APIRouter(
    prefix="/admin",
    tags=["Адміністрування даних"],
    dependencies=[Depends(require_role(SystemRole.DATA_ADMIN))],
)
system_router = APIRouter(
    prefix="/admin",
    tags=["Адміністрування системи"],
    dependencies=[Depends(require_role(SystemRole.SYSTEM_ADMIN))],
)


@data_router.get(
    "/settings", response_model=list[SettingRead], summary="Переглянути параметри обчислень"
)
def list_settings(db: Database) -> list[CalculationSetting]:
    return list(db.scalars(select(CalculationSetting).order_by(CalculationSetting.key)))


@data_router.patch(
    "/settings/{key}", response_model=SettingRead, summary="Змінити параметр обчислень"
)
def change_setting(
    key: str, data: SettingUpdate, user: CurrentUser, db: Database
) -> CalculationSetting:
    return calculation_settings.change(db, user.id, key, data.value)


@data_router.patch("/tariffs/{code}", response_model=TariffRead, summary="Змінити тариф")
def change_tariff(code: str, data: TariffUpdate, user: CurrentUser, db: Database) -> Tariff:
    return administration.change_tariff(db, user, code, data)


@data_router.get("/appliance-types/export", summary="Експортувати довідник приладів")
def export_appliance_types(db: Database, data_format: FormatParam) -> Response:
    content = catalogs.export_appliance_types(db, data_format)
    return Response(content, media_type=MEDIA_TYPES[data_format])


@data_router.post("/appliance-types/import", summary="Імпортувати довідник приладів")
def import_appliance_types(
    user: CurrentUser,
    db: Database,
    data_format: FormatParam,
    content: Annotated[str, Body(media_type="text/plain", max_length=1_000_000)],
) -> ImportResult:
    return catalogs.import_appliance_types(db, user, content, data_format)


@data_router.delete(
    "/appliance-types/{code}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Вилучити типовий прилад",
)
def delete_appliance_type(code: str, user: CurrentUser, db: Database) -> None:
    catalogs.delete_appliance_type(db, user, code)


@system_router.get("/status", summary="Переглянути стан системи")
def read_status(db: Database) -> SystemStatus:
    return administration.get_status(db, datetime.now(UTC))


@system_router.get("/users", response_model=Page[UserAdminRead], summary="Знайти користувачів")
def list_users(
    user: CurrentUser,
    db: Database,
    page: PageParams,
    query: Annotated[str | None, Query(max_length=120, description="Ім'я або адреса")] = None,
    role: SystemRole | None = None,
    is_active: bool | None = None,
) -> dict[str, Any]:
    statement = administration.user_list_statement(user, query, role, is_active)
    return paginate(db, statement, page.limit, page.offset)


@system_router.patch(
    "/users/{user_id}",
    response_model=UserAdminRead,
    summary="Змінити роль, тариф або заблокувати користувача",
)
def change_user(user_id: int, data: UserAdminUpdate, user: CurrentUser, db: Database) -> User:
    return administration.change_user(db, user, user_id, data)


@system_router.get("/audit-log", response_model=Page[AuditRead], summary="Переглянути журнал дій")
def list_audit(
    db: Database,
    page: PageParams,
    action: AuditAction | None = None,
    actor_id: int | None = None,
    start: PeriodStart = None,
    end: PeriodEnd = None,
) -> dict[str, Any]:
    statement = audit.list_statement(action, actor_id, start, end)
    return paginate(db, statement, page.limit, page.offset)


@system_router.get(
    "/backups", response_model=list[BackupRead], summary="Переглянути резервні копії"
)
def list_backups() -> list[backups.Backup]:
    return backups.list_backups()


@system_router.post(
    "/backups",
    response_model=BackupRead,
    status_code=status.HTTP_201_CREATED,
    summary="Створити резервну копію",
)
def create_backup(user: CurrentUser, db: Database) -> backups.Backup:
    return backups.create_backup(db, user.id)


@system_router.get("/backups/{name}", summary="Завантажити резервну копію")
def download_backup(name: str) -> FileResponse:
    return FileResponse(backups.get_path(name), filename=name)


@system_router.post(
    "/backups/{name}/restore", response_model=BackupRead, summary="Відновити дані з копії"
)
def restore_backup(name: str, user: CurrentUser, db: Database) -> backups.Backup:
    return backups.restore_backup(db, user.id, name)


@system_router.get(
    "/certificate", response_model=CertificateRead, summary="Перевірити строк дії сертифіката"
)
def read_certificate() -> certificates.CertificateInfo:
    certificate = certificates.read_current(datetime.now(UTC))
    if certificate is None:
        raise NotFoundError
    return certificate


@system_router.put("/certificate", response_model=CertificateRead, summary="Замінити сертифікат")
def replace_certificate(
    data: CertificateWrite, user: CurrentUser, db: Database
) -> certificates.CertificateInfo:
    return certificates.replace_certificate(
        db, user.id, data.certificate_pem, data.private_key_pem, datetime.now(UTC)
    )
