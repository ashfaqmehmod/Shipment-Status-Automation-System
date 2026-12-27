"""Focused SQLAlchemy CRUD helpers enforcing soft-delete filtering."""

from collections.abc import Sequence
from datetime import datetime
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models import (
    Alert,
    AuditLog,
    Container,
    ContainerStatus,
    EmailDirection,
    EmailMessage,
    ReviewQueueItem,
    ShippingAgent,
    SystemState,
    User,
    utc_now,
)


def list_active_containers(session: Session) -> list[Container]:
    """Return all non-deleted containers ordered by container number."""
    stmt = (
        select(Container)
        .where(Container.deleted_at.is_(None))
        .order_by(Container.container_no.asc())
    )
    return list(session.scalars(stmt).all())


def get_container_by_id(session: Session, container_id: int) -> Container | None:
    """Return an active container by primary key, or None if missing/soft-deleted."""
    stmt = select(Container).where(
        Container.id == container_id,
        Container.deleted_at.is_(None),
    )
    return session.scalar(stmt)


def get_container_by_number(session: Session, container_no: str) -> Container | None:
    """Return an active container by normalized container number."""
    stmt = select(Container).where(
        Container.container_no == container_no.strip().upper(),
        Container.deleted_at.is_(None),
    )
    return session.scalar(stmt)


def create_container(session: Session, values: dict[str, Any]) -> Container:
    """Insert and flush a new container row within the current transaction."""
    container = Container(**values)
    session.add(container)
    session.flush()
    return container


def update_container(session: Session, container: Container, changes: dict[str, Any]) -> Container:
    """Apply attribute updates and flush within the current transaction."""
    for field_name, new_value in changes.items():
        setattr(container, field_name, new_value)
    session.flush()
    return container


def soft_delete_container(session: Session, container: Container) -> Container:
    """Mark a container as soft-deleted without destroying historical references."""
    container.deleted_at = utc_now()
    session.flush()
    return container


def create_audit_logs(session: Session, entries: Sequence[AuditLog]) -> list[AuditLog]:
    """Persist immutable audit log entries within the current transaction."""
    session.add_all(entries)
    session.flush()
    return list(entries)


def list_audit_logs_for_entity(
    session: Session,
    *,
    entity_type: str,
    entity_id: int,
    limit: int = 100,
) -> list[AuditLog]:
    """Return recent immutable audit entries for a single entity, newest first."""
    stmt = (
        select(AuditLog)
        .where(
            AuditLog.entity_type == entity_type,
            AuditLog.entity_id == entity_id,
        )
        .order_by(AuditLog.created_at.desc(), AuditLog.id.desc())
        .limit(limit)
    )
    return list(session.scalars(stmt).all())


def get_agent_by_email(session: Session, email: str) -> ShippingAgent | None:
    """Return an active shipping agent matching email case-insensitively."""
    normalized = email.strip().lower()
    stmt = select(ShippingAgent).where(
        func.lower(ShippingAgent.email) == normalized,
        ShippingAgent.deleted_at.is_(None),
    )
    return session.scalar(stmt)


def create_agent(session: Session, values: dict[str, Any]) -> ShippingAgent:
    """Insert and flush a new shipping agent directory record."""
    agent = ShippingAgent(**values)
    session.add(agent)
    session.flush()
    return agent


def create_email_message(session: Session, values: dict[str, Any]) -> EmailMessage:
    """Insert and flush an outbound or inbound EmailMessage log record."""
    message = EmailMessage(**values)
    session.add(message)
    session.flush()
    return message


def get_latest_outbound_time_for_agent(session: Session, agent_email: str) -> datetime | None:
    """Return the newest outbound timestamp across ShippingAgent and active containers."""
    normalized = agent_email.strip().lower()
    agent = get_agent_by_email(session, normalized)
    agent_ts = agent.last_emailed_at if agent is not None else None
    container_stmt = select(func.max(Container.last_emailed)).where(
        func.lower(Container.agent_email) == normalized,
        Container.deleted_at.is_(None),
    )
    container_ts = session.scalar(container_stmt)
    candidates = [ts for ts in (agent_ts, container_ts) if ts is not None]
    return max(candidates) if candidates else None


def get_email_message_by_provider_id(
    session: Session,
    provider_message_id: str,
) -> EmailMessage | None:
    """Return an existing EmailMessage by unique provider message ID for deduplication."""
    stmt = select(EmailMessage).where(EmailMessage.provider_message_id == provider_message_id)
    return session.scalar(stmt)


def get_outbound_messages_by_thread_id(session: Session, thread_id: str) -> list[EmailMessage]:
    """Return outbound inquiries belonging to a given email thread ID."""
    stmt = select(EmailMessage).where(
        EmailMessage.thread_id == thread_id,
        EmailMessage.direction == EmailDirection.OUTBOUND.value,
    )
    return list(session.scalars(stmt).all())


def get_containers_by_ids(session: Session, container_ids: Sequence[int]) -> list[Container]:
    """Return active containers whose primary keys appear in `container_ids`."""
    if not container_ids:
        return []
    stmt = select(Container).where(
        Container.id.in_(container_ids),
        Container.deleted_at.is_(None),
    )
    return list(session.scalars(stmt).all())


def create_review_item(session: Session, values: dict[str, Any]) -> ReviewQueueItem:
    """Insert and flush a new flagged update in `review_queue`."""
    item = ReviewQueueItem(**values)
    session.add(item)
    session.flush()
    return item


def get_review_item_by_id(session: Session, item_id: int) -> ReviewQueueItem | None:
    """Fetch a review queue item by primary key."""
    return session.get(ReviewQueueItem, item_id)


def list_review_items(
    session: Session,
    *,
    status_filter: str | None = None,
    limit: int = 100,
) -> list[ReviewQueueItem]:
    """List review queue items, optionally filtered by status, newest first."""
    stmt = select(ReviewQueueItem).order_by(
        ReviewQueueItem.created_at.desc(), ReviewQueueItem.id.desc()
    )
    if status_filter:
        stmt = stmt.where(ReviewQueueItem.status == status_filter)
    return list(session.scalars(stmt.limit(limit)).all())


def create_alert(session: Session, values: dict[str, Any]) -> Alert:
    """Insert and flush a new shipment alert."""
    alert = Alert(**values)
    session.add(alert)
    session.flush()
    return alert


def get_alert_by_id(session: Session, alert_id: int) -> Alert | None:
    """Fetch an alert record by primary key."""
    return session.get(Alert, alert_id)


def list_alerts(
    session: Session,
    *,
    unread_only: bool = False,
    limit: int = 50,
) -> list[Alert]:
    """List shipment alerts newest first, optionally restricting to unread items."""
    stmt = select(Alert).order_by(Alert.created_at.desc(), Alert.id.desc())
    if unread_only:
        stmt = stmt.where(Alert.is_read.is_(False))
    return list(session.scalars(stmt.limit(limit)).all())


def has_unread_alert(session: Session, *, container_id: int, alert_type: str) -> bool:
    """Return True if an unread alert of the given type already exists for the container."""
    stmt = (
        select(Alert.id)
        .where(
            Alert.container_id == container_id,
            Alert.alert_type == alert_type,
            Alert.is_read.is_(False),
        )
        .limit(1)
    )
    return session.scalar(stmt) is not None


def search_active_containers(
    session: Session,
    *,
    search: str | None = None,
    status_filter: str | None = None,
    locked_only: bool = False,
) -> list[Container]:
    """List active containers with optional search, status chip, and lock filters."""
    stmt = select(Container).where(Container.deleted_at.is_(None))
    if locked_only:
        stmt = stmt.where(Container.locked_by_human.is_(True))
    if status_filter:
        key = status_filter.strip().lower()
        if key == "pending_delayed":
            stmt = stmt.where(
                Container.status.in_([ContainerStatus.PENDING.value, ContainerStatus.DELAYED.value])
            )
        else:
            stmt = stmt.where(func.lower(Container.status) == key)
    if search and search.strip():
        pattern = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                Container.container_no.ilike(pattern),
                Container.bl_no.ilike(pattern),
                Container.shipping_line.ilike(pattern),
                Container.vessel.ilike(pattern),
                Container.origin.ilike(pattern),
                Container.agent_email.ilike(pattern),
            )
        )
    stmt = stmt.order_by(Container.eta.asc().nulls_last(), Container.container_no.asc())
    return list(session.scalars(stmt).all())


def list_active_agents(session: Session) -> list[ShippingAgent]:
    """Return all non-deleted shipping agents ordered by name."""
    stmt = (
        select(ShippingAgent)
        .where(ShippingAgent.deleted_at.is_(None))
        .order_by(ShippingAgent.name.asc())
    )
    return list(session.scalars(stmt).all())


def get_agent_by_id(session: Session, agent_id: int) -> ShippingAgent | None:
    """Return an active shipping agent by primary key."""
    stmt = select(ShippingAgent).where(
        ShippingAgent.id == agent_id,
        ShippingAgent.deleted_at.is_(None),
    )
    return session.scalar(stmt)


def update_agent(
    session: Session,
    agent: ShippingAgent,
    changes: dict[str, Any],
) -> ShippingAgent:
    """Apply partial updates to a shipping agent and flush."""
    for field_name, new_value in changes.items():
        setattr(agent, field_name, new_value)
    session.flush()
    return agent


def soft_delete_agent(session: Session, agent: ShippingAgent) -> ShippingAgent:
    """Soft-delete a shipping agent preserving container FK history."""
    agent.deleted_at = utc_now()
    agent.is_active = False
    session.flush()
    return agent


def get_user_by_email(session: Session, email: str) -> User | None:
    """Return an active user matching email case-insensitively."""
    stmt = select(User).where(
        func.lower(User.email) == email.strip().lower(),
        User.deleted_at.is_(None),
    )
    return session.scalar(stmt)


def get_user_by_id(session: Session, user_id: int) -> User | None:
    """Return an active user by primary key."""
    stmt = select(User).where(User.id == user_id, User.deleted_at.is_(None))
    return session.scalar(stmt)


def list_active_users(session: Session) -> list[User]:
    """Return all non-deleted dashboard users ordered by email."""
    stmt = select(User).where(User.deleted_at.is_(None)).order_by(User.email.asc())
    return list(session.scalars(stmt).all())


def count_users(session: Session) -> int:
    """Return count of non-deleted users for initial admin seeding."""
    stmt = select(func.count(User.id)).where(User.deleted_at.is_(None))
    return int(session.scalar(stmt) or 0)


def create_user(session: Session, values: dict[str, Any]) -> User:
    """Insert and flush a new dashboard user record."""
    user = User(**values)
    session.add(user)
    session.flush()
    return user


def get_system_state(session: Session, key: str) -> SystemState | None:
    """Read an operational flag row from `system_state`."""
    return session.get(SystemState, key)


def upsert_system_state(
    session: Session,
    key: str,
    value: dict[str, Any],
    *,
    updated_by: str,
) -> SystemState:
    """Insert or update an operational flag in `system_state`."""
    state = session.get(SystemState, key)
    if state is None:
        state = SystemState(key=key, value=value, updated_by=updated_by)
        session.add(state)
    else:
        state.value = value
        state.updated_by = updated_by
    session.flush()
    return state
