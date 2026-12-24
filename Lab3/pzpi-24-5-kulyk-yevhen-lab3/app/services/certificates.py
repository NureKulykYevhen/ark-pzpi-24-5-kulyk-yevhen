"""Сертифікат TLS, який використовує вебсервер Nginx."""

import os
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from sqlalchemy.orm import Session

from app.config import get_settings
from app.errors import UnprocessableError
from app.models import AuditAction
from app.services import audit

CERTIFICATE_FILE = "server.crt"
KEY_FILE = "server.key"
EXPIRY_WARNING_DAYS = 30
SELF_SIGNED_DAYS = 90


@dataclass(frozen=True)
class CertificateInfo:
    """Відомості про чинний сертифікат."""

    subject: str
    issuer: str
    serial_number: str
    valid_from: datetime
    valid_to: datetime
    days_left: int
    needs_renewal: bool


def _describe(certificate: x509.Certificate, now: datetime) -> CertificateInfo:
    days_left = (certificate.not_valid_after_utc - now).days
    return CertificateInfo(
        subject=certificate.subject.rfc4514_string(),
        issuer=certificate.issuer.rfc4514_string(),
        serial_number=f"{certificate.serial_number:x}",
        valid_from=certificate.not_valid_before_utc,
        valid_to=certificate.not_valid_after_utc,
        days_left=days_left,
        needs_renewal=days_left < EXPIRY_WARNING_DAYS,
    )


def read_current(now: datetime) -> CertificateInfo | None:
    """Повертає відомості про сертифікат або None, якщо його не встановлено."""
    path = get_settings().certificate_dir / CERTIFICATE_FILE
    if not path.is_file():
        return None
    return _describe(x509.load_pem_x509_certificates(path.read_bytes())[0], now)


def _write(path: Path, content: bytes, mode: int) -> None:
    """Записує файл поруч і замінює ним попередній, щоб не лишити його неповним."""
    temporary = path.with_suffix(".tmp")
    temporary.unlink(missing_ok=True)
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(descriptor, "wb") as file:
        file.write(content)
    temporary.replace(path)


def _install(certificate_pem: bytes, key_pem: bytes) -> None:
    directory = get_settings().certificate_dir
    directory.mkdir(parents=True, exist_ok=True)
    _write(directory / KEY_FILE, key_pem, 0o600)
    _write(directory / CERTIFICATE_FILE, certificate_pem, 0o644)


def replace_certificate(
    db: Session, actor_id: int, certificate_pem: str, key_pem: str, now: datetime
) -> CertificateInfo:
    """Перевіряє пару «сертифікат – ключ» і встановлює її."""
    try:
        certificate = x509.load_pem_x509_certificates(certificate_pem.encode())[0]
        key = serialization.load_pem_private_key(key_pem.encode(), password=None)
    except (ValueError, TypeError) as error:
        raise UnprocessableError("invalid_certificate") from error
    is_pair = certificate.public_key() == key.public_key()
    is_current = certificate.not_valid_before_utc <= now < certificate.not_valid_after_utc
    if not is_pair or not is_current:
        raise UnprocessableError("invalid_certificate")
    _install(certificate_pem.encode(), key_pem.encode())
    info = _describe(certificate, now)
    audit.record(
        db,
        AuditAction.CERTIFICATE_REPLACED,
        actor_id=actor_id,
        target=info.serial_number,
        valid_to=info.valid_to.isoformat(),
    )
    db.commit()
    return info


def generate_self_signed(host: str) -> tuple[bytes, bytes]:
    """Створює самопідписаний сертифікат для локальної перевірки."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host)])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=SELF_SIGNED_DAYS))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False)
        .sign(key, hashes.SHA256())
    )
    key_pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    return certificate.public_bytes(serialization.Encoding.PEM), key_pem


def ensure_certificate(host: str) -> bool:
    """Під час першого запуску створює сертифікат, без якого Nginx не працює."""
    if read_current(datetime.now(UTC)) is not None:
        return False
    _install(*generate_self_signed(host))
    return True
