"""Validation routing, human Review Queue workflow, and guarded container updates.

Execution flow:
1. For each LLM-extracted update in an inbound email, look up the active container.
2. Run `validate_container_update(...)`:
   - `reject` -> drop silently with warning log (never hits DB or Sheet).
   - `review` -> insert `review_queue` row with reason (never hits `containers` or Sheet).
   - `apply`  -> update container, write immutable `audit_log`, generate alerts.
3. Humans resolve `pending` items via `approve_review_item` (optional edits allowed)
   or `reject_review_item`; approved changes flow to Google Sheets on the next sync cycle.
"""

import logging
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app import crud
from app.config import Settings, get_settings
from app.models import Container, EmailMessage, ReviewQueueItem, ReviewStatus, utc_now
from app.schemas import (
    ExtractedContainerUpdate,
    InboundValidationSummary,
    LLMExtractionResult,
    ReviewApproveRequest,
    ReviewQueueRead,
)
from app.services.alerts import generate_alerts_for_change
from app.services.audit import record_field_changes
from app.services.inbound_agent import UpdateHandler
from app.services.validator import validate_container_update

logger = logging.getLogger(__name__)
INBOUND_AGENT_ACTOR = "inbound_agent"


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        return utc_now()
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def _apply_update_to_container(
    session: Session,
    *,
    container: Container,
    new_status: str | None,
    new_eta: date | None,
    new_notes: str | None,
    confidence: Decimal | None,
    source_email_id: str | None,
    actor: str,
    settings: Settings,
    today: date | None,
    now: datetime,
) -> int:
    old_status = container.status
    old_eta = container.eta
    changes: dict[str, Any] = {"last_checked": now}
    if new_status is not None:
        changes["status"] = new_status
    if new_eta is not None:
        changes["eta"] = new_eta
    if new_notes is not None:
        changes["notes"] = new_notes
    if confidence is not None:
        changes["confidence"] = confidence
    if source_email_id is not None:
        changes["source_email_id"] = source_email_id

    old_values = {field: getattr(container, field) for field in changes}
    crud.update_container(session, container, changes)
    record_field_changes(
        session,
        entity_type="container",
        entity_id=container.id,
        container_no=container.container_no,
        old_values=old_values,
        new_values=changes,
        actor=actor,
        source_email_id=source_email_id,
    )
    alerts = generate_alerts_for_change(
        session,
        container=container,
        old_status=old_status,
        old_eta=old_eta,
        settings=settings,
        today=today,
    )
    return len(alerts)


def _queue_for_review(
    session: Session,
    *,
    container: Container,
    email_message_id: int,
    update: ExtractedContainerUpdate,
    reasons: list[str],
) -> ReviewQueueItem:
    return crud.create_review_item(
        session,
        {
            "container_id": container.id,
            "email_message_id": email_message_id,
            "proposed_status": update.status,
            "proposed_eta": update.eta,
            "proposed_notes": update.notes,
            "confidence": Decimal(f"{update.confidence:.2f}"),
            "reason": ",".join(reasons)[:120],
            "status": ReviewStatus.PENDING.value,
        },
    )


def apply_validated_inbound_updates(
    session: Session,
    email_message: EmailMessage,
    extraction: LLMExtractionResult,
    *,
    settings: Settings | None = None,
    today: date | None = None,
    now: datetime | None = None,
    commit: bool = False,
) -> InboundValidationSummary:
    """Validate each extracted update; apply safe ones, queue risky ones, reject invalid ones."""
    cfg = settings or get_settings()
    timestamp = _as_utc(now)
    summary = InboundValidationSummary()

    for update in extraction.updates:
        container = crud.get_container_by_number(session, update.container_no)
        decision = validate_container_update(container, update, settings=cfg, today=today)
        if decision.outcome == "reject":
            logger.warning(
                "Inbound update rejected",
                extra={"container_no": update.container_no, "reasons": decision.reasons},
            )
            summary.rejected += 1
            continue
        assert container is not None
        if decision.outcome == "review":
            _queue_for_review(
                session,
                container=container,
                email_message_id=email_message.id,
                update=update,
                reasons=decision.reasons,
            )
            summary.queued_for_review += 1
            continue
        summary.alerts_created += _apply_update_to_container(
            session,
            container=container,
            new_status=update.status,
            new_eta=update.eta,
            new_notes=update.notes,
            confidence=Decimal(f"{update.confidence:.2f}"),
            source_email_id=email_message.provider_message_id,
            actor=INBOUND_AGENT_ACTOR,
            settings=cfg,
            today=today,
            now=timestamp,
        )
        summary.auto_applied += 1

    if commit:
        session.commit()
    return summary


def make_validation_update_handler(
    settings: Settings | None = None,
    *,
    today: date | None = None,
) -> UpdateHandler:
    """Build an `inbound_agent.UpdateHandler` that routes updates through validation & review."""

    def _handler(
        session: Session,
        email_message: EmailMessage,
        extraction: LLMExtractionResult,
    ) -> None:
        apply_validated_inbound_updates(
            session,
            email_message,
            extraction,
            settings=settings,
            today=today,
            commit=False,
        )

    return _handler


def approve_review_item(
    session: Session,
    item: ReviewQueueItem,
    payload: ReviewApproveRequest,
    *,
    actor: str = "reviewer",
    reviewer_id: int | None = None,
    settings: Settings | None = None,
    today: date | None = None,
    now: datetime | None = None,
) -> ReviewQueueItem:
    """Approve a pending review item (with optional human edits) and apply it to the container."""
    if item.status != ReviewStatus.PENDING.value:
        raise ValueError(f"Review item {item.id} is already {item.status}")
    container = crud.get_container_by_id(session, item.container_id)
    if container is None:
        raise ValueError(f"Container {item.container_id} no longer exists")

    email_record = (
        session.get(EmailMessage, item.email_message_id) if item.email_message_id else None
    )
    source_id = email_record.provider_message_id if email_record else None
    timestamp = _as_utc(now)

    # WHY: Human approval intentionally overrides the automated lock/transition gate
    # while keeping `locked_by_human` intact for future automated emails.
    _apply_update_to_container(
        session,
        container=container,
        new_status=payload.status if payload.status is not None else item.proposed_status,
        new_eta=payload.eta if payload.eta is not None else item.proposed_eta,
        new_notes=payload.notes if payload.notes is not None else item.proposed_notes,
        confidence=item.confidence,
        source_email_id=source_id,
        actor=actor,
        settings=settings or get_settings(),
        today=today,
        now=timestamp,
    )
    item.status = ReviewStatus.APPROVED.value
    item.reviewed_by = reviewer_id
    item.reviewed_at = timestamp
    item.resolution_notes = payload.resolution_notes
    session.commit()
    session.refresh(item)
    return item


def reject_review_item(
    session: Session,
    item: ReviewQueueItem,
    *,
    resolution_notes: str | None = None,
    reviewer_id: int | None = None,
    now: datetime | None = None,
) -> ReviewQueueItem:
    """Reject a pending review item without modifying the container or Google Sheet."""
    if item.status != ReviewStatus.PENDING.value:
        raise ValueError(f"Review item {item.id} is already {item.status}")
    item.status = ReviewStatus.REJECTED.value
    item.reviewed_by = reviewer_id
    item.reviewed_at = _as_utc(now)
    item.resolution_notes = resolution_notes
    session.commit()
    session.refresh(item)
    return item


def to_review_queue_read(session: Session, item: ReviewQueueItem) -> ReviewQueueRead:
    """Serialize a ReviewQueueItem enriched with its target container's current state."""
    container = session.get(Container, item.container_id)
    return ReviewQueueRead(
        id=item.id,
        container_id=item.container_id,
        container_no=container.container_no if container else "UNKNOWN",
        current_status=container.status if container else "Unknown",
        current_eta=container.eta if container else None,
        email_message_id=item.email_message_id,
        proposed_status=item.proposed_status,
        proposed_eta=item.proposed_eta,
        proposed_notes=item.proposed_notes,
        confidence=item.confidence,
        reason=item.reason,
        status=item.status,
        reviewed_by=item.reviewed_by,
        reviewed_at=item.reviewed_at,
        resolution_notes=item.resolution_notes,
        created_at=item.created_at,
    )
