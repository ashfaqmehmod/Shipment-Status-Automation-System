"""HTTP routes for listing and acknowledging shipment alerts."""

from fastapi import APIRouter, HTTPException, Query, status

from app import crud
from app.dependencies import CurrentUserDep, ExportUserDep, SessionDep
from app.schemas import AlertRead
from app.services.alerts import acknowledge_alert, to_alert_read

router = APIRouter(prefix="/api/alerts", tags=["alerts"])


@router.get("", response_model=list[AlertRead], status_code=status.HTTP_200_OK)
def list_alerts_endpoint(
    session: SessionDep,
    _user: CurrentUserDep,
    unread_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
) -> list[AlertRead]:
    """List shipment alerts newest first, optionally returning unread alerts only."""
    alerts = crud.list_alerts(session, unread_only=unread_only, limit=limit)
    return [to_alert_read(session, alert) for alert in alerts]


@router.patch("/{alert_id}/read", response_model=AlertRead, status_code=status.HTTP_200_OK)
def mark_alert_read(
    alert_id: int,
    session: SessionDep,
    user: ExportUserDep,
) -> AlertRead:
    """Mark an alert as read/acknowledged (Admin and Finance)."""
    alert = crud.get_alert_by_id(session, alert_id)
    if alert is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Alert {alert_id} not found",
        )
    updated = acknowledge_alert(session, alert, user_id=user.id)
    return to_alert_read(session, updated)
