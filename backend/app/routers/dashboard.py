"""Aggregated dashboard overview route."""

from fastapi import APIRouter, status

from app.config import get_settings
from app.dependencies import CurrentUserDep, SessionDep
from app.schemas import DashboardOverview
from app.services.dashboard import build_dashboard_overview

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/overview", response_model=DashboardOverview, status_code=status.HTTP_200_OK)
def get_dashboard_overview(
    session: SessionDep,
    _user: CurrentUserDep,
) -> DashboardOverview:
    """Return KPI counts, status donut data, upcoming arrivals, and port status."""
    return build_dashboard_overview(session, settings=get_settings())
