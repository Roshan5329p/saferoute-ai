"""Application settings loaded from environment variables and backend/.env."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict

BACKEND_DIR = Path(__file__).resolve().parent.parent
ENV_FILE = BACKEND_DIR / ".env"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(ENV_FILE) if ENV_FILE.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "SafeRoute AI Backend"
    APP_VERSION: str = "0.1.0"
    ENVIRONMENT: str = "development"

    MONGODB_URI: str = ""
    MONGODB_DB_NAME: str = "saferoute_ai"

    JWT_SECRET_KEY: str = "CHANGE_ME_DEV_ONLY_REPLACE_IN_ENV"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 1440

    ORS_API_KEY: str = ""
    ALLOWED_ORIGINS: str = "http://localhost:3000,http://localhost:8081,http://127.0.0.1:3000"

    ADMIN_BOOTSTRAP_EMAIL: str = "admin@saferoute.ai"
    ADMIN_BOOTSTRAP_SECRET: str = ""

    @property
    def cors_origins(self) -> List[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
