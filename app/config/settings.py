"""Centralized application settings using pydantic-settings."""

from functools import lru_cache

from pydantic import computed_field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.config.constants import DEFAULT_APP_NAME, DEFAULT_DB_PORT, DEFAULT_LOG_LEVEL
from app.config.environment import AppEnv


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # Application identity
    APP_NAME: str = DEFAULT_APP_NAME
    APP_VERSION: str = "0.1.0"
    APP_ENV: AppEnv = AppEnv.LOCAL
    DEBUG: bool = False

    # Database
    DATABASE_URL: str | None = None
    DATABASE_URL_UNPOOLED: str | None = None
    DB_HOST: str = "localhost"
    DB_PORT: int = DEFAULT_DB_PORT
    DB_NAME: str = "jd_parser"
    DB_USER: str = "postgres"
    DB_PASSWORD: str = "postgres"

    # API Keys & AI Provider
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.5-flash-lite"

    # Authentication (JWT)
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_ISSUER: str = ""
    JWT_AUDIENCE: str = ""
    ALLOW_DEV_AUTH_BYPASS: bool = False

    # Logging
    LOG_LEVEL: str = DEFAULT_LOG_LEVEL
    JSON_LOGS: bool = False

    # CORS
    ALLOWED_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # ---------------------------------------------------------------------------
    # Computed / convenience properties
    # ---------------------------------------------------------------------------

    @staticmethod
    def _normalize_asyncpg_url(raw_url: str) -> str:
        url = raw_url.strip()
        if url.startswith("postgres://"):
            url = "postgresql+asyncpg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+asyncpg://" + url[len("postgresql://") :]
        elif url.startswith("postgresql+psycopg://"):
            url = "postgresql+asyncpg://" + url[len("postgresql+psycopg://") :]
        url = url.replace("sslmode=require", "ssl=require")
        url = (
            url.replace("&channel_binding=require", "")
            .replace("?channel_binding=require&", "?")
            .replace("?channel_binding=require", "")
        )
        return url

    @staticmethod
    def _normalize_psycopg_url(raw_url: str) -> str:
        url = raw_url.strip()
        if url.startswith("postgres://"):
            url = "postgresql+psycopg://" + url[len("postgres://") :]
        elif url.startswith("postgresql://"):
            url = "postgresql+psycopg://" + url[len("postgresql://") :]
        elif url.startswith("postgresql+asyncpg://"):
            url = "postgresql+psycopg://" + url[len("postgresql+asyncpg://") :]
        return url

    @computed_field  # type: ignore[prop-decorator]
    @property
    def database_url(self) -> str:
        if self.DATABASE_URL:
            return self._normalize_asyncpg_url(self.DATABASE_URL)
        return (
            f"postgresql+asyncpg://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def sync_database_url(self) -> str:
        if self.DATABASE_URL:
            return self._normalize_psycopg_url(self.DATABASE_URL)
        return (
            f"postgresql+psycopg://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def alembic_database_url(self) -> str:
        raw = self.DATABASE_URL_UNPOOLED or self.DATABASE_URL
        if raw:
            return self._normalize_psycopg_url(raw)
        return (
            f"postgresql+psycopg://{self.DB_USER}:{self.DB_PASSWORD}"
            f"@{self.DB_HOST}:{self.DB_PORT}/{self.DB_NAME}"
        )

    # Lowercase aliases for cleaner access
    @property
    def app_name(self) -> str:
        return self.APP_NAME

    @property
    def app_version(self) -> str:
        return self.APP_VERSION

    @property
    def environment(self) -> str:
        return self.APP_ENV.value

    @property
    def log_level(self) -> str:
        return self.LOG_LEVEL

    @property
    def json_logs(self) -> bool:
        return self.JSON_LOGS

    @property
    def allowed_origins(self) -> list[str]:
        return self.ALLOWED_ORIGINS


# Global singleton (direct usage in legacy code)
settings = Settings()


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the cached settings singleton."""
    return Settings()
