"""Inbound email polling, container matching, and strict LLM extraction service.

Execution flow:
1. Poll unread inbox messages via `EmailProvider.list_unread_messages()`.
2. Skip messages already recorded in `email_messages` (idempotent by `provider_message_id`).
3. Clean HTML/quoted reply chains/signatures and extract text from PDF/Excel/CSV/TXT attachments.
4. Match containers in priority order: thread_id -> subject (container/BL) -> body -> attachment.
5. Call `LLMProvider.extract_container_updates(...)` and validate strictly via Pydantic schema.
6. Persist `EmailMessage` (`raw_llm_output`, `container_ids`, `processed_at`). Do NOT write directly
   to `containers` or Google Sheets in Phase 3; Phase 4 plugs validation/Review Queue into
   `update_handler`.
7. Mark message read on success and commit per message so one failure never drops the batch.
"""

import logging
import re
from collections.abc import Callable
from datetime import UTC, datetime

from sqlalchemy.orm import Session

from app import crud
from app.models import Container, EmailDirection, EmailMessage, utc_now
from app.providers.base import EmailProvider, LLMProvider
from app.schemas import (
    InboundEmail,
    InboundRunSummary,
    LLMExtractionResult,
    ProcessedEmailSummary,
)
from app.services.attachment_parser import extract_attachments_text
from app.services.email_cleaner import clean_email_body

logger = logging.getLogger(__name__)
_CONTAINER_RE = re.compile(r"\b([A-Z]{4})[\s-]?(\d{6})[\s-]?(\d)\b")

UpdateHandler = Callable[[Session, EmailMessage, LLMExtractionResult], None]


def extract_container_numbers(text: str) -> list[str]:
    """Return unique normalized ISO 6346 container numbers found in arbitrary text."""
    seen: list[str] = []
    for prefix, middle, check in _CONTAINER_RE.findall(text.upper()):
        code = f"{prefix}{middle}{check}"
        if code not in seen:
            seen.append(code)
    return seen


def _match_text_against_containers(
    text: str,
    by_number: dict[str, Container],
    by_bl: dict[str, Container],
) -> list[Container]:
    if not text.strip():
        return []
    matched: list[Container] = []
    upper = text.upper()
    for code in extract_container_numbers(upper):
        container = by_number.get(code)
        if container is not None and container not in matched:
            matched.append(container)
    for bl_key, container in by_bl.items():
        if bl_key and bl_key in upper and container not in matched:
            matched.append(container)
    return matched


def _merge_matches(
    target: dict[int, Container],
    sources: list[str],
    found: list[Container],
    label: str,
) -> None:
    if not found:
        return
    if label not in sources:
        sources.append(label)
    for container in found:
        target.setdefault(container.id, container)


def match_containers_for_email(
    session: Session,
    *,
    email: InboundEmail,
    cleaned_body: str,
    attachment_text: str,
) -> tuple[list[Container], list[str]]:
    """Match an inbound email to active containers using thread, subject, body, and attachments."""
    active = crud.list_active_containers(session)
    by_number = {c.container_no.upper(): c for c in active}
    by_bl = {c.bl_no.strip().upper(): c for c in active if c.bl_no and c.bl_no.strip()}
    matched: dict[int, Container] = {}
    sources: list[str] = []

    if email.thread_id:
        thread_ids: set[int] = set()
        for outbound in crud.get_outbound_messages_by_thread_id(session, email.thread_id):
            thread_ids.update(outbound.container_ids or [])
        thread_matches = [c for c in active if c.id in thread_ids]
        _merge_matches(matched, sources, thread_matches, "thread_id")

    _merge_matches(
        matched,
        sources,
        _match_text_against_containers(email.subject, by_number, by_bl),
        "subject",
    )
    _merge_matches(
        matched,
        sources,
        _match_text_against_containers(cleaned_body, by_number, by_bl),
        "body",
    )
    _merge_matches(
        matched,
        sources,
        _match_text_against_containers(attachment_text, by_number, by_bl),
        "attachment",
    )
    return sorted(matched.values(), key=lambda c: c.container_no), sources


def _as_utc(value: datetime | None) -> datetime:
    if value is None:
        return utc_now()
    return value if value.tzinfo is not None else value.replace(tzinfo=UTC)


def process_inbound_email(
    session: Session,
    email: InboundEmail,
    *,
    llm_provider: LLMProvider,
    update_handler: UpdateHandler | None = None,
    now: datetime | None = None,
) -> ProcessedEmailSummary | None:
    """Clean, match, extract, and persist one inbound email; returns None if duplicate."""
    if crud.get_email_message_by_provider_id(session, email.provider_message_id) is not None:
        return None

    cleaned_body = clean_email_body(email.body_text, email.body_html)
    attachment_text, attachments_parsed = extract_attachments_text(email.attachments)
    matched, sources = match_containers_for_email(
        session,
        email=email,
        cleaned_body=cleaned_body,
        attachment_text=attachment_text,
    )
    known_codes = [c.container_no for c in matched]
    extraction = llm_provider.extract_container_updates(
        subject=email.subject,
        body_text=cleaned_body,
        attachment_text=attachment_text,
        known_containers=known_codes,
    )
    validated = LLMExtractionResult.model_validate(extraction.model_dump())

    record = crud.create_email_message(
        session,
        {
            "provider_message_id": email.provider_message_id,
            "thread_id": email.thread_id,
            "direction": EmailDirection.INBOUND.value,
            "from_email": email.from_email,
            "to_email": email.to_email,
            "subject": email.subject,
            "body_text": cleaned_body,
            "has_attachments": bool(email.attachments),
            "container_ids": [c.id for c in matched],
            "processed_at": _as_utc(now),
            "raw_llm_output": validated.model_dump(mode="json"),
        },
    )
    if update_handler is not None:
        update_handler(session, record, validated)
    session.commit()
    return ProcessedEmailSummary(
        provider_message_id=email.provider_message_id,
        thread_id=email.thread_id,
        matched_containers=known_codes,
        match_sources=sources,
        extracted_updates=validated.updates,
        attachments_parsed=attachments_parsed,
    )


def run_inbound_agent(
    session: Session,
    email_provider: EmailProvider,
    llm_provider: LLMProvider,
    *,
    max_results: int = 25,
    update_handler: UpdateHandler | None = None,
    now: datetime | None = None,
) -> InboundRunSummary:
    """Poll unread emails, process each atomically, and mark succeeded messages as read."""
    messages = email_provider.list_unread_messages(max_results=max_results)
    summary = InboundRunSummary(messages_fetched=len(messages))

    for message in messages:
        try:
            outcome = process_inbound_email(
                session,
                message,
                llm_provider=llm_provider,
                update_handler=update_handler,
                now=now,
            )
            if outcome is None:
                summary.messages_skipped_duplicate += 1
                continue
            email_provider.mark_as_read(message.provider_message_id)
            summary.messages_processed += 1
            if not outcome.matched_containers:
                summary.messages_unmatched += 1
            summary.updates_extracted += len(outcome.extracted_updates)
            summary.processed.append(outcome)
        except Exception:
            session.rollback()
            summary.failed_messages += 1
            logger.exception(
                "Failed to process inbound email",
                extra={"provider_message_id": message.provider_message_id},
            )
    return summary
