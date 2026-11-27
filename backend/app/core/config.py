"""Application settings, read from environment variables prefixed with PNX_ (or a .env file).

Business rules that the owner can change at runtime (thresholds, limits, labels) do NOT live here:
they belong in the database-backed settings module (REQ-ADM-02). This file holds only
deployment configuration.
"""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="PNX_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "PharmNetix"
    version: str = "0.1.0"
    environment: Literal["dev", "test", "staging", "prod"] = "dev"
    log_level: str = "INFO"

    api_prefix: str = "/api/v1"
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:5174"]

    database_url: str = "postgresql+psycopg://pharmnetix:pharmnetix@localhost:5432/pharmnetix"
    database_echo: bool = False
    database_connect_timeout_s: int = 5

    redis_url: str = "redis://localhost:6379/0"

    @property
    def docs_enabled(self) -> bool:
        return self.environment != "prod"


@lru_cache
def get_settings() -> Settings:
    return Settings()
