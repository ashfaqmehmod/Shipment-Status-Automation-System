"""Phase 4 tests: validation state machine, review queue, alerts, and Sheet safety gate."""

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import crud
from app.config import Settings
from app.models import (
    Alert,
    AlertSeverity,
    AlertType,
    AuditLog,
    ContainerStatus,
    ReviewQueueItem,
    ReviewStatus,
)
from app.providers.mocks import (
    InMemoryEmailProvider,
    InMemorySheetProvider,
    RuleBasedMockLLMProvider,
)
from app.schemas import ExtractedContainerUpdate, InboundEmail, ReviewApproveRequest
from app.services.alerts import generate_alerts_for_change
from app.services.inbound_agent import run_inbound_agent
from app.services.review_queue import (
    approve_review_item,
    make_validation_update_handler,
    reject_review_item,
)
from app.services.sheet_sync import sync_sheet_and_db
from app.services.validator import is_valid_status_transition, validate_container_update


def _make_settings(**overrides: object) -> Settings:
    defaults: dict[str, object] = {
        "confidence_threshold": 0.80,
        "eta_jump_threshold_days": 14,
        "approaching_port_days": 5,
    }
    defaults.update(overrides)
    return Settings(**defaults)  # type: ignore[arg-type]


def test_status_transition_state_machine() -> None:
    # Delivered is strictly terminal and can never move backward.
    for target in ContainerStatus:
        expected = target == ContainerStatus.DELIVERED
        assert is_valid_status_transition(ContainerStatus.DELIVERED.value, target.value) is expected

    # At Port cannot silently regress to Pending/In Transit/Approaching Port.
    assert is_valid_status_transition("At Port", "Pending") is False
    assert is_valid_status_transition("At Port", "In Transit") is False
    assert is_valid_status_transition("At Port", "Approaching Port") is False
    assert is_valid_status_transition("At Port", "Delayed") is True
    assert is_valid_status_transition("At Port", "Delivered") is True

    # Delayed can recover forward, but cannot revert to Pending.
    assert is_valid_status_transition("Delayed", "In Transit") is True
    assert is_valid_status_transition("Delayed", "At Port") is True
    assert is_valid_status_transition("Delayed", "Delivered") is True
    assert is_valid_status_transition("Delayed", "Pending") is False


def test_validation_rules_reject_and_flag_risky_updates(db_session: Session) -> None:
    today = date(2026, 12, 27)
    settings = _make_settings()
    container = crud.create_container(
        db_session,
        {
            "container_no": "MSKU3000001",
            "status": ContainerStatus.IN_TRANSIT.value,
            "eta": today + timedelta(days=10),
        },
    )
    db_session.commit()

    # Unknown container is rejected outright.
    unknown_dec = validate_container_update(
        None,
        ExtractedContainerUpdate(container_no="ZZZZ0000000", status="At Port", confidence=0.95),
        settings=settings,
        today=today,
    )
    assert unknown_dec.outcome == "reject"
    assert "unknown_container" in unknown_dec.reasons

    # Low confidence goes to Review Queue.
    low_conf_dec = validate_container_update(
        container,
        ExtractedContainerUpdate(container_no="MSKU3000001", status="Delayed", confidence=0.60),
        settings=settings,
        today=today,
    )
    assert low_conf_dec.outcome == "review"
    assert "low_confidence" in low_conf_dec.reasons

    # ETA jump > 14 days goes to Review Queue.
    eta_jump_dec = validate_container_update(
        container,
        ExtractedContainerUpdate(
            container_no="MSKU3000001",
            status="Delayed",
            eta=today + timedelta(days=30),
            confidence=0.95,
        ),
        settings=settings,
        today=today,
    )
    assert eta_jump_dec.outcome == "review"
    assert "eta_jump_gt_14d" in eta_jump_dec.reasons

    # Nonsensical far-future ETA goes to Review Queue.
    bad_date_dec = validate_container_update(
        container,
        ExtractedContainerUpdate(
            container_no="MSKU3000001",
            eta=date(2035, 1, 1),
            confidence=0.95,
        ),
        settings=settings,
        today=today,
    )
    assert bad_date_dec.outcome == "review"
    assert "invalid_eta_date" in bad_date_dec.reasons

    # locked_by_human always goes to Review Queue even with 0.99 confidence.
    container.locked_by_human = True
    lock_dec = validate_container_update(
        container,
        ExtractedContainerUpdate(container_no="MSKU3000001", status="At Port", confidence=0.99),
        settings=settings,
        today=today,
    )
    assert lock_dec.outcome == "review"
    assert "locked_by_human" in lock_dec.reasons


def test_bad_or_ambiguous_emails_never_reach_the_sheet(
    db_session: Session,
    sheet_provider: InMemorySheetProvider,
    email_provider: InMemoryEmailProvider,
    llm_provider: RuleBasedMockLLMProvider,
) -> None:
    today = date(2026, 12, 27)
    settings = _make_settings()

    valid_c = crud.create_container(
        db_session,
        {"container_no": "GOOD1000001", "status": "Pending", "eta": today + timedelta(days=10)},
    )
    hedged_c = crud.create_container(
        db_session,
        {"container_no": "HEDG1000002", "status": "Pending", "eta": today + timedelta(days=10)},
    )
    delivered_c = crud.create_container(
        db_session,
        {"container_no": "DONE1000003", "status": "Delivered", "eta": today - timedelta(days=2)},
    )
    jump_c = crud.create_container(
        db_session,
        {"container_no": "JUMP1000004", "status": "In Transit", "eta": today + timedelta(days=5)},
    )
    locked_c = crud.create_container(
        db_session,
        {
            "container_no": "LOCK1000005",
            "status": "In Transit",
            "eta": today + timedelta(days=5),
            "locked_by_human": True,
        },
    )
    db_session.commit()
    sync_sheet_and_db(db_session, sheet_provider, today=today)

    # Queue 1 clean email + 4 risky/bad emails.
    emails = [
        InboundEmail(
            provider_message_id="p4-good",
            from_email="a@example.com",
            to_email="ops@example.com",
            subject="GOOD1000001",
            body_text=f"GOOD1000001 is In Transit, ETA {(today + timedelta(days=10)).isoformat()}.",
        ),
        InboundEmail(
            provider_message_id="p4-hedged",
            from_email="a@example.com",
            to_email="ops@example.com",
            subject="HEDG1000002",
            body_text=(
                "HEDG1000002 might be delayed, tentative ETA "
                f"{(today + timedelta(days=12)).isoformat()}."
            ),
        ),
        InboundEmail(
            provider_message_id="p4-regress",
            from_email="a@example.com",
            to_email="ops@example.com",
            subject="DONE1000003",
            body_text=f"DONE1000003 is In Transit, ETA {(today + timedelta(days=3)).isoformat()}.",
        ),
        InboundEmail(
            provider_message_id="p4-jump",
            from_email="a@example.com",
            to_email="ops@example.com",
            subject="JUMP1000004",
            body_text=f"JUMP1000004 is Delayed, ETA {(today + timedelta(days=35)).isoformat()}.",
        ),
        InboundEmail(
            provider_message_id="p4-locked",
            from_email="a@example.com",
            to_email="ops@example.com",
            subject="LOCK1000005",
            body_text=f"LOCK1000005 arrived at port, ETA {today.isoformat()}.",
        ),
    ]
    for msg in emails:
        email_provider.seed_inbound_email(msg)

    run_inbound_agent(
        db_session,
        email_provider,
        llm_provider,
        update_handler=make_validation_update_handler(settings, today=today),
    )
    sync_sheet_and_db(db_session, sheet_provider, today=today)

    # ONLY the valid update reached DB and Sheet!
    valid_row = sheet_provider.get_row_by_container("GOOD1000001")
    assert valid_row is not None and valid_row[1].status == "In Transit"

    for c, expected_status in (
        (hedged_c, "Pending"),
        (delivered_c, "Delivered"),
        (jump_c, "In Transit"),
        (locked_c, "In Transit"),
    ):
        db_session.refresh(c)
        assert c.status == expected_status
        sheet_row = sheet_provider.get_row_by_container(c.container_no)
        assert sheet_row is not None and sheet_row[1].status == expected_status

    db_session.refresh(valid_c)
    assert valid_c.status == "In Transit"
    pending_items = list(
        db_session.scalars(
            select(ReviewQueueItem).where(ReviewQueueItem.status == ReviewStatus.PENDING.value)
        ).all()
    )
    assert len(pending_items) == 4
    reasons = " ".join(item.reason for item in pending_items)
    assert "low_confidence" in reasons
    assert "invalid_status_transition" in reasons
    assert "eta_jump_gt_14d" in reasons
    assert "locked_by_human" in reasons


def test_review_queue_approve_with_edits_and_reject_workflows(
    db_session: Session,
    sheet_provider: InMemorySheetProvider,
) -> None:
    today = date(2026, 12, 27)
    settings = _make_settings()
    container = crud.create_container(
        db_session,
        {"container_no": "REVW1000001", "status": "In Transit", "eta": today + timedelta(days=5)},
    )
    db_session.commit()
    sync_sheet_and_db(db_session, sheet_provider, today=today)

    item = crud.create_review_item(
        db_session,
        {
            "container_id": container.id,
            "proposed_status": "Delayed",
            "proposed_eta": today + timedelta(days=25),
            "proposed_notes": "AI guess",
            "reason": "eta_jump_gt_14d",
            "status": ReviewStatus.PENDING.value,
        },
    )
    db_session.commit()

    # Human edits the ETA during approval.
    approved_eta = today + timedelta(days=12)
    approved = approve_review_item(
        db_session,
        item,
        ReviewApproveRequest(status="Delayed", eta=approved_eta, notes="Confirmed 7d slip"),
        actor="user:admin@example.com",
        settings=settings,
        today=today,
    )
    assert approved.status == ReviewStatus.APPROVED.value
    sync_sheet_and_db(db_session, sheet_provider, today=today)

    row = sheet_provider.get_row_by_container("REVW1000001")
    assert row is not None
    assert row[1].status == "Delayed"
    assert row[1].eta == approved_eta
    assert row[1].notes == "Confirmed 7d slip"

    # Re-approving raises ValueError.
    with pytest.raises(ValueError, match="already approved"):
        approve_review_item(db_session, item, ReviewApproveRequest())

    # Audit log and delay alert were generated.
    audits = list(
        db_session.scalars(select(AuditLog).where(AuditLog.actor == "user:admin@example.com")).all()
    )
    assert audits
    delay_alert = db_session.scalar(
        select(Alert).where(
            Alert.container_id == container.id,
            Alert.alert_type == AlertType.DELAYED.value,
        )
    )
    assert delay_alert is not None
    assert "delayed by 7 days" in delay_alert.message
    assert delay_alert.severity == AlertSeverity.CRITICAL.value

    # Test reject leaves container untouched.
    rej_item = crud.create_review_item(
        db_session,
        {
            "container_id": container.id,
            "proposed_status": "Pending",
            "reason": "invalid_status_transition",
            "status": ReviewStatus.PENDING.value,
        },
    )
    db_session.commit()
    rejected = reject_review_item(db_session, rej_item, resolution_notes="False positive")
    assert rejected.status == ReviewStatus.REJECTED.value
    db_session.refresh(container)
    assert container.status == "Delayed"


def test_all_four_alert_types_and_approaching_deduplication(db_session: Session) -> None:
    today = date(2026, 12, 27)
    settings = _make_settings(approaching_port_days=5)
    c = crud.create_container(
        db_session,
        {"container_no": "ALRT1000001", "status": "Pending", "eta": today + timedelta(days=3)},
    )
    db_session.commit()

    # 1) In Transit + Approaching Port (3 days left)
    c.status = ContainerStatus.IN_TRANSIT.value
    first_alerts = generate_alerts_for_change(
        db_session,
        container=c,
        old_status="Pending",
        old_eta=c.eta,
        settings=settings,
        today=today,
    )
    types_1 = {a.alert_type for a in first_alerts}
    assert types_1 == {AlertType.IN_TRANSIT.value, AlertType.APPROACHING_PORT.value}
    assert any("approaching port in 3 days" in a.message for a in first_alerts)

    # Second run while approaching_port is still unread should NOT duplicate it.
    dedup_alerts = generate_alerts_for_change(
        db_session,
        container=c,
        old_status="In Transit",
        old_eta=c.eta,
        settings=settings,
        today=today,
    )
    assert dedup_alerts == []

    # 2) Delayed by 4 days
    old_eta = c.eta
    c.status = ContainerStatus.DELAYED.value
    c.eta = today + timedelta(days=7)
    delay_alerts = generate_alerts_for_change(
        db_session,
        container=c,
        old_status="In Transit",
        old_eta=old_eta,
        settings=settings,
        today=today,
    )
    assert any(
        a.alert_type == AlertType.DELAYED.value and "delayed by 4 days" in a.message
        for a in delay_alerts
    )

    # 3) Arrived at Port
    c.status = ContainerStatus.AT_PORT.value
    arrival_alerts = generate_alerts_for_change(
        db_session,
        container=c,
        old_status="Delayed",
        old_eta=c.eta,
        settings=settings,
        today=today,
    )
    assert any(a.alert_type == AlertType.ARRIVED_AT_PORT.value for a in arrival_alerts)
    db_session.commit()


def test_review_queue_and_alerts_api_endpoints(
    client: TestClient,
    email_provider: InMemoryEmailProvider,
) -> None:
    c_resp = client.post(
        "/api/containers",
        json={"container_no": "APIR1000001", "status": "Pending", "eta": "2026-12-30"},
    )
    assert c_resp.status_code == 201

    # Seed one ambiguous email -> queued in review_queue via /api/inbound/poll
    email_provider.seed_inbound_email(
        InboundEmail(
            provider_message_id="api-p4-1",
            from_email="a@example.com",
            to_email="ops@example.com",
            subject="APIR1000001",
            body_text="APIR1000001 might be at port, tentative 2026-12-30.",
        )
    )
    poll_resp = client.post("/api/inbound/poll")
    assert poll_resp.status_code == 200

    queue_resp = client.get("/api/review-queue?status=pending")
    assert queue_resp.status_code == 200
    items = queue_resp.json()
    assert len(items) == 1
    item_id = items[0]["id"]

    # Approve via API
    approve_resp = client.post(
        f"/api/review-queue/{item_id}/approve",
        json={"status": "At Port", "resolution_notes": "Confirmed with terminal"},
    )
    assert approve_resp.status_code == 200
    assert approve_resp.json()["status"] == "approved"

    # Double-approve returns 409 Conflict
    dup_resp = client.post(f"/api/review-queue/{item_id}/approve", json={})
    assert dup_resp.status_code == 409

    # Arrived-at-port alert appears in /api/alerts and can be acknowledged
    alerts_resp = client.get("/api/alerts?unread_only=true")
    assert alerts_resp.status_code == 200
    unread = alerts_resp.json()
    assert any(a["alert_type"] == "arrived_at_port" for a in unread)
    alert_id = unread[0]["id"]

    read_resp = client.patch(f"/api/alerts/{alert_id}/read")
    assert read_resp.status_code == 200
    assert read_resp.json()["is_read"] is True
