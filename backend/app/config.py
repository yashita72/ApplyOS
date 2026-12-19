import logging
from functools import lru_cache
from typing import Any

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


logger = logging.getLogger(__name__)

DEFAULT_GEMINI_MODEL = "gemini-3.8-flash"
DEPRECATED_GEMINI_MODELS = {
    "gemini-2.0-flash": DEFAULT_GEMINI_MODEL,
    "gemini-2.5-flash": DEFAULT_GEMINI_MODEL,
}

DEFAULT_CORS_ORIGINS = (
    "http://localhost:3000",
    "http://127.0.0.1:3000",
    "https://apply-os-black.vercel.app",
)


class Settings(BaseSettings):
    """Application configuration loaded from environment variables."""

    app_name: str = "ApplyOS API"
    app_version: str = "1.0.0"
    database_url: str = "sqlite:///./applyos.db"
    redis_url: str = "redis://localhost:6379/0"
    gemini_api_key: str = ""
    gemini_model: str = DEFAULT_GEMINI_MODEL
    search_api_key: str = ""
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/outreach/gmail/callback"
    frontend_url: str = "http://localhost:3000"
    cors_origins: str = ",".join(DEFAULT_CORS_ORIGINS)

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("gemini_api_key", mode="before")
    @classmethod
    def strip_gemini_api_key(cls, value: Any) -> Any:
        return value.strip() if isinstance(value, str) else value

    @field_validator("gemini_model", mode="before")
    @classmethod
    def normalize_gemini_model(cls, value: Any) -> Any:
        if not isinstance(value, str):
            return value

        model = value.strip()
        replacement = DEPRECATED_GEMINI_MODELS.get(model)
        if replacement:
            logger.warning(
                "Configured Gemini model %r is retired; using %s instead.",
                model,
                replacement,
            )
            return replacement
        return model

    @property
    def cors_origin_list(self) -> list[str]:
        configured_origins = [origin.strip() for origin in self.cors_origins.split(",")]
        return list(
            dict.fromkeys(
                origin
                for origin in (*DEFAULT_CORS_ORIGINS, *configured_origins)
                if origin
            )
        )

    @property
    def has_gemini_key(self) -> bool:
        key = self.gemini_api_key.strip()
        return bool(key and key != "your_gemini_api_key_here")

    @property
    def has_search_api_key(self) -> bool:
        key = self.search_api_key.strip()
        return bool(key and key != "your_search_api_key_here")

    @property
    def has_google_oauth(self) -> bool:
        cid = self.google_client_id.strip()
        csec = self.google_client_secret.strip()
        return bool(
            cid
            and csec
            and cid != "your_google_client_id_here"
            and csec != "your_google_client_secret_here"
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()
