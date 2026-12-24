"""Вимірювальні пристрої та їхні ключі."""

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import security
from app.errors import ConflictError, UnauthorizedError
from app.models import AuditAction, Device, PowerSource, User
from app.schemas.equipment import DeviceCreate, DeviceRead, DeviceRegistered
from app.services import audit
from app.services.common import save


def register_device(db: Session, source: PowerSource, data: DeviceCreate) -> DeviceRegistered:
    """Створює пристрій і один раз повертає його ключ у відкритому вигляді."""
    device_key = security.generate_secret()
    device = Device(
        source_id=source.id, key_hash=security.hash_secret(device_key), **data.model_dump()
    )
    saved = DeviceRead.model_validate(save(db, device))
    return DeviceRegistered(**saved.model_dump(), device_key=device_key)


def revoke_device(db: Session, user: User, device: Device) -> Device:
    """Відкликає ключ; виміряні пристроєм дані зберігаються."""
    if device.revoked_at is not None:
        raise ConflictError("device_revoked")
    device.revoked_at = datetime.now(UTC)
    audit.record(db, AuditAction.DEVICE_REVOKED, actor_id=user.id, target=f"device:{device.id}")
    return save(db, device)


def authenticate_device(db: Session, serial_number: str, device_key: str) -> Device:
    """Перевіряє ключ і блокує рядок пристрою до кінця транзакції.

    Блокування впорядковує одночасні пакети одного пристрою, тому агрегати
    не перезаписуються застарілими значеннями.
    """
    statement = select(Device).where(Device.serial_number == serial_number).with_for_update()
    device = db.scalar(statement)
    if (
        device is None
        or device.revoked_at is not None
        or not security.verify_secret(device_key, device.key_hash)
    ):
        raise UnauthorizedError("invalid_device_key")
    return device
