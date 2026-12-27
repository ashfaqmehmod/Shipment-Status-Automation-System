"""Aggregated dashboard overview metrics matching the Soco Metal live dashboard."""

from collections import Counter
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import crud
from app.config import Settings
from app.models import Alert, ContainerStatus, ReviewQueueItem, ReviewStatus
from app.schemas import DashboardOverview, PortStatusSummary, StatusBreakdownItem
from app.services.containers import to_container_read

_DONUT_ORDER: tuple[str, ...] = (
    ContainerStatus.IN_TRANSIT.value,
    ContainerStatus.APPROACHING_PORT.value,
    ContainerStatus.AT_PORT.value,
    ContainerStatus.DELAYED.value,
    ContainerStatus.DELIVERED.value,
    ContainerStatus.PENDING.value,
)


def _percentage(count: int, total: int) -> int:
    if total == 0:
        return 0
    return round((count / total) * 100)


def _read_system_flags(session: Session) -> tuple[bool, str | None]:
    paused_state = crud.get_system_state(session, "agent_paused")
    agent_paused = (
        bool(paused_state.value.get("paused", False))
        if paused_state and paused_state.value
        else False
    )
    heartbeat_state = crud.get_system_state(session, "worker_last_heartbeat")
    heartbeat = (
        str(heartbeat_state.value.get("timestamp"))
        if heartbeat_state and heartbeat_state.value and heartbeat_state.value.get("timestamp")
        else None
    )
    return agent_paused, heartbeat


def build_dashboard_overview(
    session: Session,
    *,
    settings: Settings,
    today: date | None = None,
) -> DashboardOverview:
    """Compute KPI cards, donut breakdown, upcoming 10d arrivals, and live port status."""
    ref_day = today or date.today()
    containers = crud.list_active_containers(session)
    total = len(containers)
    counts = Counter(c.status for c in containers)

    created_this_month = sum(
        1
        for c in containers
        if c.created_at is not None
        and c.created_at.year == ref_day.year
        and c.created_at.month == ref_day.month
    )
    in_transit = counts.get(ContainerStatus.IN_TRANSIT.value, 0)
    approaching_port = counts.get(ContainerStatus.APPROACHING_PORT.value, 0)
    at_port = counts.get(ContainerStatus.AT_PORT.value, 0)
    delivered = counts.get(ContainerStatus.DELIVERED.value, 0)
    delayed = counts.get(ContainerStatus.DELAYED.value, 0)
    pending = counts.get(ContainerStatus.PENDING.value, 0)

    breakdown = [
        StatusBreakdownItem(
            status=label,
            count=counts.get(label, 0),
            percentage=_percentage(counts.get(label, 0), total),
        )
        for label in _DONUT_ORDER
    ]

    ten_days_out = ref_day + timedelta(days=10)
    seven_days_out = ref_day + timedelta(days=7)
    upcoming = [
        to_container_read(c, today=ref_day)
        for c in containers
        if c.status != ContainerStatus.DELIVERED.value
        and c.eta is not None
        and ref_day <= c.eta <= ten_days_out
    ]
    upcoming.sort(key=lambda item: (item.eta or date.max, item.container_no))

    expected_next_7_days = sum(
        1
        for c in containers
        if c.status not in {ContainerStatus.DELIVERED.value, ContainerStatus.AT_PORT.value}
        and c.eta is not None
        and ref_day <= c.eta <= seven_days_out
    )
    unread_alerts = int(
        session.scalar(select(func.count(Alert.id)).where(Alert.is_read.is_(False))) or 0
    )
    pending_reviews = int(
        session.scalar(
            select(func.count(ReviewQueueItem.id)).where(
                ReviewQueueItem.status == ReviewStatus.PENDING.value
            )
        )
        or 0
    )
    agent_paused, heartbeat = _read_system_flags(session)

    return DashboardOverview(
        total_containers=total,
        created_this_month=created_this_month,
        in_transit=in_transit,
        approaching_port=approaching_port,
        at_port=at_port,
        delivered=delivered,
        delayed=delayed,
        pending=pending,
        pending_or_delayed=pending + delayed,
        unread_alerts_count=unread_alerts,
        pending_review_count=pending_reviews,
        status_breakdown=breakdown,
        upcoming_arrivals=upcoming,
        port_status=PortStatusSummary(
            port_name=settings.port_name,
            containers_at_port=at_port,
            expected_next_7_days=expected_next_7_days,
            agent_paused=agent_paused,
            worker_last_heartbeat=heartbeat,
        ),
    )
