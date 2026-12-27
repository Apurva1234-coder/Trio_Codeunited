from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    local_auth_bypass: bool = False
    guest_sessions_enabled: bool = False
    upload_root: str = "var/uploads"
    recording_max_seconds: int = Field(default=1800, ge=1, le=1800)
    upload_max_mib: int = Field(default=100, ge=1, le=100)
    database_url: str = "sqlite:///./var/briefready.db"
    gemini_api_key: str | None = None
    gemini_default_model: str = "gemini-3.5-flash-lite"
    gemini_advanced_model: str = "gemini-pro-latest"
    ai_max_input_tokens: int = 12_000
    ai_max_output_tokens: int = 8_000
    ai_recovery_output_tokens: int = 12_000
    # Keep the same reasoning depth for extraction, gap investigation, and
    # written-answer interpretation so earlier stages do not cap later analysis.
    ai_thinking_level: str = "high"
    ai_gap_max_output_tokens: int = 8_000
    ai_max_retries: int = 1
    ai_request_timeout_ms: int = 60_000
    complexity_max_depth: int = Field(default=3, ge=1, le=8)
    complexity_max_nodes: int = Field(default=48, ge=1, le=256)
    translation_provider: str = "disabled"
    translation_model_version: str | None = None
    translation_en_indic_model_path: str | None = None
    translation_indic_en_model_path: str | None = None
    translation_service_url: str | None = None
    translation_service_api_key: str | None = None
    translation_request_timeout_seconds: int = Field(default=180, ge=5, le=300)
    translation_max_text_characters: int = 2_000
    frontend_url: str = "http://localhost:3000"
    backend_url: str = "http://localhost:8000"

    model_config = SettingsConfigDict(env_file="../.env", extra="ignore", case_sensitive=False)


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.database_url.startswith("postgresql://"):
        settings.database_url = settings.database_url.replace(
            "postgresql://", "postgresql+psycopg://", 1
        )
    return settings
