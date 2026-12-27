"""Phase 6 hardening tests: JSON logging, rate limiting, detailed health, and daily summary."""

import json
import logging
from datetime import UTC, date, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app import crud
from app.config import Settings
from app.database import get_session
from app.dependencies import get_email_provider, get_llm_provider, get_sheet_provider
from app.logging_config import JsonLogFormatter, request_id_var
from app.main import create_app
from app.models import EmailMessage, ReviewStatus, SystemState, UserRole
from app.providers.mocks import (
    InMemoryEmailProvider,
    InMemorySheetProvider,
    RuleBasedMockLLMProvider,
)
from app.providers.rate_limit import TokenBucketRateLimiter
from app.providers.retry import execute_with_retry
from app.services.daily_summary import send_daily_summary_email
from app.worker.scheduler import build_scheduler
from tests.conftest import make_auth_headers


def test_json_log_formatter_includes_request_id_and_redacts_secrets() -> None:
    formatter = JsonLogFormatter()
    token = request_id_var.set("req-12345")
    try:
        record = logging.LogRecord(
            name="app.test",
            level=logging.INFO,
            pathname=__file__,
            lineno=10,
            msg="User action",
            args=(),
            exc_info=None,
        )
        record.api_key = "sk-secret-value"
        record.password = "hunter2"
        record.container_no = "MSKU1234567"
        parsed = json.loads(formatter.format(record))
    finally:
        request_id_var.reset(token)

    assert parsed["request_id"] == "req-12345"
    assert parsed["message"] == "User action"
    assert parsed["container_no"] == "MSKU1234567"
    assert parsed["api_key"] == "[REDACTED]"
    assert parsed["password"] == "[REDACTED]"


def test_token_bucket_rate_limiter_and_retry_integration() -> None:
    limiter = TokenBucketRateLimiter(rate_per_second=20.0, burst=2)
    assert limiter.try_acquire() is True
    assert limiter.try_acquire() is True
    assert limiter.try_acquire() is False

    # acquire() waits briefly for refill and succeeds when integrated with execute_with_retry.
    result = execute_with_retry(
        lambda: "ok",
        operation_name="test.rate_limited",
        rate_limiter=limiter,
    )
    assert result == "ok"


def test_http_rate_limit_middleware_and_request_id(
    db_session: Session,
    sheet_provider: InMemorySheetProvider,
    email_provider: InMemoryEmailProvider,
    llm_provider: RuleBasedMockLLMProvider,
) -> None:
    tight_app = create_app(rate_limit_per_minute=2)
    tight_app.dependency_overrides[get_session] = lambda: db_session
    tight_app.dependency_overrides[get_sheet_provider] = lambda: sheet_provider
    tight_app.dependency_overrides[get_email_provider] = lambda: email_provider
    tight_app.dependency_overrides[get_llm_provider] = lambda: llm_provider
    headers = make_auth_headers(db_session, email="rl@example.com", role=UserRole.VIEWER)

    with TestClient(tight_app) as test_client:
        # /api/health is exempt from throttling even when the limit is exhausted.
        r1 = test_client.get("/api/dashboard/overview", headers=headers)
        r2 = test_client.get("/api/dashboard/overview", headers=headers)
        r3 = test_client.get("/api/dashboard/overview", headers=headers)
        health = test_client.get("/api/health")

    assert r1.status_code == 200
    assert r1.headers.get("X-Request-ID")
    assert r2.status_code == 200
    assert r3.status_code == 429
    assert int(r3.headers["Retry-After"]) >= 1
    assert health.status_code == 200


def test_detailed_health_reports_healthy_stale_and_paused(
    client: TestClient,
    db_session: Session,
) -> None:
    # No heartbeat yet -> unknown
    unknown_resp = client.get("/api/health/detailed")
    assert unknown_resp.status_code == 200
    assert unknown_resp.json()["worker_status"] == "unknown"

    # Fresh heartbeat -> healthy & ok
    fresh = datetime.now(UTC).isoformat()
    crud.upsert_system_state(
        db_session, "worker_last_heartbeat", {"timestamp": fresh}, updated_by="worker"
    )
    db_session.commit()
    ok_resp = client.get("/api/health/detailed")
    assert ok_resp.status_code == 200
    assert ok_resp.json()["status"] == "ok"
    assert ok_resp.json()["worker_status"] == "healthy"

    # Stale heartbeat -> degraded & stale
    stale = (datetime.now(UTC) - timedelta(hours=2)).isoformat()
    crud.upsert_system_state(
        db_session, "worker_last_heartbeat", {"timestamp": stale}, updated_by="worker"
    )
    db_session.commit()
    stale_resp = client.get("/api/health/detailed")
    assert stale_resp.status_code == 200
    assert stale_resp.json()["status"] == "degraded"
    assert stale_resp.json()["worker_status"] == "stale"

    # Paused -> ok & paused
    crud.upsert_system_state(
        db_session, "agent_paused", {"paused": True}, updated_by="user:admin@example.com"
    )
    db_session.commit()
    paused_resp = client.get("/api/health/detailed")
    assert paused_resp.status_code == 200
    assert paused_resp.json()["worker_status"] == "paused"


def test_daily_summary_email_and_admin_endpoint(
    db_session: Session,
    email_provider: InMemoryEmailProvider,
    unauthenticated_client: TestClient,
) -> None:
    today = date(2026, 12, 27)
    c = crud.create_container(
        db_session,
        {
            "container_no": "SUMM1000001",
            "shipping_line": "Maersk",
            "status": "Approaching Port",
            "eta": today + timedelta(days=3),
        },
    )
    crud.create_review_item(
        db_session,
        {
            "container_id": c.id,
            "proposed_status": "Delayed",
            "reason": "low_confidence",
            "status": ReviewStatus.PENDING.value,
        },
    )
    crud.create_alert(
        db_session,
        {
            "container_id": c.id,
            "alert_type": "approaching_port",
            "severity": "warning",
            "message": "SUMM1000001 approaching in 3 days",
        },
    )
    db_session.commit()

    settings = Settings(
        dry_run=True,
        dry_run_recipient="ops-test@example.com",
        daily_summary_recipient="execs@example.com",
        company_name="Soco Metal",
    )
    result = send_daily_summary_email(
        db_session,
        email_provider,
        settings=settings,
        today=today,
    )
    assert result.dry_run is True
    assert result.delivered_to == "ops-test@example.com"
    assert result.intended_to == "execs@example.com"
    assert result.total_containers == 1
    assert result.upcoming_count == 1
    assert result.pending_review_count == 1
    assert result.unread_alerts_count == 1
    assert "[DRY RUN] Daily Shipment Summary" in result.subject
    sent = email_provider.sent_emails[0]
    assert "SUMM1000001" in sent.body_text
    assert sent.body_html is not None and "Soco Metal" in sent.body_html

    assert db_session.scalar(select(EmailMessage)) is not None
    assert db_session.get(SystemState, "last_daily_summary_at") is not None

    # Verify RBAC on POST /api/system/daily-summary
    viewer_hdr = make_auth_headers(db_session, email="sum-v@example.com", role=UserRole.VIEWER)
    admin_hdr = make_auth_headers(db_session, email="sum-a@example.com", role=UserRole.ADMIN)
    assert (
        unauthenticated_client.post("/api/system/daily-summary", headers=viewer_hdr).status_code
        == 403
    )
    assert (
        unauthenticated_client.post("/api/system/daily-summary", headers=admin_hdr).status_code
        == 200
    )


def test_scheduler_includes_daily_summary_cron_job(
    test_engine: Engine,
    sheet_provider: InMemorySheetProvider,
    email_provider: InMemoryEmailProvider,
) -> None:
    from app.database import create_session_factory

    scheduler = build_scheduler(
        create_session_factory(test_engine),
        sheet_provider,
        email_provider,
        Settings(),
    )
    assert {j.id for j in scheduler.get_jobs()} == {
        "sheet_sync",
        "outbound_agent",
        "inbound_agent",
        "daily_summary",
    }
