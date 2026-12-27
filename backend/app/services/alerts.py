"""Shipment alert generation and acknowledgement service."""

from datetime import date

from sqlalchemy.orm import Session

from app import crud
from app.config import Settings
from app.models import Alert, AlertSeverity, AlertType, Container, ContainerStatus
from app.schemas import AlertRead


def _build_delay_alert(
    session: Session,
    container: Container,
    old_status: str,
    old_eta: date | None,
) -> Alert | None:
    eta_slipped = old_eta is not None and container.eta is not None and container.eta > old_eta
    became_delayed = (
        container.status == ContainerStatus.DELAYED.value
        and old_status != ContainerStatus.DELAYED.value
    )
    if not eta_slipped and not became_delayed:
        return None
    delay_days = (container.eta - old_eta).days if (old_eta and container.eta) else None
    if delay_days is not None and delay_days > 0:
        message = (
            f"Container {container.container_no} delayed by {delay_days} days "
            f"(ETA: {container.eta})."
        )
        severity = AlertSeverity.CRITICAL.value if delay_days >= 7 else AlertSeverity.WARNING.value
    else:
        message = f"Container {container.container_no} is marked Delayed."
        severity = AlertSeverity.WARNING.value
    return crud.create_alert(
        session,
        {
            "container_id": container.id,
            "alert_type": AlertType.DELAYED.value,
            "severity": severity,
            "message": message,
            "metadata_json": {
                "old_status": old_status,
                "new_status": container.status,
                "old_eta": old_eta.isoformat() if old_eta else None,
                "new_eta": container.eta.isoformat() if container.eta else None,
                "delay_days": delay_days,
            },
        },
    )


def _build_approaching_alert(
    session: Session,
    container: Container,
    settings: Settings,
    ref_day: date,
) -> Alert | None:
    if container.status in {ContainerStatus.DELIVERED.value, ContainerStatus.AT_PORT.value}:
        return None
    if container.eta is None:
        return None
    days_remaining = (container.eta - ref_day).days
    if not (0 <= days_remaining <= settings.approaching_port_days):
        return None
    # WHY: Avoid spamming duplicate approaching-port alerts while an unread one is already open.
    if crud.has_unread_alert(
        session,
        container_id=container.id,
        alert_type=AlertType.APPROACHING_PORT.value,
    ):
        return None
    return crud.create_alert(
        session,
        {
            "container_id": container.id,
            "alert_type": AlertType.APPROACHING_PORT.value,
            "severity": AlertSeverity.WARNING.value,
            "message": (
                f"Container {container.container_no} is approaching port in "
                f"{days_remaining} days (ETA: {container.eta})."
            ),
            "metadata_json": {"days_remaining": days_remaining, "eta": container.eta.isoformat()},
        },
    )


def generate_alerts_for_change(
    session: Session,
    *,
    container: Container,
    old_status: str,
    old_eta: date | None,
    settings: Settings,
    today: date | None = None,
) -> list[Alert]:
    """Create alerts for arrival, in-transit transition, delay, and approaching port."""
    ref_day = today or date.today()
    created: list[Alert] = []

    if (
        container.status == ContainerStatus.AT_PORT.value
        and old_status != ContainerStatus.AT_PORT.value
    ):
        created.append(
            crud.create_alert(
                session,
                {
                    "container_id": container.id,
                    "alert_type": AlertType.ARRIVED_AT_PORT.value,
                    "severity": AlertSeverity.INFO.value,
                    "message": f"Container {container.container_no} has arrived at port.",
                    "metadata_json": {"old_status": old_status, "new_status": container.status},
                },
            )
        )

    if (
        container.status == ContainerStatus.IN_TRANSIT.value
        and old_status != ContainerStatus.IN_TRANSIT.value
    ):
        created.append(
            crud.create_alert(
                session,
                {
                    "container_id": container.id,
                    "alert_type": AlertType.IN_TRANSIT.value,
                    "severity": AlertSeverity.INFO.value,
                    "message": f"Container {container.container_no} is now in transit.",
                    "metadata_json": {"old_status": old_status, "new_status": container.status},
                },
            )
        )

    delay_alert = _build_delay_alert(session, container, old_status, old_eta)
    if delay_alert is not None:
        created.append(delay_alert)

    approaching_alert = _build_approaching_alert(session, container, settings, ref_day)
    if approaching_alert is not None:
        created.append(approaching_alert)

    return created


def acknowledge_alert(
    session: Session,
    alert: Alert,
    *,
    user_id: int | None = None,
) -> Alert:
    """Mark an alert as read and record the acknowledging user."""
    alert.is_read = True
    if user_id is not None:
        alert.acknowledged_by = user_id
    session.commit()
    session.refresh(alert)
    return alert


def to_alert_read(session: Session, alert: Alert) -> AlertRead:
    """Serialize an Alert ORM row with its container number."""
    container = session.get(Container, alert.container_id)
    return AlertRead(
        id=alert.id,
        container_id=alert.container_id,
        container_no=container.container_no if container else "UNKNOWN",
        alert_type=alert.alert_type,
        severity=alert.severity,
        message=alert.message,
        metadata_json=alert.metadata_json,
        is_read=alert.is_read,
        acknowledged_by=alert.acknowledged_by,
        created_at=alert.created_at,
    )
