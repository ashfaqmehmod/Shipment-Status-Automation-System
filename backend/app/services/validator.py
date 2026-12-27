"""Validation rules and status-transition state machine for extracted updates."""

from datetime import date, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from app.config import Settings
from app.models import Container, ContainerStatus
from app.schemas import ExtractedContainerUpdate

# WHY: Explicit transition table guarantees Delivered containers never regress backward
# and prevents noisy/stale emails from pushing containers into earlier lifecycle stages.
ALLOWED_TRANSITIONS: dict[str, frozenset[str]] = {
    ContainerStatus.PENDING.value: frozenset(
        {
            ContainerStatus.PENDING.value,
            ContainerStatus.IN_TRANSIT.value,
            ContainerStatus.APPROACHING_PORT.value,
            ContainerStatus.AT_PORT.value,
            ContainerStatus.DELIVERED.value,
            ContainerStatus.DELAYED.value,
        }
    ),
    ContainerStatus.IN_TRANSIT.value: frozenset(
        {
            ContainerStatus.IN_TRANSIT.value,
            ContainerStatus.APPROACHING_PORT.value,
            ContainerStatus.AT_PORT.value,
            ContainerStatus.DELIVERED.value,
            ContainerStatus.DELAYED.value,
        }
    ),
    ContainerStatus.APPROACHING_PORT.value: frozenset(
        {
            ContainerStatus.APPROACHING_PORT.value,
            ContainerStatus.AT_PORT.value,
            ContainerStatus.DELIVERED.value,
            ContainerStatus.DELAYED.value,
        }
    ),
    ContainerStatus.AT_PORT.value: frozenset(
        {
            ContainerStatus.AT_PORT.value,
            ContainerStatus.DELIVERED.value,
            ContainerStatus.DELAYED.value,
        }
    ),
    ContainerStatus.DELAYED.value: frozenset(
        {
            ContainerStatus.DELAYED.value,
            ContainerStatus.IN_TRANSIT.value,
            ContainerStatus.APPROACHING_PORT.value,
            ContainerStatus.AT_PORT.value,
            ContainerStatus.DELIVERED.value,
        }
    ),
    ContainerStatus.DELIVERED.value: frozenset({ContainerStatus.DELIVERED.value}),
}


class ValidationDecision(BaseModel):
    """Outcome of validating one AI-extracted container update against safety rules."""

    outcome: Literal["apply", "review", "reject"]
    reasons: list[str] = Field(default_factory=list)


def is_valid_status_transition(current_status: str, new_status: str | None) -> bool:
    """Return True when transitioning from `current_status` to `new_status` is permitted."""
    if new_status is None:
        return True
    allowed = ALLOWED_TRANSITIONS.get(current_status, frozenset())
    return new_status in allowed


def is_sane_eta(eta: date | None, *, today: date) -> bool:
    """Guard against hallucinated or obviously corrupt ETA dates (past 1y .. future 2y)."""
    if eta is None:
        return True
    return (today - timedelta(days=365)) <= eta <= (today + timedelta(days=730))


def validate_container_update(
    container: Container | None,
    update: ExtractedContainerUpdate,
    *,
    settings: Settings,
    today: date | None = None,
) -> ValidationDecision:
    """Classify an extracted update as `apply`, `review`, or `reject` with explicit reasons."""
    if container is None:
        return ValidationDecision(outcome="reject", reasons=["unknown_container"])
    if update.status is None and update.eta is None and not update.notes:
        return ValidationDecision(outcome="reject", reasons=["empty_update"])

    ref_day = today or date.today()
    reasons: list[str] = []

    if container.locked_by_human:
        reasons.append("locked_by_human")
    if not is_sane_eta(update.eta, today=ref_day):
        reasons.append("invalid_eta_date")
    if update.status is not None and not is_valid_status_transition(
        container.status, update.status
    ):
        reasons.append("invalid_status_transition")
    if update.confidence < settings.confidence_threshold:
        reasons.append("low_confidence")
    if (
        container.eta is not None
        and update.eta is not None
        and abs((update.eta - container.eta).days) > settings.eta_jump_threshold_days
    ):
        reasons.append(f"eta_jump_gt_{settings.eta_jump_threshold_days}d")
    if update.status is None and update.eta is None:
        reasons.append("missing_status_and_eta")

    if reasons:
        return ValidationDecision(outcome="review", reasons=reasons)
    return ValidationDecision(outcome="apply", reasons=[])
