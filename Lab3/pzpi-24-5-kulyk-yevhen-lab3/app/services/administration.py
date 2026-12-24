"""Керування користувачами й тарифами та стан системи."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import Select, func, or_, select, update
from sqlalchemy.orm import Session

from app.errors import ConflictError, NotFoundError, UnprocessableError
from app.models import (
    AuditAction,
    Device,
    Event,
    Measurement,
    Outage,
    Site,
    SystemRole,
    Tariff,
    User,
    UserSession,
)
from app.schemas.administration import SystemStatus, TariffUpdate, UserAdminUpdate
from app.services import audit, backups, calculation_settings, certificates
from app.services.common import assign, order_by_name, save


def user_list_statement(
    admin: User, query: str | None, role: SystemRole | None, is_active: bool | None
) -> Select[tuple[User]]:
    """Формує запит на користувачів за частиною імені чи адреси, роллю та станом."""
    statement = select(User).order_by(order_by_name(User.full_name, admin), User.id)
    if query:
        statement = statement.where(
            or_(
                User.full_name.icontains(query, autoescape=True),
                User.email.icontains(query, autoescape=True),
            )
        )
    if role is not None:
        statement = statement.where(User.system_role == role)
    if is_active is not None:
        statement = statement.where(User.is_active == is_active)
    return statement


def change_user(db: Session, admin: User, user_id: int, data: UserAdminUpdate) -> User:
    """Змінює роль, тариф або блокування; блокування завершує всі сеанси.

    Власну роль і доступ змінити не можна, тому система не залишиться без
    адміністратора.
    """
    user = db.get(User, user_id)
    if user is None:
        raise NotFoundError
    if user.id == admin.id and data.model_fields_set & {"system_role", "is_active"}:
        raise ConflictError("own_account")
    if data.tariff_code is not None and db.get(Tariff, data.tariff_code) is None:
        raise UnprocessableError("unknown_tariff")
    changes = data.model_dump(exclude_unset=True)
    old_values = {field: getattr(user, field) for field in changes}
    assign(user, data)
    if data.is_active is False:
        end_sessions(db, user.id)
    audit.record(
        db,
        AuditAction.USER_CHANGED,
        actor_id=admin.id,
        target=f"user:{user.id}",
        old=old_values,
        new=changes,
    )
    return save(db, user)


def end_sessions(db: Session, user_id: int) -> None:
    """Завершує всі сеанси користувача."""
    db.execute(
        update(UserSession)
        .where(UserSession.user_id == user_id, UserSession.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


def change_tariff(db: Session, admin: User, code: str, data: TariffUpdate) -> Tariff:
    """Змінює умови тарифу; наявні джерела понад нове обмеження зберігаються."""
    tariff = db.get(Tariff, code)
    if tariff is None:
        raise NotFoundError
    assign(tariff, data)
    audit.record(
        db,
        AuditAction.TARIFF_CHANGED,
        actor_id=admin.id,
        target=code,
        new=data.model_dump(mode="json", exclude_unset=True),
    )
    return save(db, tariff)


def get_status(db: Session, now: datetime) -> SystemStatus:
    """Збирає показники роботи системи для адміністратора."""
    offline_minutes = calculation_settings.load(db).device_offline_minutes
    day_ago = now - timedelta(days=1)
    active_device = Device.revoked_at.is_(None)
    counts = {
        "users": select(func.count()).select_from(User),
        "blocked_users": select(func.count()).select_from(User).where(User.is_active.is_(False)),
        "sites": select(func.count()).select_from(Site),
        "devices": select(func.count()).select_from(Device).where(active_device),
        "devices_online": select(func.count())
        .select_from(Device)
        .where(active_device, Device.last_seen_at >= now - timedelta(minutes=offline_minutes)),
        "active_outages": select(func.count()).select_from(Outage).where(Outage.ended_at.is_(None)),
        "measurements_last_day": select(func.count())
        .select_from(Measurement)
        .where(Measurement.measured_at >= day_ago, Measurement.measured_at <= now),
        "events_last_day": select(func.count())
        .select_from(Event)
        .where(Event.occurred_at >= day_ago, Event.occurred_at <= now),
        "database_size_bytes": select(func.pg_database_size(func.current_database())),
    }
    copies = backups.list_backups()
    certificate = certificates.read_current(now)
    return SystemStatus(
        **{name: db.scalar(statement) for name, statement in counts.items()},
        last_backup_at=copies[0].created_at if copies else None,
        certificate_days_left=certificate.days_left if certificate else None,
    )
