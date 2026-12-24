"""Налаштування застосунку, які зчитуються зі змінних середовища."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Параметри запуску серверної частини."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    secret_key: str = Field(min_length=32)
    access_token_minutes: int = Field(default=15, gt=0)
    refresh_token_days: int = Field(default=30, gt=0)

    # Адреса, сумісна з протоколом Chat Completions; без ключа діє шаблон.
    llm_api_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_s: float = Field(default=30, gt=0)

    scheduler_enabled: bool = True
    backup_dir: Path = Path("data/backups")
    backup_interval_hours: int = Field(default=24, gt=0)
    backup_keep: int = Field(default=7, gt=0)
    certificate_dir: Path = Path("data/certificates")


@lru_cache
def get_settings() -> Settings:
    """Повертає єдиний екземпляр налаштувань."""
    return Settings()
