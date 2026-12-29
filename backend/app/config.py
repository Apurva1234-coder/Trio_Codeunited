from functools import lru_cache

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_env: str = "development"
    local_auth_bypass: bool = False
    guest_sessions_enabled: bool = False
    security_hash_key: str | None = None
    security_rate_limits: dict[str, int] = Field(default_factory=lambda: {
        "guest_ip": 30, "auth_ip": 30, "analysis_ip": 60, "analysis_user": 30,
        "upload_ip": 100, "upload_user": 60, "public_ip": 180, "public_link": 120,
        "translation_ip": 120, "translation_user": 60,
    })
    security_rate_window_seconds: int = Field(default=600, ge=30, le=86400)
    security_upload_daily_bytes: int = Field(default=500 * 1024 * 1024, ge=1, le=2_000_000_000)
    security_upload_concurrency: int = Field(default=4, ge=1, le=20)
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

    @model_validator(mode="after")
    def validate_production_security(self):
        if self.app_env.casefold() != "development" and self.local_auth_bypass:
            raise ValueError("Local authentication bypass is only available in development.")
        if self.app_env.casefold() == "production" and len(self.security_hash_key or "") < 32:
            raise ValueError("Production requires a SECURITY_HASH_KEY of at least 32 characters.")
        if self.app_env.casefold() == "production" and not self.frontend_url.startswith("https://"):
            raise ValueError("Production requires an HTTPS FRONTEND_URL.")
        return self


@lru_cache
def get_settings() -> Settings:
    settings = Settings()
    if settings.database_url.startswith("postgresql://"):
        settings.database_url = settings.database_url.replace(
            "postgresql://", "postgresql+psycopg://", 1
        )
    return settings
