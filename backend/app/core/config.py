from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import List

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = BACKEND_ROOT.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(str(PROJECT_ROOT / ".env"), str(BACKEND_ROOT / ".env")),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    APP_NAME: str = "Desenho Vivo AR"
    APP_ENV: str = "development"
    APP_DEBUG: bool = True
    API_V1_PREFIX: str = "/api"

    SECRET_KEY: str = "dev-only-secret-key-change-in-production-64-chars-desenho-vivo-ar"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 480
    SIGNED_URL_EXPIRE_SECONDS: int = 3600

    ADMIN_EMAIL: str = "admin@desenhovivo.edu.br"
    ADMIN_PASSWORD: str = "admin123456"

    DATABASE_URL: str = f"sqlite:///{(PROJECT_ROOT / 'storage' / 'desenhovivo_dev.sqlite3').as_posix()}"

    REDIS_URL: str = "redis://localhost:6379/0"
    CELERY_BROKER_URL: str = "redis://localhost:6379/1"
    CELERY_RESULT_BACKEND: str = "redis://localhost:6379/2"
    CELERY_TASK_ALWAYS_EAGER: bool = True

    STORAGE_BACKEND: str = "local"  # "local" | "s3"
    LOCAL_STORAGE_PATH: str = str(PROJECT_ROOT / "storage")
    PUBLIC_API_BASE_URL: str = ""

    S3_ENDPOINT_URL: str = ""
    S3_ACCESS_KEY_ID: str = ""
    S3_SECRET_ACCESS_KEY: str = ""
    S3_BUCKET_NAME: str = "desenho-vivo-ar"
    S3_REGION: str = "auto"

    MAX_IMAGE_UPLOAD_MB: int = 15
    MIN_IMAGE_WIDTH: int = 320
    MIN_IMAGE_HEIGHT: int = 320
    MAX_GLB_UPLOAD_MB: int = 50
    MAX_MINDAR_UPLOAD_MB: int = 25

    DEFAULT_DRAWING_RETENTION_DAYS: int = 90
    ALLOW_EXTERNAL_AI_PROVIDERS: bool = False

    TRIPO_API_KEY: str = ""
    TRIPO_PRIVACY_POLICY_ACCEPTED: bool = False
    MESHY_API_KEY: str = ""
    MESHY_PRIVACY_POLICY_ACCEPTED: bool = False

    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:8080,http://127.0.0.1:5173"

    @property
    def cors_origins_list(self) -> List[str]:
        if not self.CORS_ORIGINS:
            return ["*"]
        return [origin.strip() for origin in self.CORS_ORIGINS.split(",") if origin.strip()]

    @field_validator("STORAGE_BACKEND")
    @classmethod
    def validate_storage_backend(cls, value: str) -> str:
        normalized = value.strip().lower()
        if normalized not in {"local", "s3"}:
            raise ValueError("STORAGE_BACKEND deve ser 'local' ou 's3'")
        return normalized


@lru_cache
def get_settings() -> Settings:
    return Settings()
