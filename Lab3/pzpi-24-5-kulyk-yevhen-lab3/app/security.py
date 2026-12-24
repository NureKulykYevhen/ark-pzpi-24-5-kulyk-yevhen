"""Гешування паролів, маркери доступу та ключі пристроїв."""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

from app.config import get_settings

ALGORITHM = "HS256"
_hasher = PasswordHasher()
# Геш для перевірки невідомих адрес: час відповіді не видає наявність запису.
_DUMMY_HASH = _hasher.hash(secrets.token_urlsafe())


def hash_password(password: str) -> str:
    """Обчислює геш Argon2id із випадковою сіллю."""
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    """Перевіряє пароль; за відсутності запису виконує таку саму роботу."""
    try:
        _hasher.verify(password_hash or _DUMMY_HASH, password)
    except VerificationError:
        return False
    return password_hash is not None


def generate_secret() -> str:
    """Створює випадковий маркер або ключ із 256 біт ентропії."""
    return secrets.token_urlsafe(32)


def hash_secret(secret: str) -> str:
    """Обчислює SHA-256; для випадкових ключів повільний геш не потрібен."""
    return hashlib.sha256(secret.encode()).hexdigest()


def verify_secret(secret: str, secret_hash: str) -> bool:
    """Порівнює геші за сталий час."""
    return hmac.compare_digest(hash_secret(secret), secret_hash)


def create_access_token(session_id: int) -> str:
    """Підписує короткочасний маркер доступу, пов'язаний із сеансом."""
    settings = get_settings()
    expires_at = datetime.now(UTC) + timedelta(minutes=settings.access_token_minutes)
    payload = {"sid": session_id, "exp": expires_at}
    return jwt.encode(payload, settings.secret_key, algorithm=ALGORITHM)


def read_access_token(token: str) -> int | None:
    """Повертає ідентифікатор сеансу або None, якщо маркер недійсний."""
    try:
        payload = jwt.decode(
            token,
            get_settings().secret_key,
            algorithms=[ALGORITHM],
            options={"require": ["exp", "sid"]},
        )
    except jwt.InvalidTokenError:
        return None
    return payload["sid"]
