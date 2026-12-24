"""Об'єкти та доступ користувачів до них."""

from sqlalchemy import Select, func, select
from sqlalchemy.orm import Session, joinedload

from app.errors import ConflictError, NotFoundError
from app.models import Site, SiteMember, SiteRole, User
from app.schemas.site import MemberRead, MemberWrite, SiteCreate
from app.services.common import check_site_access, delete, order_by_name, save


def _to_read(member: SiteMember) -> MemberRead:
    return MemberRead(
        user_id=member.user_id,
        email=member.user.email,
        full_name=member.user.full_name,
        role=member.role,
    )


def _lock_site(db: Session, site_id: int) -> None:
    """Блокує об'єкт, щоб одночасні запити не вилучили всіх власників."""
    db.execute(select(Site.id).where(Site.id == site_id).with_for_update())


def _check_owner_remains(db: Session, site_id: int, excluded_user_id: int) -> None:
    statement = select(func.count()).where(
        SiteMember.site_id == site_id,
        SiteMember.role == SiteRole.OWNER,
        SiteMember.user_id != excluded_user_id,
    )
    if db.scalar(statement) == 0:
        raise ConflictError("last_owner")


def get_site(db: Session, user: User, site_id: int, *, write: bool = False) -> Site:
    """Повертає об'єкт, доступний користувачеві."""
    check_site_access(db, user, site_id, write=write)
    return db.get(Site, site_id)


def list_statement(user: User) -> Select[tuple[Site]]:
    """Формує запит на список об'єктів користувача."""
    return (
        select(Site)
        .join(SiteMember, SiteMember.site_id == Site.id)
        .where(SiteMember.user_id == user.id)
        .order_by(order_by_name(Site.name, user), Site.id)
    )


def create_site(db: Session, user: User, data: SiteCreate) -> Site:
    """В одній транзакції створює об'єкт і призначає його власника."""
    site = Site(**data.model_dump())
    db.add(site)
    db.flush()
    db.add(SiteMember(site_id=site.id, user_id=user.id, role=SiteRole.OWNER))
    return save(db, site)


def list_members(db: Session, user: User, site_id: int) -> list[MemberRead]:
    """Повертає користувачів, які мають доступ до об'єкта."""
    check_site_access(db, user, site_id)
    statement = (
        select(SiteMember)
        .options(joinedload(SiteMember.user))
        .where(SiteMember.site_id == site_id)
        .order_by(SiteMember.created_at, SiteMember.user_id)
    )
    return [_to_read(member) for member in db.scalars(statement)]


def set_member(db: Session, user: User, site_id: int, data: MemberWrite) -> MemberRead:
    """Надає доступ або змінює роль наявного учасника."""
    check_site_access(db, user, site_id, write=True)
    target = db.scalar(select(User).where(User.email == data.email))
    if target is None:
        raise NotFoundError("user_not_found")
    _lock_site(db, site_id)
    if data.role is not SiteRole.OWNER:
        _check_owner_remains(db, site_id, target.id)
    member = db.get(SiteMember, (site_id, target.id))
    if member is None:
        member = SiteMember(site_id=site_id, user_id=target.id)
    member.role = data.role
    return _to_read(save(db, member))


def remove_member(db: Session, user: User, site_id: int, member_id: int) -> None:
    """Відкликає доступ; останнього власника вилучити не можна."""
    check_site_access(db, user, site_id, write=True)
    _lock_site(db, site_id)
    member = db.get(SiteMember, (site_id, member_id))
    if member is None:
        raise NotFoundError
    _check_owner_remains(db, site_id, member_id)
    delete(db, member)
