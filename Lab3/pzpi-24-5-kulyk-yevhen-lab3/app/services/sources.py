"""Джерела живлення та обмеження тарифу."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import ConflictError
from app.models import PowerSource, SiteMember, SiteRole, User
from app.schemas.equipment import SourceCreate
from app.services.common import save


def create_source(db: Session, user: User, site_id: int, data: SourceCreate) -> PowerSource:
    """Додає джерело, якщо це дозволяє тариф власника.

    Рядок користувача блокується, щоб одночасні запити не обійшли обмеження.
    """
    db.execute(select(User.id).where(User.id == user.id).with_for_update())
    statement = (
        select(func.count())
        .select_from(PowerSource)
        .join(SiteMember, SiteMember.site_id == PowerSource.site_id)
        .where(SiteMember.user_id == user.id, SiteMember.role == SiteRole.OWNER)
    )
    if db.scalar(statement) >= user.tariff.max_sources:
        raise ConflictError("source_limit_reached")
    return save(db, PowerSource(site_id=site_id, **data.model_dump()))
