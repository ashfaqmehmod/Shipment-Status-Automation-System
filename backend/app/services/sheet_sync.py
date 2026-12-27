"""Two-way Google Sheet <-> PostgreSQL synchronization service.

Execution flow:
1. Ensure row 1 headers exist in the spreadsheet and load all non-empty data rows.
2. Load all active (non-deleted) containers from PostgreSQL into a lookup dict by container_no.
3. For each sheet row:
   - Missing in DB -> insert into DB, store snapshot, log `created` audit entry.
   - Present in DB -> run 3-way diff against `last_synced_snapshot`:
       * Sheet changed (including conflict where both changed) -> Sheet wins, update DB + audit.
       * Only DB changed (or derived `days_to_port` drifted) -> push DB row to Sheet.
       * Neither changed -> keep row in sync (update `sheet_row_index` if shifted).
4. For any active DB container absent from the Sheet -> append a new row to the Sheet.
5. Commit transaction once and return SyncSummary counters.
"""

from datetime import date
from typing import Any

from sqlalchemy.orm import Session

from app import crud
from app.models import Container
from app.providers.base import SheetProvider
from app.schemas import SYNCED_FIELDS, SheetRow, SyncSummary, compute_days_to_port
from app.services.audit import format_audit_value, record_field_changes

SHEET_SYNC_ACTOR = "sheet_sync"


def build_db_snapshot(container: Container) -> dict[str, str | None]:
    """Serialize a Container's synced fields into canonical strings for 3-way diffing."""
    return {field: format_audit_value(getattr(container, field)) for field in SYNCED_FIELDS}


def build_sheet_snapshot(row: SheetRow) -> dict[str, str | None]:
    """Serialize a SheetRow's synced fields into canonical strings for 3-way diffing."""
    return {field: format_audit_value(getattr(row, field)) for field in SYNCED_FIELDS}


def build_sheet_row_from_container(
    container: Container,
    *,
    today: date | None = None,
) -> SheetRow:
    """Build a SheetRow from a DB container, recomputing derived `days_to_port`."""
    return SheetRow(
        container_no=container.container_no,
        bl_no=container.bl_no,
        shipping_line=container.shipping_line,
        agent_email=container.agent_email,
        vessel=container.vessel,
        origin=container.origin,
        eta=container.eta,
        status=container.status,
        days_to_port=compute_days_to_port(container.eta, container.status, today),
        last_checked=container.last_checked,
        last_emailed=container.last_emailed,
        source_email_id=container.source_email_id,
        confidence=container.confidence,
        locked_by_human=container.locked_by_human,
        notes=container.notes,
    )


def _create_db_from_sheet(
    session: Session,
    provider: SheetProvider,
    row_index: int,
    row: SheetRow,
    today: date | None,
) -> Container:
    values: dict[str, Any] = {field: getattr(row, field) for field in SYNCED_FIELDS}
    values["sheet_row_index"] = row_index
    values["last_synced_snapshot"] = build_sheet_snapshot(row)
    container = crud.create_container(session, values)
    record_field_changes(
        session,
        entity_type="container",
        entity_id=container.id,
        container_no=container.container_no,
        old_values={},
        new_values={"created": container.container_no, "status": container.status},
        actor=SHEET_SYNC_ACTOR,
    )
    expected_days = compute_days_to_port(row.eta, row.status, today)
    if row.days_to_port != expected_days:
        provider.update_row(row_index, build_sheet_row_from_container(container, today=today))
    return container


def _apply_sheet_to_db(
    session: Session,
    provider: SheetProvider,
    container: Container,
    row_index: int,
    row: SheetRow,
    changed_fields: list[str],
    today: date | None,
) -> None:
    old_values = {field: getattr(container, field) for field in changed_fields}
    new_values = {field: getattr(row, field) for field in changed_fields}
    crud.update_container(session, container, new_values)
    container.sheet_row_index = row_index
    container.last_synced_snapshot = build_db_snapshot(container)
    record_field_changes(
        session,
        entity_type="container",
        entity_id=container.id,
        container_no=container.container_no,
        old_values=old_values,
        new_values=new_values,
        actor=SHEET_SYNC_ACTOR,
    )
    expected_days = compute_days_to_port(container.eta, container.status, today)
    if row.days_to_port != expected_days:
        provider.update_row(row_index, build_sheet_row_from_container(container, today=today))


def _push_db_to_sheet(
    provider: SheetProvider,
    container: Container,
    row_index: int,
    today: date | None,
) -> None:
    sheet_row = build_sheet_row_from_container(container, today=today)
    provider.update_row(row_index, sheet_row)
    container.sheet_row_index = row_index
    container.last_synced_snapshot = build_db_snapshot(container)


def _reconcile_pair(
    session: Session,
    provider: SheetProvider,
    container: Container,
    row_index: int,
    row: SheetRow,
    summary: SyncSummary,
    today: date | None,
) -> None:
    base = container.last_synced_snapshot or build_db_snapshot(container)
    db_snap = build_db_snapshot(container)
    sheet_snap = build_sheet_snapshot(row)

    sheet_changed = [f for f in SYNCED_FIELDS if sheet_snap[f] != base.get(f)]
    db_changed = [f for f in SYNCED_FIELDS if db_snap[f] != base.get(f)]
    expected_days = compute_days_to_port(container.eta, container.status, today)

    if sheet_changed:
        # WHY: Per agreed conflict policy, staff edits in the Sheet win over concurrent DB edits,
        # and every overwritten field is preserved in `audit_log`.
        _apply_sheet_to_db(session, provider, container, row_index, row, sheet_changed, today)
        if db_changed:
            summary.conflicts_resolved_by_sheet += 1
        else:
            summary.pulled_from_sheet += 1
        return

    if db_changed or row.days_to_port != expected_days:
        _push_db_to_sheet(provider, container, row_index, today)
        summary.pushed_to_sheet += 1
        return

    if container.sheet_row_index != row_index:
        container.sheet_row_index = row_index
    summary.unchanged += 1


def sync_sheet_and_db(
    session: Session,
    provider: SheetProvider,
    *,
    today: date | None = None,
) -> SyncSummary:
    """Reconcile all active containers between PostgreSQL and the SheetProvider."""
    summary = SyncSummary()
    provider.ensure_headers()
    sheet_rows = provider.read_rows()

    # WHY: Index active containers in a dict for O(1) lookup per sheet row.
    db_by_number = {c.container_no: c for c in crud.list_active_containers(session)}
    seen_numbers: set[str] = set()

    for row_index, row in sheet_rows:
        seen_numbers.add(row.container_no)
        existing = db_by_number.get(row.container_no)
        if existing is None:
            _create_db_from_sheet(session, provider, row_index, row, today)
            summary.created_in_db += 1
        else:
            _reconcile_pair(session, provider, existing, row_index, row, summary, today)

    for container_no, container in db_by_number.items():
        if container_no in seen_numbers:
            continue
        new_row = build_sheet_row_from_container(container, today=today)
        container.sheet_row_index = provider.append_row(new_row)
        container.last_synced_snapshot = build_db_snapshot(container)
        summary.appended_to_sheet += 1

    session.commit()
    return summary
