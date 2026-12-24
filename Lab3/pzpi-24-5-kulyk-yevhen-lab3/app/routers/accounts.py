"""Маршрути автентифікації та профілю користувача."""

from typing import Any

from fastapi import APIRouter, status

from app.dependencies import CurrentSession, CurrentUser, Database
from app.models import User
from app.schemas.account import (
    AccountDeletion,
    LoginRequest,
    PasswordChange,
    RefreshRequest,
    TokenPair,
    UserCreate,
    UserRead,
    UserUpdate,
)
from app.services import accounts, exports
from app.services.common import update

auth_router = APIRouter(prefix="/auth", tags=["Автентифікація"])
user_router = APIRouter(prefix="/users/me", tags=["Профіль користувача"])


@auth_router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="Зареєструвати користувача",
)
def register(data: UserCreate, db: Database) -> User:
    return accounts.register(db, data)


@auth_router.post("/login", summary="Увійти до системи")
def login(data: LoginRequest, db: Database) -> TokenPair:
    return accounts.login(db, data)


@auth_router.post("/refresh", summary="Оновити маркери")
def refresh(data: RefreshRequest, db: Database) -> TokenPair:
    return accounts.refresh(db, data.refresh_token)


@auth_router.post(
    "/logout", status_code=status.HTTP_204_NO_CONTENT, summary="Завершити поточний сеанс"
)
def logout(session: CurrentSession, db: Database) -> None:
    accounts.logout(db, session)


@user_router.get("", response_model=UserRead, summary="Отримати власний профіль")
def read_me(user: CurrentUser) -> User:
    return user


@user_router.patch("", response_model=UserRead, summary="Змінити власний профіль")
def update_me(data: UserUpdate, user: CurrentUser, db: Database) -> User:
    return update(db, user, data)


@user_router.post("/password", status_code=status.HTTP_204_NO_CONTENT, summary="Змінити пароль")
def change_password(data: PasswordChange, session: CurrentSession, db: Database) -> None:
    accounts.change_password(db, session, data)


@user_router.get("/export", summary="Отримати копію персональних даних")
def export_me(user: CurrentUser, db: Database) -> dict[str, Any]:
    return exports.export_personal_data(db, user)


@user_router.post(
    "/deletion",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Вилучити обліковий запис і персональні дані",
)
def delete_me(data: AccountDeletion, user: CurrentUser, db: Database) -> None:
    accounts.delete_account(db, user, data.password)
