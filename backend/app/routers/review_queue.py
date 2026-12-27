"""HTTP routes for viewing, approving (with edits), and rejecting Review Queue items."""

from fastapi import APIRouter, HTTPException, Query, status

from app import crud
from app.dependencies import AdminUserDep, CurrentUserDep, SessionDep
from app.models import ReviewQueueItem
from app.schemas import ReviewApproveRequest, ReviewQueueRead, ReviewRejectRequest
from app.services.review_queue import (
    approve_review_item,
    reject_review_item,
    to_review_queue_read,
)

router = APIRouter(prefix="/api/review-queue", tags=["review-queue"])


def _get_item_or_404(session: SessionDep, item_id: int) -> ReviewQueueItem:
    item = crud.get_review_item_by_id(session, item_id)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Review item {item_id} not found",
        )
    return item


@router.get("", response_model=list[ReviewQueueRead], status_code=status.HTTP_200_OK)
def list_queue(
    session: SessionDep,
    _user: CurrentUserDep,
    status_filter: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=100, ge=1, le=500),
) -> list[ReviewQueueRead]:
    """List Review Queue items, optionally filtered by `pending`, `approved`, or `rejected`."""
    items = crud.list_review_items(session, status_filter=status_filter, limit=limit)
    return [to_review_queue_read(session, item) for item in items]


@router.post("/{item_id}/approve", response_model=ReviewQueueRead, status_code=status.HTTP_200_OK)
def approve_item(
    item_id: int,
    payload: ReviewApproveRequest,
    session: SessionDep,
    admin: AdminUserDep,
) -> ReviewQueueRead:
    """Approve a pending review item (applying optional human edits, Admin only)."""
    item = _get_item_or_404(session, item_id)
    try:
        updated = approve_review_item(
            session,
            item,
            payload,
            actor=f"user:{admin.email}",
            reviewer_id=admin.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return to_review_queue_read(session, updated)


@router.post("/{item_id}/reject", response_model=ReviewQueueRead, status_code=status.HTTP_200_OK)
def reject_item(
    item_id: int,
    payload: ReviewRejectRequest,
    session: SessionDep,
    admin: AdminUserDep,
) -> ReviewQueueRead:
    """Reject a pending review item without changing the container (Admin only)."""
    item = _get_item_or_404(session, item_id)
    try:
        updated = reject_review_item(
            session,
            item,
            resolution_notes=payload.resolution_notes,
            reviewer_id=admin.id,
        )
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return to_review_queue_read(session, updated)
