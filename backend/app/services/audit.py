"""Immutable audit_log recording service."""

from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app import crud
from app.models import AuditLog


def format_audit_value(value: Any) -> str | None:
    """Convert typed field values into canonical strings for diffing and storage."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        aware = value if value.tzinfo is not None else value.replace(tzinfo=UTC)
        return aware.astimezone(UTC).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    return str(value)


def record_field_changes(
    session: Session,
    *,
    entity_type: str,
    entity_id: int,
    container_no: str | None,
    old_values: dict[str, Any],
    new_values: dict[str, Any],
    actor: str,
    source_email_id: str | None = None,
) -> list[AuditLog]:
    """Create one immutable AuditLog entry for each field whose canonical value changed."""
    entries: list[AuditLog] = []
    for field_name, new_raw in new_values.items():
        old_str = format_audit_value(old_values.get(field_name))
        new_str = format_audit_value(new_raw)
        if old_str == new_str:
            continue
        entries.append(
            AuditLog(
                entity_type=entity_type,
                entity_id=entity_id,
                container_no=container_no,
                field_name=field_name,
                old_value=old_str,
                new_value=new_str,
                source_email_id=source_email_id,
                actor=actor,
            )
        )
    if not entries:
        return []
    return crud.create_audit_logs(session, entries)
