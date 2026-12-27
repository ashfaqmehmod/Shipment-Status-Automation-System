"""Tests for Vercel serverless entrypoint, cron guard, and idempotent demo seeding."""

import importlib.util
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.models import Alert, Container, ReviewQueueItem, ShippingAgent
from app.services.demo_seed import seed_demo_dataset_if_empty


def test_vercel_api_index_exposes_fastapi_app() -> None:
    entry_path = Path(__file__).resolve().parent.parent.parent / "api" / "index.py"
    spec = importlib.util.spec_from_file_location("vercel_api_index", entry_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert isinstance(module.app, FastAPI)


def test_cron_endpoints_require_matching_secret(
    unauthenticated_client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CRON_SECRET", "top-secret-cron-token")
    get_settings.cache_clear()
    try:
        assert unauthenticated_client.get("/api/cron/sheet-sync").status_code == 401
        wrong = unauthenticated_client.get(
            "/api/cron/sheet-sync",
            headers={"Authorization": "Bearer wrong-token"},
        )
        assert wrong.status_code == 401
        ok = unauthenticated_client.get(
            "/api/cron/sheet-sync",
            headers={"Authorization": "Bearer top-secret-cron-token"},
        )
        assert ok.status_code == 200
    finally:
        get_settings.cache_clear()


def test_demo_seed_is_idempotent(db_session: Session) -> None:
    settings = Settings(admin_password="DemoPassword123!")
    assert seed_demo_dataset_if_empty(db_session, settings) is True
    assert seed_demo_dataset_if_empty(db_session, settings) is False

    assert int(db_session.scalar(select(func.count(Container.id))) or 0) == 10
    assert int(db_session.scalar(select(func.count(ShippingAgent.id))) or 0) == 3
    assert int(db_session.scalar(select(func.count(Alert.id))) or 0) == 4
    assert int(db_session.scalar(select(func.count(ReviewQueueItem.id))) or 0) == 2


def test_settings_normalize_neon_postgres_url_and_comma_cors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    neon_url = "postgresql://user:pass@ep-cool.neon.tech/neondb?sslmode=require"
    cfg = Settings(
        database_url=neon_url,
        cors_origins="https://a.vercel.app/, https://b.vercel.app ",  # type: ignore[arg-type]
    )
    assert cfg.database_url == (
        "postgresql+psycopg://user:pass@ep-cool.neon.tech/neondb?sslmode=require"
    )
    assert cfg.cors_origins == ["https://a.vercel.app", "https://b.vercel.app"]

    # Verify EnvSettingsSource itself parses plain single-URL CORS_ORIGINS without JSONDecodeError.
    monkeypatch.setenv("CORS_ORIGINS", "https://shipmentautomationsystem.vercel.app/")
    monkeypatch.setenv("DATABASE_URL", "postgres://user:pass@host/db")
    env_cfg = Settings()
    assert env_cfg.database_url == "postgresql+psycopg://user:pass@host/db"
    assert env_cfg.cors_origins == ["https://shipmentautomationsystem.vercel.app"]
