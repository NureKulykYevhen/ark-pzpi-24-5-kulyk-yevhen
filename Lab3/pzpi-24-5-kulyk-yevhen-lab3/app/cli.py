"""Команди, доступні лише з боку сервера."""

import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_engine
from app.models import AuditAction, SystemRole, User
from app.services import audit, certificates


def set_role(email: str, role: SystemRole) -> str:
    """Призначає роль; так створюється перший адміністратор."""
    with Session(get_engine()) as db:
        user = db.scalar(select(User).where(User.email == email.lower()))
        if user is None:
            return "Користувача не знайдено"
        audit.record(
            db,
            AuditAction.USER_CHANGED,
            actor_id=None,
            target=f"user:{user.id}",
            old={"system_role": user.system_role},
            new={"system_role": role},
        )
        user.system_role = role
        db.commit()
    return f"Роль {role} призначено"


def ensure_certificate(host: str) -> str:
    """Створює сертифікат для локальної перевірки, якщо його ще немає."""
    is_created = certificates.ensure_certificate(host)
    return "Створено самопідписаний сертифікат" if is_created else "Сертифікат уже встановлено"


def main() -> None:
    """Розбирає аргументи й виконує вибрану команду."""
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    role_parser = commands.add_parser("set-role", help="призначити системну роль")
    role_parser.add_argument("email")
    role_parser.add_argument("role", type=SystemRole, choices=list(SystemRole))
    certificate_parser = commands.add_parser("ensure-certificate", help="створити сертифікат")
    certificate_parser.add_argument("host")
    arguments = parser.parse_args()
    if arguments.command == "set-role":
        print(set_role(arguments.email, arguments.role))
    else:
        print(ensure_certificate(arguments.host))


if __name__ == "__main__":
    main()
