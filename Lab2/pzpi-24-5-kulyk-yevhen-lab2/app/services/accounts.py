"""Облікові записи та сеанси автентифікації."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session, joinedload

from app import security
from app.config import get_settings
from app.errors import UnauthorizedError
from app.models import User, UserSession
from app.schemas.account import LoginRequest, PasswordChange, TokenPair, UserCreate
from app.services.common import save


def _is_usable(session: UserSession | None) -> bool:
    return (
        session is not None
        and session.revoked_at is None
        and session.expires_at > datetime.now(UTC)
        and session.user.is_active
    )


def _issue_tokens(db: Session, session: UserSession) -> TokenPair:
    """Записує геш нового маркера оновлення й повертає пару маркерів."""
    refresh_token = security.generate_secret()
    lifetime = timedelta(days=get_settings().refresh_token_days)
    session.token_hash = security.hash_secret(refresh_token)
    session.expires_at = datetime.now(UTC) + lifetime
    save(db, session)
    return TokenPair(
        access_token=security.create_access_token(session.id), refresh_token=refresh_token
    )


def register(db: Session, data: UserCreate) -> User:
    """Створює обліковий запис; повтор адреси відхиляє обмеження БД."""
    fields = data.model_dump(exclude={"password"})
    return save(db, User(**fields, password_hash=security.hash_password(data.password)))


def login(db: Session, data: LoginRequest) -> TokenPair:
    """Перевіряє облікові дані й починає новий сеанс."""
    user = db.scalar(select(User).where(User.email == data.email))
    is_valid = security.verify_password(data.password, user.password_hash if user else None)
    if not is_valid or not user.is_active:
        raise UnauthorizedError("invalid_credentials")
    return _issue_tokens(db, UserSession(user=user))


def refresh(db: Session, refresh_token: str) -> TokenPair:
    """Замінює маркер оновлення; попередній одразу стає недійсним."""
    statement = (
        select(UserSession)
        .where(UserSession.token_hash == security.hash_secret(refresh_token))
        .with_for_update()
    )
    session = db.scalar(statement)
    if not _is_usable(session):
        raise UnauthorizedError("invalid_refresh_token")
    return _issue_tokens(db, session)


def get_active_session(db: Session, access_token: str) -> UserSession:
    """Знаходить чинний сеанс за маркером доступу."""
    session_id = security.read_access_token(access_token)
    session = None
    if session_id is not None:
        session = db.get(UserSession, session_id, options=[joinedload(UserSession.user)])
    if not _is_usable(session):
        raise UnauthorizedError("not_authenticated")
    return session


def logout(db: Session, session: UserSession) -> None:
    """Завершує поточний сеанс."""
    session.revoked_at = datetime.now(UTC)
    db.commit()


def change_password(db: Session, session: UserSession, data: PasswordChange) -> None:
    """Змінює пароль і завершує всі інші сеанси користувача."""
    user = session.user
    if not security.verify_password(data.current_password, user.password_hash):
        raise UnauthorizedError("invalid_credentials")
    user.password_hash = security.hash_password(data.new_password)
    db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user.id,
            UserSession.id != session.id,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=datetime.now(UTC))
    )
    db.commit()
