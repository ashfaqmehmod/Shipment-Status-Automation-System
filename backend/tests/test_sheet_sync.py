"""Tests for two-way Sheet <-> DB sync, audit logging, days_to_port, and retries."""

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import AuditLog, Container, ContainerStatus
from app.providers.mocks import InMemorySheetProvider
from app.providers.retry import execute_with_retry
from app.schemas import ContainerCreate, ContainerUpdate, SheetRow, compute_days_to_port
from app.services.containers import (
    create_container_with_audit,
    soft_delete_container_with_audit,
    update_container_with_audit,
)
from app.services.sheet_sync import sync_sheet_and_db


def test_new_sheet_row_creates_container_in_db_and_audits(
    db_session: Session,
    sheet_provider: InMemorySheetProvider,
) -> None:
    today = date(2026, 12, 27)
    sheet_provider.seed_row(
        SheetRow(
            container_no="MSKU1234567",
            bl_no="BL-9001",
            shipping_line="Maersk",
            agent_email="agent@example.com",
            vessel="MV Horizon",
            origin="Shanghai",
            eta=date(2027, 1, 6),
            status=ContainerStatus.IN_TRANSIT.value,
        )
    )

    summary = sync_sheet_and_db(db_session, sheet_provider, today=today)

    assert summary.created_in_db == 1
    container = db_session.scalar(select(Container))
    assert container is not None
    assert container.container_no == "MSKU1234567"
    assert container.sheet_row_index == 2

    synced_sheet_row = sheet_provider.get_row_by_container("MSKU1234567")
    assert synced_sheet_row is not None
    assert synced_sheet_row[1].days_to_port == 10

    audits = list(db_session.scalars(select(AuditLog)).all())
    assert any(a.actor == "sheet_sync" and a.field_name == "created" for a in audits)


def test_db_edit_propagates_to_sheet(
    db_session: Session,
    sheet_provider: InMemorySheetProvider,
) -> None:
    today = date(2026, 12, 27)
    container = create_container_with_audit(
        db_session,
        ContainerCreate(
            container_no="HLXU7654321",
            bl_no="BL-2002",
            eta=date(2027, 1, 3),
            status=ContainerStatus.PENDING.value,
        ),
    )

    first = sync_sheet_and_db(db_session, sheet_provider, today=today)
    assert first.appended_to_sheet == 1

    update_container_with_audit(
        db_session,
        container,
        ContainerUpdate(
            status=ContainerStatus.IN_TRANSIT.value,
            eta=date(2027, 1, 8),
            confidence=Decimal("0.92"),
            notes="Departed Singapore",
        ),
        actor="inbound_agent",
        source_email_id="msg-123",
    )

    second = sync_sheet_and_db(db_session, sheet_provider, today=today)
    assert second.pushed_to_sheet == 1

    found = sheet_provider.get_row_by_container("HLXU7654321")
    assert found is not None
    _, row = found
    assert row.status == ContainerStatus.IN_TRANSIT.value
    assert row.eta == date(2027, 1, 8)
    assert row.days_to_port == 12
    assert row.confidence == Decimal("0.92")
    assert row.notes == "Departed Singapore"


def test_sheet_edit_propagates_to_db_with_audit_log(
    db_session: Session,
    sheet_provider: InMemorySheetProvider,
) -> None:
    today = date(2026, 12, 27)
    sheet_provider.seed_row(
        SheetRow(
            container_no="CMAU1112223",
            eta=date(2027, 1, 4),
            status=ContainerStatus.IN_TRANSIT.value,
        )
    )
    sync_sheet_and_db(db_session, sheet_provider, today=today)

    sheet_provider.edit_cell("CMAU1112223", "status", ContainerStatus.AT_PORT.value)
    sheet_provider.edit_cell("CMAU1112223", "locked_by_human", True)
    sheet_provider.edit_cell("CMAU1112223", "notes", "Arrived berth 4")

    summary = sync_sheet_and_db(db_session, sheet_provider, today=today)
    assert summary.pulled_from_sheet == 1

    container = db_session.scalar(select(Container))
    assert container is not None
    assert container.status == ContainerStatus.AT_PORT.value
    assert container.locked_by_human is True
    assert container.notes == "Arrived berth 4"

    found = sheet_provider.get_row_by_container("CMAU1112223")
    assert found is not None
    assert found[1].days_to_port == 0

    status_audit = db_session.scalars(
        select(AuditLog)
        .where(
            AuditLog.container_no == "CMAU1112223",
            AuditLog.field_name == "status",
        )
        .order_by(AuditLog.id.desc())
    ).first()
    assert status_audit is not None
    assert status_audit.old_value == ContainerStatus.IN_TRANSIT.value
    assert status_audit.new_value == ContainerStatus.AT_PORT.value
    assert status_audit.actor == "sheet_sync"


def test_concurrent_conflict_sheet_wins_and_logs_overwrite(
    db_session: Session,
    sheet_provider: InMemorySheetProvider,
) -> None:
    today = date(2026, 12, 27)
    container = create_container_with_audit(
        db_session,
        ContainerCreate(
            container_no="OOLU9998887",
            status=ContainerStatus.IN_TRANSIT.value,
            notes="Initial",
        ),
    )
    sync_sheet_and_db(db_session, sheet_provider, today=today)

    update_container_with_audit(
        db_session,
        container,
        ContainerUpdate(notes="DB edit"),
        actor="api",
    )
    sheet_provider.edit_cell("OOLU9998887", "notes", "Sheet human edit")

    summary = sync_sheet_and_db(db_session, sheet_provider, today=today)
    assert summary.conflicts_resolved_by_sheet == 1

    db_session.refresh(container)
    assert container.notes == "Sheet human edit"

    overwrite_audit = db_session.scalars(
        select(AuditLog)
        .where(AuditLog.container_no == "OOLU9998887", AuditLog.field_name == "notes")
        .order_by(AuditLog.id.desc())
    ).first()
    assert overwrite_audit is not None
    assert overwrite_audit.old_value == "DB edit"
    assert overwrite_audit.new_value == "Sheet human edit"
    assert overwrite_audit.actor == "sheet_sync"


def test_soft_deleted_container_is_not_appended_to_sheet(
    db_session: Session,
    sheet_provider: InMemorySheetProvider,
) -> None:
    container = create_container_with_audit(
        db_session,
        ContainerCreate(container_no="TEMU4445556"),
    )
    soft_delete_container_with_audit(db_session, container)

    summary = sync_sheet_and_db(db_session, sheet_provider)
    assert summary.appended_to_sheet == 0
    assert sheet_provider.read_rows() == []


def test_compute_days_to_port_cases() -> None:
    today = date(2026, 12, 27)
    assert compute_days_to_port(None, ContainerStatus.IN_TRANSIT.value, today) is None
    assert compute_days_to_port(date(2027, 1, 1), ContainerStatus.DELIVERED.value, today) is None
    assert compute_days_to_port(date(2027, 1, 1), ContainerStatus.AT_PORT.value, today) == 0
    assert compute_days_to_port(date(2027, 1, 1), ContainerStatus.IN_TRANSIT.value, today) == 5
    assert compute_days_to_port(date(2026, 12, 25), ContainerStatus.DELAYED.value, today) == -2


def test_execute_with_retry_recovers_after_transient_error() -> None:
    attempts = {"count": 0}

    def flaky_call() -> str:
        attempts["count"] += 1
        if attempts["count"] < 3:
            raise TimeoutError("temporary timeout")
        return "ok"

    result = execute_with_retry(
        flaky_call,
        operation_name="test.flaky",
        max_attempts=3,
        base_delay=0.01,
        max_delay=0.02,
    )
    assert result == "ok"
    assert attempts["count"] == 3


def test_execute_with_retry_raises_after_exhausting_attempts() -> None:
    def always_fails() -> None:
        raise ConnectionError("network down")

    with pytest.raises(ConnectionError, match="network down"):
        execute_with_retry(
            always_fails,
            operation_name="test.always_fails",
            max_attempts=2,
            base_delay=0.01,
            max_delay=0.02,
        )
