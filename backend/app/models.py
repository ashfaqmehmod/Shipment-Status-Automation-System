"""SQLAlchemy 2.0 ORM models for the Shipment Status Automation System."""

from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, JSONDict


def utc_now() -> datetime:
    """Return timezone-aware current UTC timestamp."""
    return datetime.now(UTC)


class ContainerStatus(StrEnum):
    """Lifecycle statuses allowed in both PostgreSQL and Google Sheets."""

    PENDING = "Pending"
    IN_TRANSIT = "In Transit"
    APPROACHING_PORT = "Approaching Port"
    AT_PORT = "At Port"
    DELIVERED = "Delivered"
    DELAYED = "Delayed"


class EmailDirection(StrEnum):
    OUTBOUND = "outbound"
    INBOUND = "inbound"


class ReviewStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class AlertType(StrEnum):
    APPROACHING_PORT = "approaching_port"
    ARRIVED_AT_PORT = "arrived_at_port"
    DELAYED = "delayed"
    IN_TRANSIT = "in_transit"


class AlertSeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class UserRole(StrEnum):
    ADMIN = "admin"
    FINANCE = "finance"
    VIEWER = "viewer"


class ShippingAgent(Base):
    """Directory of shipping agents and outbound cooldown state."""

    __tablename__ = "shipping_agents"
    __table_args__ = (
        # WHY: Partial unique index lets soft-deleted agents be re-created with the same email.
        Index(
            "uq_shipping_agents_active_email",
            "email",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    company: Mapped[str | None] = mapped_column(String(150), nullable=True)
    shipping_line: Mapped[str | None] = mapped_column(String(120), nullable=True)
    last_emailed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    containers: Mapped[list["Container"]] = relationship(back_populates="agent")


class Container(Base):
    """Core shipment container record synced two-way with Google Sheets."""

    __tablename__ = "containers"
    __table_args__ = (
        Index(
            "uq_containers_active_container_no",
            "container_no",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    container_no: Mapped[str] = mapped_column(String(32), nullable=False)
    bl_no: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    shipping_line: Mapped[str | None] = mapped_column(String(120), nullable=True)
    agent_email: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    agent_id: Mapped[int | None] = mapped_column(ForeignKey("shipping_agents.id"), nullable=True)
    vessel: Mapped[str | None] = mapped_column(String(150), nullable=True)
    origin: Mapped[str | None] = mapped_column(String(150), nullable=True)
    eta: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    status: Mapped[str] = mapped_column(
        String(32), nullable=False, default=ContainerStatus.PENDING.value, index=True
    )
    last_checked: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_emailed: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    source_email_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)
    locked_by_human: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    sheet_row_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # WHY: Stores the canonical column snapshot from the last completed sync so 3-way diffing
    # can tell whether DB, Sheet, or both changed since the last run.
    last_synced_snapshot: Mapped[dict[str, Any] | None] = mapped_column(JSONDict, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    agent: Mapped[ShippingAgent | None] = relationship(back_populates="containers")


class EmailMessage(Base):
    """Outbound inquiries and inbound replies used for deduplication and thread matching."""

    __tablename__ = "email_messages"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    provider_message_id: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    thread_id: Mapped[str | None] = mapped_column(String(255), nullable=True, index=True)
    direction: Mapped[str] = mapped_column(String(16), nullable=False)
    from_email: Mapped[str] = mapped_column(String(255), nullable=False)
    to_email: Mapped[str] = mapped_column(String(255), nullable=False)
    subject: Mapped[str] = mapped_column(String(500), nullable=False, default="")
    body_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    has_attachments: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    container_ids: Mapped[list[int] | None] = mapped_column(JSONDict, nullable=True)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    raw_llm_output: Mapped[dict[str, Any] | None] = mapped_column(JSONDict, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class User(Base):
    """Authenticated dashboard users with role-based access control."""

    __tablename__ = "users"
    __table_args__ = (
        Index(
            "uq_users_active_email",
            "email",
            unique=True,
            postgresql_where=text("deleted_at IS NULL"),
            sqlite_where=text("deleted_at IS NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(32), nullable=False, default=UserRole.VIEWER.value)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ReviewQueueItem(Base):
    """Flagged AI updates blocked from auto-write until reviewed by a human."""

    __tablename__ = "review_queue"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    container_id: Mapped[int] = mapped_column(ForeignKey("containers.id"), nullable=False)
    email_message_id: Mapped[int | None] = mapped_column(
        ForeignKey("email_messages.id"), nullable=True
    )
    proposed_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    proposed_eta: Mapped[date | None] = mapped_column(Date, nullable=True)
    proposed_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[Decimal | None] = mapped_column(Numeric(3, 2), nullable=True)
    reason: Mapped[str] = mapped_column(String(120), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24), nullable=False, default=ReviewStatus.PENDING.value, index=True
    )
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utc_now)


class Alert(Base):
    """Operational shipment alerts displayed on the dashboard and daily summary."""

    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    container_id: Mapped[int] = mapped_column(ForeignKey("containers.id"), nullable=False)
    alert_type: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(
        String(20), nullable=False, default=AlertSeverity.INFO.value
    )
    message: Mapped[str] = mapped_column(Text, nullable=False)
    # WHY: Avoid shadowing SQLAlchemy's reserved `Base.metadata` attribute on the Python class.
    metadata_json: Mapped[dict[str, Any] | None] = mapped_column(
        "metadata", JSONDict, nullable=True
    )
    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    acknowledged_by: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )


class AuditLog(Base):
    """Immutable append-only audit trail recording every field mutation."""

    __tablename__ = "audit_log"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    entity_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    entity_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)
    container_no: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    field_name: Mapped[str] = mapped_column(String(64), nullable=False)
    old_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    new_value: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_email_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    actor: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, index=True
    )


class SystemState(Base):
    """Key-value operational state (agent_paused, worker heartbeats, last sync timestamps)."""

    __tablename__ = "system_state"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict[str, Any] | None] = mapped_column(JSONDict, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now
    )
    updated_by: Mapped[str | None] = mapped_column(String(255), nullable=True)
