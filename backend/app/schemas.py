"""Pydantic v2 schemas and canonical Google Sheet column helpers."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models import ContainerStatus

# Exact column order required in the Google Sheet.
SHEET_COLUMNS: tuple[str, ...] = (
    "container_no",
    "bl_no",
    "shipping_line",
    "agent_email",
    "vessel",
    "origin",
    "eta",
    "status",
    "days_to_port",
    "last_checked",
    "last_emailed",
    "source_email_id",
    "confidence",
    "locked_by_human",
    "notes",
)

# Fields persisted in both Postgres and Sheet (excludes derived `days_to_port`).
SYNCED_FIELDS: tuple[str, ...] = tuple(col for col in SHEET_COLUMNS if col != "days_to_port")


def compute_days_to_port(
    eta: date | None,
    status: str,
    today: date | None = None,
) -> int | None:
    """Compute remaining days to port from ETA and lifecycle status."""
    if eta is None or status == ContainerStatus.DELIVERED.value:
        return None
    if status == ContainerStatus.AT_PORT.value:
        return 0
    reference_day = today or date.today()
    return (eta - reference_day).days


def _normalize_container_no(value: str) -> str:
    cleaned = value.strip().upper()
    if not cleaned:
        raise ValueError("container_no cannot be empty")
    return cleaned


def _normalize_status(value: str | None) -> str:
    if value is None or not value.strip():
        return ContainerStatus.PENDING.value
    cleaned = value.strip()
    allowed = {member.value.lower(): member.value for member in ContainerStatus}
    canonical = allowed.get(cleaned.lower())
    if canonical is None:
        valid_list = ", ".join(member.value for member in ContainerStatus)
        raise ValueError(f"Invalid status '{cleaned}'. Allowed values: {valid_list}")
    return canonical


class SheetRow(BaseModel):
    """Typed representation of a single row in the tracking Google Sheet."""

    container_no: str
    bl_no: str | None = None
    shipping_line: str | None = None
    agent_email: str | None = None
    vessel: str | None = None
    origin: str | None = None
    eta: date | None = None
    status: str = ContainerStatus.PENDING.value
    days_to_port: int | None = None
    last_checked: datetime | None = None
    last_emailed: datetime | None = None
    source_email_id: str | None = None
    confidence: Decimal | None = Field(default=None, ge=0, le=1)
    locked_by_human: bool = False
    notes: str | None = None

    @field_validator("container_no")
    @classmethod
    def validate_container_no(cls, value: str) -> str:
        return _normalize_container_no(value)

    @field_validator("status", mode="before")
    @classmethod
    def validate_status(cls, value: str | None) -> str:
        return _normalize_status(value)


class ContainerCreate(BaseModel):
    """Request payload for creating a new container."""

    container_no: str = Field(max_length=32)
    bl_no: str | None = Field(default=None, max_length=64)
    shipping_line: str | None = Field(default=None, max_length=120)
    agent_email: str | None = Field(default=None, max_length=255)
    vessel: str | None = Field(default=None, max_length=150)
    origin: str | None = Field(default=None, max_length=150)
    eta: date | None = None
    status: str = ContainerStatus.PENDING.value
    confidence: Decimal | None = Field(default=None, ge=0, le=1)
    locked_by_human: bool = False
    notes: str | None = None

    @field_validator("container_no")
    @classmethod
    def validate_container_no(cls, value: str) -> str:
        return _normalize_container_no(value)

    @field_validator("status", mode="before")
    @classmethod
    def validate_status(cls, value: str | None) -> str:
        return _normalize_status(value)


class ContainerUpdate(BaseModel):
    """Partial update payload for modifying an existing container."""

    bl_no: str | None = Field(default=None, max_length=64)
    shipping_line: str | None = Field(default=None, max_length=120)
    agent_email: str | None = Field(default=None, max_length=255)
    vessel: str | None = Field(default=None, max_length=150)
    origin: str | None = Field(default=None, max_length=150)
    eta: date | None = None
    status: str | None = None
    last_checked: datetime | None = None
    last_emailed: datetime | None = None
    source_email_id: str | None = Field(default=None, max_length=255)
    confidence: Decimal | None = Field(default=None, ge=0, le=1)
    locked_by_human: bool | None = None
    notes: str | None = None

    @field_validator("status", mode="before")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_status(value)


class ContainerRead(BaseModel):
    """Response DTO for a container record with computed `days_to_port`."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    container_no: str
    bl_no: str | None
    shipping_line: str | None
    agent_email: str | None
    agent_id: int | None
    vessel: str | None
    origin: str | None
    eta: date | None
    status: str
    days_to_port: int | None = None
    last_checked: datetime | None
    last_emailed: datetime | None
    source_email_id: str | None
    confidence: Decimal | None
    locked_by_human: bool
    notes: str | None
    sheet_row_index: int | None
    created_at: datetime
    updated_at: datetime


class AuditLogRead(BaseModel):
    """Response DTO for an immutable audit log record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    entity_type: str
    entity_id: int
    container_no: str | None
    field_name: str
    old_value: str | None
    new_value: str | None
    source_email_id: str | None
    actor: str
    created_at: datetime


class SyncSummary(BaseModel):
    """Counters returned after executing one two-way Sheet <-> DB sync cycle."""

    created_in_db: int = 0
    pulled_from_sheet: int = 0
    pushed_to_sheet: int = 0
    appended_to_sheet: int = 0
    conflicts_resolved_by_sheet: int = 0
    unchanged: int = 0


class OutboundEmailResult(BaseModel):
    """Provider response describing a single delivered outbound inquiry email."""

    provider_message_id: str
    thread_id: str
    delivered_to: str
    intended_to: str
    subject: str
    body_text: str
    body_html: str | None = None
    dry_run: bool = True


class SentEmailPreview(BaseModel):
    """Compact summary of an outbound email sent during an agent cycle."""

    intended_agent_email: str
    delivered_to: str
    subject: str
    container_nos: list[str]
    provider_message_id: str
    thread_id: str
    dry_run: bool


class OutboundRunSummary(BaseModel):
    """Counters and email previews returned by one outbound agent execution."""

    emails_sent: int = 0
    containers_emailed: int = 0
    skipped_cooldown: int = 0
    skipped_locked: int = 0
    skipped_no_agent: int = 0
    skipped_inactive_agent: int = 0
    failed_sends: int = 0
    dry_run: bool = True
    sent_previews: list[SentEmailPreview] = Field(default_factory=list)


class EmailAttachment(BaseModel):
    """Binary email attachment fetched from Gmail or seeded in test fixtures."""

    filename: str
    content_type: str = "application/octet-stream"
    data: bytes


class InboundEmail(BaseModel):
    """Normalized inbound email payload decoupled from any specific mail provider."""

    provider_message_id: str
    thread_id: str | None = None
    from_email: str
    to_email: str
    subject: str = ""
    body_text: str = ""
    body_html: str | None = None
    attachments: list[EmailAttachment] = Field(default_factory=list)
    received_at: datetime | None = None


class ExtractedContainerUpdate(BaseModel):
    """Strict schema for a single container status update extracted by the LLM."""

    model_config = ConfigDict(extra="forbid")

    container_no: str
    status: str | None = None
    eta: date | None = None
    notes: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)

    @field_validator("container_no")
    @classmethod
    def validate_container_no(cls, value: str) -> str:
        return _normalize_container_no(value)

    @field_validator("status", mode="before")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return _normalize_status(value)


class LLMExtractionResult(BaseModel):
    """Strict envelope returned by every LLMProvider implementation."""

    model_config = ConfigDict(extra="forbid")

    updates: list[ExtractedContainerUpdate] = Field(default_factory=list)


class ProcessedEmailSummary(BaseModel):
    """Outcome summary recorded for a single processed inbound message."""

    provider_message_id: str
    thread_id: str | None
    matched_containers: list[str]
    match_sources: list[str]
    extracted_updates: list[ExtractedContainerUpdate]
    attachments_parsed: int = 0


class InboundRunSummary(BaseModel):
    """Counters and per-message details returned by one inbound polling cycle."""

    messages_fetched: int = 0
    messages_processed: int = 0
    messages_skipped_duplicate: int = 0
    messages_unmatched: int = 0
    updates_extracted: int = 0
    failed_messages: int = 0
    processed: list[ProcessedEmailSummary] = Field(default_factory=list)


class InboundValidationSummary(BaseModel):
    """Counters summarizing how extracted inbound updates were routed."""

    auto_applied: int = 0
    queued_for_review: int = 0
    rejected: int = 0
    alerts_created: int = 0


class ReviewQueueRead(BaseModel):
    """Response DTO for a flagged update awaiting or finished human review."""

    id: int
    container_id: int
    container_no: str
    current_status: str
    current_eta: date | None
    email_message_id: int | None
    proposed_status: str | None
    proposed_eta: date | None
    proposed_notes: str | None
    confidence: Decimal | None
    reason: str
    status: str
    reviewed_by: int | None
    reviewed_at: datetime | None
    resolution_notes: str | None
    created_at: datetime


class ReviewApproveRequest(BaseModel):
    """Optional human edits supplied when approving a Review Queue item."""

    status: str | None = None
    eta: date | None = None
    notes: str | None = None
    resolution_notes: str | None = None

    @field_validator("status", mode="before")
    @classmethod
    def validate_status(cls, value: str | None) -> str | None:
        if value is None or (isinstance(value, str) and not value.strip()):
            return None
        return _normalize_status(value)


class ReviewRejectRequest(BaseModel):
    """Optional explanation supplied when rejecting a Review Queue item."""

    resolution_notes: str | None = None


class AlertRead(BaseModel):
    """Response DTO for a generated shipment alert."""

    id: int
    container_id: int
    container_no: str
    alert_type: str
    severity: str
    message: str
    metadata_json: dict[str, Any] | None = None
    is_read: bool
    acknowledged_by: int | None
    created_at: datetime


class LoginRequest(BaseModel):
    """Credentials payload for issuing a JWT bearer token."""

    email: str = Field(max_length=255)
    password: str = Field(min_length=1, max_length=255)


class UserCreate(BaseModel):
    """Admin payload for creating a dashboard user account."""

    email: str = Field(max_length=255)
    full_name: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=8, max_length=255)
    role: str = "viewer"

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned:
            raise ValueError("A valid email address is required")
        return cleaned

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if cleaned not in {"admin", "finance", "viewer"}:
            raise ValueError("Role must be one of: admin, finance, viewer")
        return cleaned


class UserRead(BaseModel):
    """Safe user DTO omitting `password_hash`."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    created_at: datetime


class TokenResponse(BaseModel):
    """JWT login response containing bearer token and current user info."""

    access_token: str
    token_type: str = "bearer"
    user: UserRead


class ShippingAgentCreate(BaseModel):
    """Request payload for adding a shipping agent directory entry."""

    name: str = Field(min_length=1, max_length=120)
    email: str = Field(max_length=255)
    company: str | None = Field(default=None, max_length=150)
    shipping_line: str | None = Field(default=None, max_length=120)
    is_active: bool = True
    notes: str | None = None

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: str) -> str:
        cleaned = value.strip().lower()
        if "@" not in cleaned:
            raise ValueError("A valid email address is required")
        return cleaned


class ShippingAgentUpdate(BaseModel):
    """Partial update payload for a shipping agent record."""

    name: str | None = Field(default=None, min_length=1, max_length=120)
    company: str | None = Field(default=None, max_length=150)
    shipping_line: str | None = Field(default=None, max_length=120)
    is_active: bool | None = None
    notes: str | None = None


class ShippingAgentRead(BaseModel):
    """Response DTO for a shipping agent directory record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    email: str
    company: str | None
    shipping_line: str | None
    last_emailed_at: datetime | None
    is_active: bool
    notes: str | None
    created_at: datetime
    updated_at: datetime


class StatusBreakdownItem(BaseModel):
    """Single slice in the Container Status Overview donut chart."""

    status: str
    count: int
    percentage: int


class PortStatusSummary(BaseModel):
    """Live port status metrics displayed in the right-hand dashboard card."""

    port_name: str
    containers_at_port: int
    expected_next_7_days: int
    agent_paused: bool
    worker_last_heartbeat: str | None = None


class DashboardOverview(BaseModel):
    """Aggregated payload powering the Soco Metal live dashboard."""

    total_containers: int
    created_this_month: int
    in_transit: int
    approaching_port: int
    at_port: int
    delivered: int
    delayed: int
    pending: int
    pending_or_delayed: int
    unread_alerts_count: int
    pending_review_count: int
    status_breakdown: list[StatusBreakdownItem]
    upcoming_arrivals: list[ContainerRead]
    port_status: PortStatusSummary


class SystemStatusRead(BaseModel):
    """Operational state shown in the Admin Settings page."""

    agent_paused: bool
    dry_run: bool
    dry_run_recipient: str
    sheet_provider: str
    email_provider: str
    llm_provider: str
    port_name: str
    worker_last_heartbeat: str | None = None


class PauseStateRequest(BaseModel):
    """Optional note when pausing or resuming automation."""

    reason: str | None = None


class DetailedHealthRead(BaseModel):
    """Extended operational health report including worker liveness and queue depth."""

    status: str
    database: str
    worker_status: str
    worker_last_heartbeat: str | None = None
    agent_paused: bool
    dry_run: bool
    pending_review_count: int
    unread_alerts_count: int


class DailySummaryResult(BaseModel):
    """Outcome metadata returned after sending the daily summary digest email."""

    delivered_to: str
    intended_to: str
    subject: str
    provider_message_id: str
    dry_run: bool
    total_containers: int
    upcoming_count: int
    pending_review_count: int
    unread_alerts_count: int
