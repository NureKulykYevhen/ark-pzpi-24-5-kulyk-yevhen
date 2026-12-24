"""Резервні копії бази даних засобами pg_dump, pg_restore і psql."""

import logging
import os
import re
import subprocess
import tempfile
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_engine
from app.errors import ConflictError, NotFoundError, ServiceError
from app.models import AuditAction, AuditRecord, Base
from app.services import audit

logger = logging.getLogger(__name__)

# Назва містить час і версію структури БД, з якою сумісна копія.
NAME_PATTERN = re.compile(r"reservewatch-(\d{8}T\d{12}Z)-(\w+)\.dump")
TIME_FORMAT = "%Y%m%dT%H%M%S%fZ"
COMMAND_TIMEOUT_S = 3600
# Відновлення не чекає нескінченно на таблиці, зайняті іншими запитами.
LOCK_TIMEOUT = "-c lock_timeout=30s"


@dataclass(frozen=True)
class Backup:
    """Файл резервної копії."""

    name: str
    created_at: datetime
    schema_version: str
    size_bytes: int


def _describe(path: Path) -> Backup:
    created_at, schema_version = NAME_PATTERN.fullmatch(path.name).groups()
    return Backup(
        name=path.name,
        created_at=datetime.strptime(created_at, TIME_FORMAT).replace(tzinfo=UTC),
        schema_version=schema_version,
        size_bytes=path.stat().st_size,
    )


def list_backups() -> list[Backup]:
    """Повертає копії від новіших до давніших."""
    paths = get_settings().backup_dir.glob("*.dump")
    copies = [_describe(path) for path in paths if NAME_PATTERN.fullmatch(path.name)]
    return sorted(copies, key=lambda copy: copy.created_at, reverse=True)


def get_path(name: str) -> Path:
    """Перевіряє назву, щоб запит не вийшов за межі каталогу копій."""
    path = get_settings().backup_dir / name
    if not NAME_PATTERN.fullmatch(name) or not path.is_file():
        raise NotFoundError
    return path


def _run(program: str, *arguments: str) -> None:
    """Запускає утиліту PostgreSQL; пароль передається через середовище."""
    url = get_engine().url
    environment = {
        **os.environ,
        "PGHOST": url.host or "localhost",
        "PGPORT": str(url.port or 5432),
        "PGUSER": url.username or "",
        "PGPASSWORD": url.password or "",
        "PGOPTIONS": LOCK_TIMEOUT,
    }
    try:
        subprocess.run(
            [program, *arguments],
            env=environment,
            check=True,
            capture_output=True,
            timeout=COMMAND_TIMEOUT_S,
        )
    except (OSError, subprocess.SubprocessError) as error:
        logger.error("%s failed: %s", program, getattr(error, "stderr", None) or error)
        raise ServiceError("backup_failed") from error


def _get_schema_version(db: Session) -> str:
    return db.scalar(text("SELECT version_num FROM alembic_version"))


def create_backup(db: Session, actor_id: int | None) -> Backup:
    """Створює узгоджену копію й вилучає найдавніші понад дозволену кількість.

    Журнал дій не копіюється, щоб відновлення його не змінило. Сеанси
    користувачів теж не зберігаються: після відновлення потрібен новий вхід.
    """
    settings = get_settings()
    settings.backup_dir.mkdir(parents=True, exist_ok=True)
    created_at = datetime.now(UTC).strftime(TIME_FORMAT)
    path = settings.backup_dir / f"reservewatch-{created_at}-{_get_schema_version(db)}.dump"
    unfinished = path.with_suffix(".tmp")
    try:
        _run(
            "pg_dump",
            "--format=custom",
            "--exclude-table=audit_log",
            "--exclude-table-data=user_sessions",
            f"--file={unfinished}",
            f"--dbname={get_engine().url.database}",
        )
        unfinished.replace(path)
    finally:
        unfinished.unlink(missing_ok=True)
    audit.record(db, AuditAction.BACKUP_CREATED, actor_id=actor_id, target=path.name)
    db.commit()
    for outdated in list_backups()[settings.backup_keep :]:
        (settings.backup_dir / outdated.name).unlink(missing_ok=True)
    return _describe(path)


def _drop_statement() -> str:
    """Формує вилучення всіх таблиць, крім журналу дій."""
    names = [name for name in Base.metadata.tables if name != AuditRecord.__tablename__]
    return f"DROP TABLE {', '.join(names)}, alembic_version CASCADE"


def restore_backup(db: Session, actor_id: int, name: str) -> Backup:
    """Відновлює базу однією транзакцією; у разі помилки дані не змінюються.

    Копія спершу розгортається у сценарій SQL: pg_restore --clean не вміє
    вилучати секціоновані таблиці. Пошкоджений файл виявляється до змін у базі.
    """
    path = get_path(name)
    backup = _describe(path)
    if backup.schema_version != _get_schema_version(db):
        raise ConflictError("backup_incompatible")
    # Відкрита транзакція запиту заблокувала б таблиці для pg_restore.
    db.commit()
    with tempfile.TemporaryDirectory() as directory:
        script = Path(directory) / "restore.sql"
        _run("pg_restore", "--no-owner", f"--file={script}", str(path))
        _run(
            "psql",
            "--no-psqlrc",
            "--quiet",
            "--single-transaction",
            "--set=ON_ERROR_STOP=1",
            f"--command={_drop_statement()}",
            f"--file={script}",
            f"--dbname={get_engine().url.database}",
        )
    # Старі з'єднання пам'ятають плани запитів до вилучених таблиць.
    get_engine().dispose()
    audit.record(db, AuditAction.BACKUP_RESTORED, actor_id=actor_id, target=name)
    db.commit()
    return backup


def is_backup_due(now: datetime) -> bool:
    """Визначає, чи минув інтервал від останньої копії."""
    copies = list_backups()
    if not copies:
        return True
    age_hours = (now - copies[0].created_at).total_seconds() / 3600
    return age_hours >= get_settings().backup_interval_hours
