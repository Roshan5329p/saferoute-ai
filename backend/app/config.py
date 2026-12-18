"""Application settings loaded from environment variables and backend/.env.

All operational thresholds and geospatial parameters are centralized here with
explicit physical units and validation bounds.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import Field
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
    APP_VERSION: str = "0.2.0"
    ENVIRONMENT: str = "development"

    MONGODB_URI: str = ""
    MONGODB_DB_NAME: str = "saferoute_ai"

    JWT_SECRET_KEY: str = "CHANGE_ME_DEV_ONLY_REPLACE_IN_ENV"
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = Field(default=1440, ge=5, le=43200)

    ORS_API_KEY: str = ""
    ALLOWED_ORIGINS: str = (
        "http://localhost:3000,http://localhost:8081,http://127.0.0.1:3000,https://saferoute-ai-cum.pages.dev"
    )
    ALLOWED_ORIGIN_REGEX: str = r"^https://([a-z0-9-]+\.)?saferoute-ai-cum\.pages\.dev$"

    ADMIN_BOOTSTRAP_SECRET: str = ""

    # Hazard reporting & freshness parameters
    DUPLICATE_RADIUS_M: float = Field(default=75.0, ge=10.0, le=500.0)
    DUPLICATE_WINDOW_HOURS: int = Field(default=48, ge=1, le=720)
    DEFAULT_REPORT_FRESHNESS_DAYS: int = Field(default=14, ge=1, le=90)
    STALE_REPORT_AGE_DAYS: int = Field(default=7, ge=1, le=90)

    # Geospatial corridor & map-matching parameters (all physical units in metres/degrees)
    MAP_MATCH_MAX_CORRIDOR_M: float = Field(default=35.0, ge=5.0, le=150.0)
    MAP_MATCH_MAX_HEADING_DIFF_DEG: float = Field(default=45.0, ge=5.0, le=90.0)
    MAP_MATCH_AMBIGUOUS_MARGIN: float = Field(default=0.15, ge=0.0, le=1.0)
    HAZARD_CORRIDOR_M: float = Field(default=120.0, ge=10.0, le=500.0)
    ROUTE_SLICE_MAX_LENGTH_M: float = Field(default=400.0, ge=50.0, le=2000.0)
    OSM_CHUNK_MAX_LENGTH_M: float = Field(default=500.0, ge=50.0, le=2000.0)
    BBOX_PAD_M: float = Field(default=550.0, ge=50.0, le=5000.0)

    # Navigation alerting parameters
    ALERT_COOLDOWN_SECONDS: int = Field(default=90, ge=5, le=1800)
    ALERT_MIN_LOOKAHEAD_M: float = Field(default=250.0, ge=50.0, le=1000.0)
    ALERT_MAX_LOOKAHEAD_M: float = Field(default=700.0, ge=100.0, le=3000.0)
    ALERT_HEADING_TOLERANCE_DEG: float = Field(default=45.0, ge=10.0, le=90.0)
    ALERT_ROUTE_CORRIDOR_M: float = Field(default=60.0, ge=10.0, le=300.0)

    # Route heuristic scoring parameters (relative heuristic score, NOT crash probability)
    ROUTE_WEIGHT_AVG: float = Field(default=0.55, ge=0.0, le=1.0)
    ROUTE_WEIGHT_MAX: float = Field(default=0.30, ge=0.0, le=1.0)
    ROUTE_WEIGHT_HIGH_COUNT: float = Field(default=18.0, ge=0.0, le=100.0)
    ROUTE_WEIGHT_HIGH_FRAC: float = Field(default=25.0, ge=0.0, le=100.0)
    ROUTE_MIN_COVERAGE_PCT: float = Field(default=35.0, ge=0.0, le=100.0)
    ROUTE_HIGH_SCORE_THRESHOLD: float = Field(default=62.0, ge=10.0, le=100.0)
    ROUTE_MEDIUM_SCORE_THRESHOLD: float = Field(default=36.0, ge=5.0, le=100.0)

    # ML Safety Gate (P0.5): off by default until calibration & temporal holdout pass fitness gate
    ML_SAFETY_SCORING_ENABLED: bool = Field(default=False)

    # API Security & Rate Limiting
    RATE_LIMIT_ENABLED: bool = Field(default=True)
    MAX_REQUEST_BODY_BYTES: int = Field(default=1048576, ge=4096, le=10485760)
    EXTERNAL_HTTP_TIMEOUT_S: float = Field(default=8.0, ge=1.0, le=30.0)
    EXTERNAL_HTTP_MAX_RETRIES: int = Field(default=2, ge=0, le=5)
    EXTERNAL_HTTP_CONCURRENCY: int = Field(default=6, ge=1, le=32)

    @property
    def cors_origins(self) -> List[str]:
        return [o.strip() for o in self.ALLOWED_ORIGINS.split(",") if o.strip()]

    def validate_production_security(self) -> None:
        """Fail fast at startup if ENVIRONMENT=production uses unsafe defaults."""
        if self.ENVIRONMENT.strip().lower() != "production":
            return
        if self.JWT_SECRET_KEY == "CHANGE_ME_DEV_ONLY_REPLACE_IN_ENV" or len(self.JWT_SECRET_KEY) < 32:
            raise RuntimeError(
                "Unsafe JWT_SECRET_KEY in production: must not use dev default and must be >= 32 characters."
            )
        if not self.MONGODB_URI.strip():
            raise RuntimeError("MONGODB_URI must be configured in production.")
        if "*" in self.cors_origins:
            raise RuntimeError("Wildcard '*' in ALLOWED_ORIGINS is not permitted when allow_credentials=True.")


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
