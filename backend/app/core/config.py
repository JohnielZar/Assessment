"""Environment-based application configuration.

All secrets come from environment variables (or a local, git-ignored .env file).
Nothing in this module should contain a real credential.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "ASSESSIFY"
    environment: Literal["development", "production", "test"] = "development"
    debug: bool = False

    # Database
    database_url: str = "postgresql+psycopg://assessify:assessify_dev_pw@localhost:5432/assessify"
    database_echo: bool = False

    # Security
    secret_key: str = Field(default="dev-only-insecure-secret-change-me", min_length=16)
    session_ttl_hours: int = 12
    session_cookie_name: str = "assessify_session"
    csrf_cookie_name: str = "assessify_csrf"
    cookie_secure: bool = False
    bcrypt_rounds: int = 12
    password_reset_ttl_minutes: int = 30
    # Comma-separated in the environment, e.g. CORS_ORIGINS=https://a.example,https://b.example
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:4173"]

    # Rate limiting (requests per window)
    # Per account identifier (brute-force protection, together with account lockout)
    rate_limit_login_per_minute: int = 10
    # Per client address. Kept generous: a whole class often signs in from one school NAT address.
    rate_limit_login_ip_per_minute: int = 120
    rate_limit_ai_per_minute: int = 20
    rate_limit_enabled: bool = True

    # Files
    upload_dir: str = "uploads"
    max_upload_mb: int = 5

    # AI providers (keys are optional; template fallback is always available)
    ai_provider: Literal["template", "openai", "anthropic", "gemini"] = "template"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-opus-5-5"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.0-flash"
    ai_timeout_seconds: int = 60

    # Optional SMTP for password reset e-mails
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "no-reply@assessify.local"
    frontend_base_url: str = "http://localhost:5173"

    # Optional path to the built frontend (single-container deployments)
    frontend_dist_dir: str | None = None

    # Logging
    log_level: str = "INFO"
    log_json: bool = True

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            text = value.strip()
            if text.startswith("["):
                import json

                return json.loads(text)
            return [v.strip() for v in text.split(",") if v.strip()]
        return value

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    def validate_for_production(self) -> list[str]:
        """Return a list of configuration problems that must be fixed before production use."""
        problems: list[str] = []
        if self.is_production:
            if "insecure" in self.secret_key or len(self.secret_key) < 32:
                problems.append("SECRET_KEY must be a random value of at least 32 characters in production.")
            if not self.cookie_secure:
                problems.append("COOKIE_SECURE must be true in production (HTTPS only).")
            if self.debug:
                problems.append("DEBUG must be false in production.")
            if "assessify_dev_pw" in self.database_url:
                problems.append("DATABASE_URL uses the development password; set a strong database password.")
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
