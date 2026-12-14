"""Application configuration loaded and validated from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime settings for InfraWatch."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    database_url: str = Field(
        ...,
        description="PostgreSQL SQLAlchemy connection URL (psycopg driver).",
    )
    app_name: str = Field(default="InfraWatch", min_length=1, max_length=100)
    app_env: Literal["development", "test", "staging", "production"] = "development"
    base_url: str = Field(default="http://localhost:8000", min_length=1)
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    short_code_length: int = Field(default=7, ge=4, le=16)
    max_code_generation_attempts: int = Field(default=5, ge=1, le=20)

    @field_validator("database_url")
    @classmethod
    def validate_database_url(cls, value: str) -> str:
        """Ensure DATABASE_URL is a non-empty PostgreSQL connection URI."""
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("DATABASE_URL must not be empty.")
        if not cleaned.startswith(("postgresql://", "postgresql+psycopg://")):
            raise ValueError(
                "DATABASE_URL must use a PostgreSQL scheme "
                "(e.g., postgresql+psycopg://...)."
            )
        return cleaned

    @field_validator("base_url")
    @classmethod
    def normalize_base_url(cls, value: str) -> str:
        """Strip trailing slashes from BASE_URL for consistent URL construction."""
        cleaned = value.strip().rstrip("/")
        if not cleaned.startswith(("http://", "https://")):
            raise ValueError("BASE_URL must start with http:// or https://.")
        return cleaned


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached application settings validated from environment."""
    return Settings()
