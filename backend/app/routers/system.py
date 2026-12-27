"""Operational system status and pause/resume automation controls."""

from fastapi import APIRouter, status

from app import crud
from app.config import get_settings
from app.dependencies import AdminUserDep, CurrentUserDep, EmailProviderDep, SessionDep
from app.models import utc_now
from app.schemas import DailySummaryResult, PauseStateRequest, SystemStatusRead
from app.services.daily_summary import send_daily_summary_email

router = APIRouter(prefix="/api/system", tags=["system"])


def _build_status(session: SessionDep) -> SystemStatusRead:
    settings = get_settings()
    paused_state = crud.get_system_state(session, "agent_paused")
    agent_paused = (
        bool(paused_state.value.get("paused", False))
        if paused_state and paused_state.value
        else False
    )
    hb_state = crud.get_system_state(session, "worker_last_heartbeat")
    heartbeat = (
        str(hb_state.value.get("timestamp"))
        if hb_state and hb_state.value and hb_state.value.get("timestamp")
        else None
    )
    return SystemStatusRead(
        agent_paused=agent_paused,
        dry_run=settings.dry_run,
        dry_run_recipient=settings.dry_run_recipient,
        sheet_provider=settings.sheet_provider,
        email_provider=settings.email_provider,
        llm_provider=settings.llm_provider,
        port_name=settings.port_name,
        worker_last_heartbeat=heartbeat,
    )


@router.get("/status", response_model=SystemStatusRead, status_code=status.HTTP_200_OK)
def get_system_status(session: SessionDep, _user: CurrentUserDep) -> SystemStatusRead:
    """Return current automation mode, provider config, and worker heartbeat."""
    return _build_status(session)


@router.post("/pause", response_model=SystemStatusRead, status_code=status.HTTP_200_OK)
def pause_automation(
    payload: PauseStateRequest,
    session: SessionDep,
    admin: AdminUserDep,
) -> SystemStatusRead:
    """Pause background sheet sync, outbound, and inbound worker jobs (Admin only)."""
    crud.upsert_system_state(
        session,
        "agent_paused",
        {"paused": True, "reason": payload.reason, "at": utc_now().isoformat()},
        updated_by=f"user:{admin.email}",
    )
    session.commit()
    return _build_status(session)


@router.post("/resume", response_model=SystemStatusRead, status_code=status.HTTP_200_OK)
def resume_automation(session: SessionDep, admin: AdminUserDep) -> SystemStatusRead:
    """Resume background worker jobs (Admin only)."""
    crud.upsert_system_state(
        session,
        "agent_paused",
        {"paused": False, "at": utc_now().isoformat()},
        updated_by=f"user:{admin.email}",
    )
    session.commit()
    return _build_status(session)


@router.post("/daily-summary", response_model=DailySummaryResult, status_code=status.HTTP_200_OK)
def trigger_daily_summary(
    session: SessionDep,
    email_provider: EmailProviderDep,
    _admin: AdminUserDep,
) -> DailySummaryResult:
    """Send the daily shipment summary digest email immediately (Admin only)."""
    return send_daily_summary_email(session, email_provider)
