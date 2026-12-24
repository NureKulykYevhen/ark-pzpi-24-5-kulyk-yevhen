"""Профілі навантаження."""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import UnprocessableError
from app.models import Appliance, LoadProfile, LoadProfileItem
from app.schemas.load import ProfileCreate, ProfileItemWrite, ProfileUpdate
from app.services.common import save


def _build_items(db: Session, site_id: int, items: list[ProfileItemWrite]) -> list[LoadProfileItem]:
    """Перевіряє, що всі прилади належать тому самому об'єкту."""
    appliance_ids = {item.appliance_id for item in items}
    statement = select(func.count()).where(
        Appliance.id.in_(appliance_ids), Appliance.site_id == site_id
    )
    if db.scalar(statement) != len(appliance_ids):
        raise UnprocessableError("invalid_reference")
    return [LoadProfileItem(**item.model_dump()) for item in items]


def create_profile(db: Session, site_id: int, data: ProfileCreate) -> LoadProfile:
    """Створює профіль разом з його елементами."""
    items = _build_items(db, site_id, data.items)
    return save(db, LoadProfile(site_id=site_id, name=data.name, items=items))


def update_profile(db: Session, profile: LoadProfile, data: ProfileUpdate) -> LoadProfile:
    """Змінює назву та за потреби повністю замінює елементи профілю."""
    if data.items is not None:
        profile.items = _build_items(db, profile.site_id, data.items)
    if data.name is not None:
        profile.name = data.name
    return save(db, profile)
