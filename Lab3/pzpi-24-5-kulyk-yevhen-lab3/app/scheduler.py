"""Фонові завдання: контроль зв'язку з пристроями та резервні копії."""

import asyncio
import logging
from datetime import UTC, datetime

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_engine
from app.services import backups, monitoring

logger = logging.getLogger(__name__)

INTERVAL_S = 60
# Довільне число, спільне для всіх екземплярів застосунку.
LOCK_KEY = 7_203_001


def run_due_jobs() -> None:
    """Виконує завдання, якщо їх зараз не виконує інший екземпляр."""
    engine = get_engine()
    with engine.connect() as lock_connection:
        if not lock_connection.scalar(select(func.pg_try_advisory_xact_lock(LOCK_KEY))):
            return
        now = datetime.now(UTC)
        with Session(engine) as db:
            monitoring.find_offline_devices(db, now)
            if backups.is_backup_due(now):
                backups.create_backup(db, actor_id=None)


async def run_forever() -> None:
    """Запускає завдання щохвилини; помилка не зупиняє наступних запусків."""
    while True:
        try:
            await asyncio.to_thread(run_due_jobs)
        except Exception:
            logger.exception("Scheduled jobs failed")
        await asyncio.sleep(INTERVAL_S)
