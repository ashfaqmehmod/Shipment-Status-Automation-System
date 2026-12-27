"""Secret-guarded serverless cron endpoints for Vercel Cron Jobs or external schedulers."""

import hmac
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, status

from app.config import get_settings
from app.dependencies import EmailProviderDep, LLMProviderDep, SessionDep, SheetProviderDep
from app.schemas import DailySummaryResult, InboundRunSummary, OutboundRunSummary, SyncSummary
from app.services.daily_summary import send_daily_summary_email
from app.services.inbound_agent import run_inbound_agent
from app.services.outbound_agent import run_outbound_agent
from app.services.review_queue import make_validation_update_handler
from app.services.sheet_sync import sync_sheet_and_db
from app.worker.scheduler import is_agent_paused, record_heartbeat

router = APIRouter(prefix="/api/cron", tags=["cron"])


def verify_cron_secret(
    authorization: Annotated[str | None, Header()] = None,
) -> None:
    """Validate `Authorization: Bearer <CRON_SECRET>` using constant-time comparison."""
    secret = get_settings().cron_secret.strip()
    if not secret:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="CRON_SECRET is not configured",
        )
    expected = f"Bearer {secret}"
    if not authorization or not hmac.compare_digest(authorization, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid cron authorization token",
        )


CronGuardDep = Annotated[None, Depends(verify_cron_secret)]


@router.get("/sheet-sync", response_model=SyncSummary | dict[str, str])
def cron_sheet_sync(
    session: SessionDep,
    sheet_provider: SheetProviderDep,
    _guard: CronGuardDep,
) -> SyncSummary | dict[str, str]:
    """Run one two-way sheet sync cycle if automation is not paused."""
    record_heartbeat(session)
    if is_agent_paused(session):
        return {"status": "skipped", "reason": "agent_paused"}
    return sync_sheet_and_db(session, sheet_provider)


@router.get("/outbound", response_model=OutboundRunSummary | dict[str, str])
def cron_outbound(
    session: SessionDep,
    email_provider: EmailProviderDep,
    _guard: CronGuardDep,
) -> OutboundRunSummary | dict[str, str]:
    """Run one outbound inquiry cycle if automation is not paused."""
    record_heartbeat(session)
    if is_agent_paused(session):
        return {"status": "skipped", "reason": "agent_paused"}
    return run_outbound_agent(session, email_provider)


@router.get("/inbound", response_model=InboundRunSummary | dict[str, str])
def cron_inbound(
    session: SessionDep,
    email_provider: EmailProviderDep,
    llm_provider: LLMProviderDep,
    _guard: CronGuardDep,
) -> InboundRunSummary | dict[str, str]:
    """Poll unread emails and route updates through validation/Review Queue."""
    record_heartbeat(session)
    if is_agent_paused(session):
        return {"status": "skipped", "reason": "agent_paused"}
    settings = get_settings()
    return run_inbound_agent(
        session,
        email_provider,
        llm_provider,
        max_results=settings.inbound_max_messages_per_poll,
        update_handler=make_validation_update_handler(settings),
    )


@router.get("/daily-summary", response_model=DailySummaryResult | dict[str, str])
def cron_daily_summary(
    session: SessionDep,
    email_provider: EmailProviderDep,
    _guard: CronGuardDep,
) -> DailySummaryResult | dict[str, str]:
    """Send daily shipment summary digest email if automation is not paused."""
    record_heartbeat(session)
    if is_agent_paused(session):
        return {"status": "skipped", "reason": "agent_paused"}
    return send_daily_summary_email(session, email_provider)
