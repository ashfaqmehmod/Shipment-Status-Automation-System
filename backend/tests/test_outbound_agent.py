"""Tests for Phase 2 outbound inquiry agent, templates, cooldown, DRY_RUN, and scheduler."""

import base64
from datetime import UTC, date, datetime, timedelta
from email import message_from_bytes

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from app import crud
from app.config import Settings
from app.database import create_session_factory
from app.models import (
    AuditLog,
    Container,
    ContainerStatus,
    EmailMessage,
    ShippingAgent,
    SystemState,
)
from app.providers.gmail import build_raw_rfc2822_message
from app.providers.mocks import InMemoryEmailProvider, InMemorySheetProvider
from app.services.outbound_agent import run_outbound_agent
from app.worker.scheduler import build_scheduler, run_scheduled_outbound_agent


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "dry_run": True,
        "dry_run_recipient": "ops-test@example.com",
        "outbound_stale_hours": 24,
        "agent_cooldown_hours": 24,
        "sender_email": "logistics@example.com",
        "company_name": "Pacific Imports Ltd",
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def _seed_ten_sample_containers(session: Session, now: datetime) -> dict[str, Container]:
    """Seed 10 containers across 3 agents: 8 eligible, 1 Delivered, 1 recently checked."""
    agent_a = crud.create_agent(
        session,
        {"name": "Maya Chen", "email": "agent-a@example.com", "company": "OceanLink"},
    )
    agent_b = crud.create_agent(
        session,
        {"name": "Liam Patel", "email": "agent-b@example.com", "company": "HarborWave"},
    )
    agent_c = crud.create_agent(
        session,
        {"name": "Sofia Reyes", "email": "agent-c@example.com", "company": "BlueStar"},
    )
    specs = [
        ("MSKU1000001", "BL-A01", "Maersk", agent_a, "MV Aurora", "Shanghai", 6, "In Transit", 48),
        ("MSKU1000002", "BL-A02", "Maersk", agent_a, "MV Aurora", "Ningbo", 9, "Pending", None),
        ("MSKU1000003", "BL-A03", "MSC", agent_a, "MV Tide", "Shenzhen", 3, "Approaching Port", 30),
        ("CMAU2000001", "BL-B01", "CMA CGM", agent_b, "MV Atlas", "Busan", 12, "In Transit", 72),
        ("CMAU2000002", "BL-B02", "CMA CGM", agent_b, "MV Atlas", "Osaka", 1, "Delayed", 25),
        ("CMAU2000003", "BL-B03", "Hapag", agent_b, "MV Vega", "Kaohsiung", 0, "At Port", 26),
        (
            "HLXU3000001",
            "BL-C01",
            "Hapag",
            agent_c,
            "MV Crest",
            "Rotterdam",
            15,
            "In Transit",
            None,
        ),
        ("HLXU3000002", "BL-C02", "ONE", agent_c, "MV Pearl", "Singapore", 4, "Delayed", 36),
        ("OOLU4000001", "BL-D01", "OOCL", agent_a, "MV Done", "Yantian", -2, "Delivered", 96),
        ("ZIMU5000001", "BL-R01", "ZIM", agent_b, "MV Fresh", "Haifa", 8, "In Transit", 2),
    ]
    created: dict[str, Container] = {}
    for cno, bl, line, agent, vessel, origin, eta_days, status_val, checked_hours_ago in specs:
        last_checked = (
            now - timedelta(hours=checked_hours_ago) if checked_hours_ago is not None else None
        )
        container = crud.create_container(
            session,
            {
                "container_no": cno,
                "bl_no": bl,
                "shipping_line": line,
                "agent_email": agent.email,
                "agent_id": agent.id,
                "vessel": vessel,
                "origin": origin,
                "eta": date(2026, 12, 27) + timedelta(days=eta_days),
                "status": status_val,
                "last_checked": last_checked,
            },
        )
        created[cno] = container
    session.commit()
    return created


def test_ten_sample_containers_grouped_by_agent_in_dry_run(
    db_session: Session,
    email_provider: InMemoryEmailProvider,
) -> None:
    now = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    containers = _seed_ten_sample_containers(db_session, now)
    settings = _make_settings()

    summary = run_outbound_agent(db_session, email_provider, settings=settings, now=now)

    assert summary.dry_run is True
    assert summary.emails_sent == 3
    assert summary.containers_emailed == 8
    assert summary.failed_sends == 0
    assert len(email_provider.sent_emails) == 3

    by_intended = {msg.intended_to: msg for msg in email_provider.sent_emails}
    assert set(by_intended.keys()) == {
        "agent-a@example.com",
        "agent-b@example.com",
        "agent-c@example.com",
    }
    expected_groups = {
        "agent-a@example.com": [
            ("MSKU1000001", "BL-A01"),
            ("MSKU1000002", "BL-A02"),
            ("MSKU1000003", "BL-A03"),
        ],
        "agent-b@example.com": [
            ("CMAU2000001", "BL-B01"),
            ("CMAU2000002", "BL-B02"),
            ("CMAU2000003", "BL-B03"),
        ],
        "agent-c@example.com": [
            ("HLXU3000001", "BL-C01"),
            ("HLXU3000002", "BL-C02"),
        ],
    }
    for intended_email, pairs in expected_groups.items():
        sent = by_intended[intended_email]
        assert sent.delivered_to == "ops-test@example.com"
        assert sent.subject.startswith("[DRY RUN] Status Update Request: ")
        assert sent.body_html is not None
        assert f"Intended recipient: {intended_email}" in sent.body_text
        for cno, bl in pairs:
            assert cno in sent.subject
            assert bl in sent.subject
            assert cno in sent.body_text
            assert cno in sent.body_html
        # Excluded containers must never appear in any outbound inquiry.
        assert "OOLU4000001" not in sent.body_text
        assert "ZIMU5000001" not in sent.body_text

    # Verify DB persistence: last_emailed, EmailMessage, ShippingAgent, and AuditLog.
    db_session.refresh(containers["OOLU4000001"])
    db_session.refresh(containers["ZIMU5000001"])
    assert containers["OOLU4000001"].last_emailed is None
    assert containers["ZIMU5000001"].last_emailed is None

    for cno in ("MSKU1000001", "CMAU2000002", "HLXU3000002"):
        db_session.refresh(containers[cno])
        assert containers[cno].last_emailed is not None

    agents = list(db_session.scalars(select(ShippingAgent)).all())
    assert all(a.last_emailed_at is not None for a in agents)

    logged_messages = list(db_session.scalars(select(EmailMessage)).all())
    assert len(logged_messages) == 3
    assert sum(len(m.container_ids or []) for m in logged_messages) == 8

    audits = list(
        db_session.scalars(select(AuditLog).where(AuditLog.actor == "outbound_agent")).all()
    )
    assert len(audits) == 8
    assert all(a.field_name == "last_emailed" and a.source_email_id for a in audits)


def test_cooldown_window_blocks_and_then_allows_resending(
    db_session: Session,
    email_provider: InMemoryEmailProvider,
) -> None:
    now = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    _seed_ten_sample_containers(db_session, now)
    settings = _make_settings(agent_cooldown_hours=24)

    first = run_outbound_agent(db_session, email_provider, settings=settings, now=now)
    assert first.emails_sent == 3

    too_soon = run_outbound_agent(
        db_session, email_provider, settings=settings, now=now + timedelta(hours=23)
    )
    assert too_soon.emails_sent == 0
    assert too_soon.skipped_cooldown == 3

    allowed_again = run_outbound_agent(
        db_session, email_provider, settings=settings, now=now + timedelta(hours=25)
    )
    assert allowed_again.emails_sent == 3


def test_cooldown_applies_without_shipping_agent_directory_row(
    db_session: Session,
    email_provider: InMemoryEmailProvider,
) -> None:
    now = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    crud.create_container(
        db_session,
        {
            "container_no": "TEMU9000001",
            "bl_no": "BL-NODIR",
            "agent_email": "unlisted@example.com",
            "status": ContainerStatus.IN_TRANSIT.value,
        },
    )
    db_session.commit()
    settings = _make_settings(agent_cooldown_hours=24)

    assert (
        run_outbound_agent(db_session, email_provider, settings=settings, now=now).emails_sent == 1
    )
    second = run_outbound_agent(
        db_session, email_provider, settings=settings, now=now + timedelta(hours=4)
    )
    assert second.emails_sent == 0
    assert second.skipped_cooldown == 1


def test_safety_filters_and_live_mode_routing(
    db_session: Session,
    email_provider: InMemoryEmailProvider,
) -> None:
    now = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    crud.create_agent(
        db_session,
        {"name": "Inactive Agent", "email": "inactive@example.com", "is_active": False},
    )
    crud.create_container(
        db_session,
        {"container_no": "LOCK0000001", "agent_email": "live@example.com", "locked_by_human": True},
    )
    crud.create_container(
        db_session,
        {"container_no": "NOAG0000001", "agent_email": None},
    )
    crud.create_container(
        db_session,
        {"container_no": "INAC0000001", "agent_email": "inactive@example.com"},
    )
    crud.create_container(
        db_session,
        {"container_no": "LIVE0000001", "bl_no": "BL-LIVE", "agent_email": "live@example.com"},
    )
    db_session.commit()

    summary = run_outbound_agent(
        db_session,
        email_provider,
        settings=_make_settings(dry_run=False),
        now=now,
    )
    assert summary.dry_run is False
    assert summary.emails_sent == 1
    assert summary.skipped_locked == 1
    assert summary.skipped_no_agent == 1
    assert summary.skipped_inactive_agent == 1
    sent = email_provider.sent_emails[0]
    assert sent.delivered_to == "live@example.com"
    assert not sent.subject.startswith("[DRY RUN]")


def test_dry_run_without_recipient_fails_closed(
    db_session: Session,
    email_provider: InMemoryEmailProvider,
) -> None:
    crud.create_container(
        db_session,
        {"container_no": "FAIL0000001", "agent_email": "agent@example.com"},
    )
    db_session.commit()

    with pytest.raises(ValueError, match="DRY_RUN_RECIPIENT"):
        run_outbound_agent(
            db_session,
            email_provider,
            settings=_make_settings(dry_run=True, dry_run_recipient="   "),
        )


def test_partial_send_failure_does_not_rollback_other_agents(db_session: Session) -> None:
    now = datetime(2026, 12, 27, 12, 0, tzinfo=UTC)
    c_a = crud.create_container(
        db_session, {"container_no": "GOOD0000001", "agent_email": "good@example.com"}
    )
    c_b = crud.create_container(
        db_session, {"container_no": "BADX0000001", "agent_email": "bad@example.com"}
    )
    db_session.commit()
    flaky_provider = InMemoryEmailProvider(fail_recipients={"bad@example.com"})

    summary = run_outbound_agent(db_session, flaky_provider, settings=_make_settings(), now=now)

    assert summary.emails_sent == 1
    assert summary.failed_sends == 1
    db_session.refresh(c_a)
    db_session.refresh(c_b)
    assert c_a.last_emailed is not None
    assert c_b.last_emailed is None


def test_gmail_raw_rfc2822_message_builder() -> None:
    raw = build_raw_rfc2822_message(
        to_email="ops-test@example.com",
        from_email="logistics@example.com",
        subject="[DRY RUN] Status Update Request: MSKU1000001 (BL: BL-A01)",
        body_text="Plain body",
        body_html="<p>HTML body</p>",
    )
    parsed = message_from_bytes(base64.urlsafe_b64decode(raw.encode("ascii")))
    assert parsed["To"] == "ops-test@example.com"
    assert parsed["From"] == "logistics@example.com"
    assert "MSKU1000001" in parsed["Subject"]
    assert parsed.is_multipart()


def test_scheduler_registers_jobs_and_honors_pause_switch(
    test_engine: Engine,
    sheet_provider: InMemorySheetProvider,
    email_provider: InMemoryEmailProvider,
) -> None:
    factory = create_session_factory(test_engine)
    settings = _make_settings()
    scheduler = build_scheduler(factory, sheet_provider, email_provider, settings)
    job_ids = {job.id for job in scheduler.get_jobs()}
    assert job_ids == {"sheet_sync", "outbound_agent", "inbound_agent", "daily_summary"}
    assert scheduler._job_defaults["max_instances"] == 1
    assert scheduler._job_defaults["coalesce"] is True

    with factory() as session:
        crud.create_container(
            session, {"container_no": "PAUS0000001", "agent_email": "agent@example.com"}
        )
        session.add(SystemState(key="agent_paused", value={"paused": True}, updated_by="test"))
        session.commit()

    run_scheduled_outbound_agent(factory, email_provider, settings)
    assert email_provider.sent_emails == []


def test_outbound_api_endpoint_returns_summary(
    client: TestClient,
    email_provider: InMemoryEmailProvider,
) -> None:
    create_resp = client.post(
        "/api/containers",
        json={
            "container_no": "MSKU9876543",
            "bl_no": "BL-API-1",
            "agent_email": "api-agent@example.com",
            "status": "In Transit",
        },
    )
    assert create_resp.status_code == 201

    resp = client.post("/api/outbound/run")
    assert resp.status_code == 200
    body = resp.json()
    assert body["dry_run"] is True
    assert body["emails_sent"] == 1
    assert body["containers_emailed"] == 1
    assert len(email_provider.sent_emails) == 1
