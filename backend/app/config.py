"""Environment-based application settings powered by pydantic-settings."""

import os
from functools import lru_cache
from typing import Literal

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "development"
    debug: bool = False
    log_level: str = "INFO"
    log_json: bool = True
    cors_origins: list[str] = ["http://localhost:5173"]

    database_url: str = "postgresql+psycopg://shipment:shipment_dev@localhost:5432/shipment_db"

    # WHY: Default to safe dry-run mode so local/staging environments never email real agents.
    dry_run: bool = True
    dry_run_recipient: str = "ops-test@example.com"

    sheet_provider: Literal["mock", "google"] = "mock"
    google_sheets_spreadsheet_id: str = ""
    google_sheets_worksheet_name: str = "Containers"
    google_service_account_file: str = "credentials/google-service-account.json"
    google_service_account_json: str = ""
    google_sheets_timeout_seconds: float = 15.0

    email_provider: Literal["mock", "gmail"] = "mock"
    gmail_credentials_file: str = "credentials/gmail-oauth.json"
    gmail_token_file: str = "credentials/gmail-token.json"
    gmail_token_json: str = ""
    gmail_user_id: str = "me"
    gmail_timeout_seconds: float = 15.0
    sender_email: str = "logistics@example.com"
    company_name: str = "Container Import Operations"

    llm_provider: Literal["mock", "anthropic"] = "mock"
    anthropic_api_key: str = ""
    anthropic_model: str = "claude-3-5-sonnet-latest"
    anthropic_timeout_seconds: float = 30.0

    outbound_stale_hours: int = 24
    outbound_interval_minutes: int = 60
    agent_cooldown_hours: int = 24
    sheet_sync_interval_seconds: int = 60
    inbox_poll_interval_seconds: int = 60
    inbound_max_messages_per_poll: int = 25
    confidence_threshold: float = 0.80
    eta_jump_threshold_days: int = 14
    approaching_port_days: int = 5

    jwt_secret_key: str = "dev-only-change-me-in-production-32bytes"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480
    admin_email: str = "admin@example.com"
    admin_password: str = "change-me-in-production"
    port_name: str = "Matadi Port"

    sheets_rate_limit_per_sec: float = 1.0
    gmail_rate_limit_per_sec: float = 2.0
    anthropic_rate_limit_per_sec: float = 1.0
    api_rate_limit_per_minute: int = 120
    worker_heartbeat_stale_seconds: int = 300
    daily_summary_recipient: str = "ops-summary@example.com"
    daily_summary_hour_utc: int = 7
    daily_summary_minute_utc: int = 0

    cron_secret: str = ""
    seed_demo_data: bool = False

    @model_validator(mode="after")
    def _apply_vercel_demo_defaults(self) -> "Settings":
        # WHY: On Vercel without an external Postgres URL, fall back to an ephemeral /tmp SQLite
        # database seeded with demo data so preview deployments boot cleanly out of the box.
        if os.getenv("VERCEL") and not os.getenv("DATABASE_URL"):
            self.database_url = "sqlite:////tmp/shipment_demo.db"
            self.seed_demo_data = True
        return self


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings instance to avoid re-parsing env files per request."""
    return Settings()
