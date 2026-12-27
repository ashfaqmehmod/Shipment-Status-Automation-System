"""Daily operations digest email service."""

from datetime import date, datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy.orm import Session

from app import crud
from app.config import Settings, get_settings
from app.models import EmailDirection, ReviewStatus, utc_now
from app.providers.base import EmailProvider
from app.schemas import DailySummaryResult
from app.services.dashboard import build_dashboard_overview

_TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "worker" / "templates"
_TEXT_ENV = Environment(
    loader=FileSystemLoader(str(_TEMPLATES_DIR)),
    autoescape=False,
    trim_blocks=True,
    lstrip_blocks=True,
)
_HTML_ENV = Environment(
    loader=FileSystemLoader(str(_TEMPLATES_DIR)),
    autoescape=select_autoescape(["html", "xml"]),
    trim_blocks=True,
    lstrip_blocks=True,
)


def _resolve_summary_recipient(settings: Settings) -> tuple[str, str]:
    intended = settings.daily_summary_recipient.strip()
    if not settings.dry_run:
        if not intended:
            raise ValueError("DAILY_SUMMARY_RECIPIENT must be configured when DRY_RUN=false")
        return intended, intended
    dry_target = settings.dry_run_recipient.strip()
    if not dry_target:
        raise ValueError("DRY_RUN_RECIPIENT must be configured when DRY_RUN=true")
    return intended or dry_target, dry_target


def send_daily_summary_email(
    session: Session,
    email_provider: EmailProvider,
    *,
    settings: Settings | None = None,
    today: date | None = None,
    now: datetime | None = None,
) -> DailySummaryResult:
    """Build KPI snapshot, render Jinja2 digest, send via EmailProvider, and record state."""
    cfg = settings or get_settings()
    ref_day = today or date.today()
    timestamp = now or utc_now()
    intended_to, delivered_to = _resolve_summary_recipient(cfg)

    overview = build_dashboard_overview(session, settings=cfg, today=ref_day)
    pending_reviews = crud.list_review_items(session, status_filter=ReviewStatus.PENDING.value)
    unread_alerts = crud.list_alerts(session, unread_only=True, limit=25)

    prefix = "[DRY RUN] " if cfg.dry_run else ""
    subject = f"{prefix}Daily Shipment Summary — {ref_day.isoformat()}"
    context = {
        "company_name": cfg.company_name,
        "report_date": ref_day.isoformat(),
        "overview": overview,
        "pending_reviews": pending_reviews,
        "unread_alerts": unread_alerts,
        "intended_email": intended_to,
        "dry_run": cfg.dry_run,
    }
    body_text = _TEXT_ENV.get_template("daily_summary.txt.j2").render(**context).strip()
    body_html = _HTML_ENV.get_template("daily_summary.html.j2").render(**context).strip()

    sent = email_provider.send_email(
        to_email=delivered_to,
        subject=subject,
        body_text=body_text,
        body_html=body_html,
        from_email=cfg.sender_email,
        intended_to=intended_to,
        dry_run=cfg.dry_run,
    )
    crud.create_email_message(
        session,
        {
            "provider_message_id": sent.provider_message_id,
            "thread_id": sent.thread_id,
            "direction": EmailDirection.OUTBOUND.value,
            "from_email": cfg.sender_email,
            "to_email": delivered_to,
            "subject": subject,
            "body_text": body_text,
            "has_attachments": False,
            "processed_at": timestamp,
        },
    )
    crud.upsert_system_state(
        session,
        "last_daily_summary_at",
        {"timestamp": timestamp.isoformat(), "delivered_to": delivered_to},
        updated_by="daily_summary",
    )
    session.commit()
    return DailySummaryResult(
        delivered_to=delivered_to,
        intended_to=intended_to,
        subject=subject,
        provider_message_id=sent.provider_message_id,
        dry_run=cfg.dry_run,
        total_containers=overview.total_containers,
        upcoming_count=len(overview.upcoming_arrivals),
        pending_review_count=len(pending_reviews),
        unread_alerts_count=len(unread_alerts),
    )
