"""Service health check endpoints for load balancers and operational monitoring."""

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import func, select, text

from app import crud
from app.config import get_settings
from app.dependencies import SessionDep
from app.models import Alert, ReviewQueueItem, ReviewStatus
from app.schemas import DetailedHealthRead

router = APIRouter(prefix="/api", tags=["health"])


def _evaluate_worker_status(
    *,
    heartbeat_raw: str | None,
    agent_paused: bool,
    stale_seconds: int,
) -> str:
    if agent_paused:
        return "paused"
    if not heartbeat_raw:
        return "unknown"
    try:
        parsed = datetime.fromisoformat(heartbeat_raw.replace("Z", "+00:00"))
        aware = parsed if parsed.tzinfo is not None else parsed.replace(tzinfo=UTC)
    except ValueError:
        return "unknown"
    age_seconds = (datetime.now(UTC) - aware.astimezone(UTC)).total_seconds()
    return "healthy" if age_seconds <= stale_seconds else "stale"


@router.get("/health", status_code=status.HTTP_200_OK)
def health_check(session: SessionDep) -> dict[str, str]:
    """Verify API and database connectivity."""
    try:
        session.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connectivity check failed",
        ) from exc
    return {"status": "ok", "database": "connected"}


@router.get("/health/detailed", response_model=DetailedHealthRead, status_code=status.HTTP_200_OK)
def detailed_health_check(session: SessionDep) -> DetailedHealthRead:
    """Report DB status, worker heartbeat freshness, pause state, and queue depths."""
    try:
        session.execute(text("SELECT 1"))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Database connectivity check failed",
        ) from exc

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
    worker_status = _evaluate_worker_status(
        heartbeat_raw=heartbeat,
        agent_paused=agent_paused,
        stale_seconds=settings.worker_heartbeat_stale_seconds,
    )
    pending_reviews = int(
        session.scalar(
            select(func.count(ReviewQueueItem.id)).where(
                ReviewQueueItem.status == ReviewStatus.PENDING.value
            )
        )
        or 0
    )
    unread_alerts = int(
        session.scalar(select(func.count(Alert.id)).where(Alert.is_read.is_(False))) or 0
    )
    return DetailedHealthRead(
        status="degraded" if worker_status == "stale" else "ok",
        database="connected",
        worker_status=worker_status,
        worker_last_heartbeat=heartbeat,
        agent_paused=agent_paused,
        dry_run=settings.dry_run,
        pending_review_count=pending_reviews,
        unread_alerts_count=unread_alerts,
    )
