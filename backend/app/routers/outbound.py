"""Manual trigger route for executing the outbound inquiry agent."""

from fastapi import APIRouter, status

from app.dependencies import AdminUserDep, EmailProviderDep, SessionDep
from app.schemas import OutboundRunSummary
from app.services.outbound_agent import run_outbound_agent

router = APIRouter(prefix="/api/outbound", tags=["outbound"])


@router.post("/run", response_model=OutboundRunSummary, status_code=status.HTTP_200_OK)
def trigger_outbound_agent(
    session: SessionDep,
    email_provider: EmailProviderDep,
    _admin: AdminUserDep,
) -> OutboundRunSummary:
    """Execute one outbound inquiry cycle using current settings (Admin only)."""
    return run_outbound_agent(session, email_provider)
