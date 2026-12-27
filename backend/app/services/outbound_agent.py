"""Outbound inquiry agent service.

Execution flow:
1. Select active containers that are not Delivered, not locked_by_human, have an agent_email,
   and have not been checked within `outbound_stale_hours`.
2. Group eligible containers by normalized `agent_email`.
3. Skip agents marked inactive (`ShippingAgent.is_active=False`) or emailed within the
   `agent_cooldown_hours` window (checked across both `shipping_agents` and `containers`).
4. Route delivery to `dry_run_recipient` when `DRY_RUN=true` (fail closed if blank).
5. Render Jinja2 text/HTML inquiry listing container no and BL no in the subject.
6. Send via EmailProvider, persist EmailMessage + container/agent `last_emailed` timestamps
   + immutable `audit_log` rows, and commit per agent so one failure cannot undo sent emails.
"""

import logging
from collections import defaultdict
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from app import crud
from app.config import Settings, get_settings
from app.models import Container, ContainerStatus, EmailDirection, ShippingAgent, utc_now
from app.providers.base import EmailProvider
from app.schemas import OutboundRunSummary, SentEmailPreview
from app.services.audit import record_field_changes
from app.services.email_templates import render_outbound_inquiry

logger = logging.getLogger(__name__)
OUTBOUND_AGENT_ACTOR = "outbound_agent"


def _as_utc(value: datetime | None) -> datetime | None:
    # WHY: SQLite strips timezone offsets on round-trip; normalize to UTC before subtraction.
    if value is None:
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def _resolve_recipient(intended_email: str, settings: Settings) -> str:
    if not settings.dry_run:
        return intended_email
    recipient = settings.dry_run_recipient.strip()
    if not recipient:
        raise ValueError("DRY_RUN_RECIPIENT must be configured when DRY_RUN=true")
    return recipient


def select_eligible_containers(
    session: Session,
    *,
    stale_hours: int,
    now: datetime,
) -> tuple[list[Container], int, int]:
    """Return `(eligible, skipped_locked, skipped_no_agent)` for outbound inquiry."""
    cutoff = now - timedelta(hours=stale_hours)
    eligible: list[Container] = []
    skipped_locked = 0
    skipped_no_agent = 0

    for container in crud.list_active_containers(session):
        if container.status == ContainerStatus.DELIVERED.value:
            continue
        if container.locked_by_human:
            skipped_locked += 1
            continue
        if not container.agent_email or not container.agent_email.strip():
            skipped_no_agent += 1
            continue
        last_checked = _as_utc(container.last_checked)
        if last_checked is not None and last_checked > cutoff:
            continue
        eligible.append(container)

    return eligible, skipped_locked, skipped_no_agent


def group_containers_by_agent(containers: Sequence[Container]) -> dict[str, list[Container]]:
    """Group containers by lowercase trimmed `agent_email` in deterministic order."""
    grouped: dict[str, list[Container]] = defaultdict(list)
    for container in containers:
        assert container.agent_email is not None
        grouped[container.agent_email.strip().lower()].append(container)
    return {
        email: sorted(items, key=lambda c: c.container_no)
        for email, items in sorted(grouped.items())
    }


def _is_within_cooldown(
    session: Session,
    agent_email: str,
    *,
    cooldown_hours: int,
    now: datetime,
) -> bool:
    latest = _as_utc(crud.get_latest_outbound_time_for_agent(session, agent_email))
    if latest is None:
        return False
    return latest > (now - timedelta(hours=cooldown_hours))


def _record_group_sent(
    session: Session,
    *,
    agent: ShippingAgent | None,
    containers: Sequence[Container],
    provider_message_id: str,
    thread_id: str,
    from_email: str,
    delivered_to: str,
    subject: str,
    body_text: str,
    now: datetime,
) -> None:
    crud.create_email_message(
        session,
        {
            "provider_message_id": provider_message_id,
            "thread_id": thread_id,
            "direction": EmailDirection.OUTBOUND.value,
            "from_email": from_email,
            "to_email": delivered_to,
            "subject": subject,
            "body_text": body_text,
            "has_attachments": False,
            "container_ids": [c.id for c in containers],
            "processed_at": now,
        },
    )
    for container in containers:
        old_emailed = container.last_emailed
        container.last_emailed = now
        record_field_changes(
            session,
            entity_type="container",
            entity_id=container.id,
            container_no=container.container_no,
            old_values={"last_emailed": old_emailed},
            new_values={"last_emailed": now},
            actor=OUTBOUND_AGENT_ACTOR,
            source_email_id=provider_message_id,
        )
    if agent is not None:
        agent.last_emailed_at = now
    # WHY: Commit per agent so a later delivery failure cannot roll back already-sent records.
    session.commit()


def _send_and_record_group(
    session: Session,
    email_provider: EmailProvider,
    *,
    agent_email: str,
    agent: ShippingAgent | None,
    containers: Sequence[Container],
    settings: Settings,
    now: datetime,
) -> SentEmailPreview:
    delivered_to = _resolve_recipient(agent_email, settings)
    subject, body_text, body_html = render_outbound_inquiry(
        containers,
        agent_name=agent.name if agent is not None else None,
        intended_email=agent_email,
        company_name=settings.company_name,
        dry_run=settings.dry_run,
    )
    result = email_provider.send_email(
        to_email=delivered_to,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        from_email=settings.sender_email,
        intended_to=agent_email,
        dry_run=settings.dry_run,
    )
    _record_group_sent(
        session,
        agent=agent,
        containers=containers,
        provider_message_id=result.provider_message_id,
        thread_id=result.thread_id,
        from_email=settings.sender_email,
        delivered_to=delivered_to,
        subject=subject,
        body_text=body_text,
        now=now,
    )
    return SentEmailPreview(
        intended_agent_email=agent_email,
        delivered_to=delivered_to,
        subject=subject,
        container_nos=[c.container_no for c in containers],
        provider_message_id=result.provider_message_id,
        thread_id=result.thread_id,
        dry_run=settings.dry_run,
    )


def run_outbound_agent(
    session: Session,
    email_provider: EmailProvider,
    *,
    settings: Settings | None = None,
    now: datetime | None = None,
) -> OutboundRunSummary:
    """Select stale containers, group by agent, enforce cooldown/DRY_RUN, and send inquiries."""
    cfg = settings or get_settings()
    current_time = _as_utc(now) or utc_now()
    assert current_time is not None

    eligible, skipped_locked, skipped_no_agent = select_eligible_containers(
        session, stale_hours=cfg.outbound_stale_hours, now=current_time
    )
    summary = OutboundRunSummary(
        skipped_locked=skipped_locked,
        skipped_no_agent=skipped_no_agent,
        dry_run=cfg.dry_run,
    )
    for agent_email, containers in group_containers_by_agent(eligible).items():
        agent = crud.get_agent_by_email(session, agent_email)
        if agent is not None and not agent.is_active:
            summary.skipped_inactive_agent += 1
            continue
        if _is_within_cooldown(
            session, agent_email, cooldown_hours=cfg.agent_cooldown_hours, now=current_time
        ):
            summary.skipped_cooldown += 1
            continue
        # Fail closed on misconfigured DRY_RUN_RECIPIENT before entering per-agent error swallow.
        _resolve_recipient(agent_email, cfg)
        try:
            preview = _send_and_record_group(
                session,
                email_provider,
                agent_email=agent_email,
                agent=agent,
                containers=containers,
                settings=cfg,
                now=current_time,
            )
            summary.emails_sent += 1
            summary.containers_emailed += len(containers)
            summary.sent_previews.append(preview)
        except Exception:
            session.rollback()
            summary.failed_sends += 1
            logger.exception("Outbound inquiry failed", extra={"agent_email": agent_email})

    return summary
