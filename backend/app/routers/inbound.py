"""Manual trigger route for executing one inbound inbox polling cycle."""

from fastapi import APIRouter, status

from app.config import get_settings
from app.dependencies import AdminUserDep, EmailProviderDep, LLMProviderDep, SessionDep
from app.schemas import InboundRunSummary
from app.services.inbound_agent import run_inbound_agent
from app.services.review_queue import make_validation_update_handler

router = APIRouter(prefix="/api/inbound", tags=["inbound"])


@router.post("/poll", response_model=InboundRunSummary, status_code=status.HTTP_200_OK)
def trigger_inbound_poll(
    session: SessionDep,
    email_provider: EmailProviderDep,
    llm_provider: LLMProviderDep,
    _admin: AdminUserDep,
) -> InboundRunSummary:
    """Poll unread emails, validate updates, queue risky ones, and apply safe ones."""
    settings = get_settings()
    return run_inbound_agent(
        session,
        email_provider,
        llm_provider,
        max_results=settings.inbound_max_messages_per_poll,
        update_handler=make_validation_update_handler(settings),
    )
