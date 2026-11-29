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

    database_url: str = "postgresql+psycopg://pharmnetix:pharmnetix@127.0.0.1:5432/pharmnetix"
    database_echo: bool = False
    database_connect_timeout_s: int = 5

    redis_url: str = "redis://127.0.0.1:6379/0"

    # Auth. Defaults follow the SRS (REQ-AUTH-05, REQ-AUTH-06). PNX-026 moves the business
    # values (attempts, lockout, idle timeout) into owner-editable DB settings.
    session_cookie_name: str = "pnx_session"
    session_idle_minutes: int = 30
    session_max_hours: int = 12
    cookie_secure: bool = False  # True in staging/prod, where Caddy serves HTTPS
    login_max_attempts: int = 5
    login_lockout_minutes: int = 15

    # Invoice images (SRS 5.3: outside any web root) and the OCR engine (ADR-007).
    media_root: str = "media"
    tesseract_cmd: str | None = None

    @property
    def docs_enabled(self) -> bool:
        return self.environment != "prod"


@lru_cache
def get_settings() -> Settings:
    return Settings()
