"""Налаштування застосунку, які зчитуються зі змінних середовища."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Параметри запуску серверної частини."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str
    secret_key: str = Field(min_length=32)
    access_token_minutes: int = Field(default=15, gt=0)
    refresh_token_days: int = Field(default=30, gt=0)


@lru_cache
def get_settings() -> Settings:
    """Повертає єдиний екземпляр налаштувань."""
    return Settings()
