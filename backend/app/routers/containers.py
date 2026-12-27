"""Container CRUD, search/filter, CSV/Excel export, audit log, and manual sheet sync routes."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Query, Response, status

from app import crud
from app.dependencies import (
    AdminUserDep,
    CurrentUserDep,
    ExportUserDep,
    SessionDep,
    SheetProviderDep,
    get_container_or_404,
)
from app.models import Container
from app.schemas import AuditLogRead, ContainerCreate, ContainerRead, ContainerUpdate, SyncSummary
from app.services.containers import (
    create_container_with_audit,
    soft_delete_container_with_audit,
    to_container_read,
    update_container_with_audit,
)
from app.services.export import export_containers_csv, export_containers_excel
from app.services.sheet_sync import sync_sheet_and_db

router = APIRouter(prefix="/api/containers", tags=["containers"])
ContainerDep = Annotated[Container, Depends(get_container_or_404)]


@router.get("", response_model=list[ContainerRead], status_code=status.HTTP_200_OK)
def list_containers(
    session: SessionDep,
    _user: CurrentUserDep,
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
    locked_only: bool = Query(default=False),
) -> list[ContainerRead]:
    """Return active containers filtered by search text, status chip, or human lock."""
    containers = crud.search_active_containers(
        session,
        search=search,
        status_filter=status_filter,
        locked_only=locked_only,
    )
    return [to_container_read(c) for c in containers]


# WHY: Register `/export` before `/{container_id}` so FastAPI does not parse "export" as an int.
@router.get("/export", status_code=status.HTTP_200_OK)
def export_containers(
    session: SessionDep,
    _user: ExportUserDep,
    file_format: Literal["csv", "xlsx"] = Query(default="csv", alias="format"),
    search: str | None = Query(default=None),
    status_filter: str | None = Query(default=None, alias="status"),
) -> Response:
    """Download active containers as CSV or Excel `.xlsx` (Admin and Finance only)."""
    containers = crud.search_active_containers(
        session,
        search=search,
        status_filter=status_filter,
    )
    if file_format == "xlsx":
        payload = export_containers_excel(containers)
        return Response(
            content=payload,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": 'attachment; filename="containers-report.xlsx"'},
        )
    payload = export_containers_csv(containers)
    return Response(
        content=payload,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="containers-report.csv"'},
    )


@router.post("", response_model=ContainerRead, status_code=status.HTTP_201_CREATED)
def create_container(
    payload: ContainerCreate,
    session: SessionDep,
    admin: AdminUserDep,
) -> ContainerRead:
    """Create a new container record and write its initial audit log entry (Admin only)."""
    container = create_container_with_audit(session, payload, actor=f"user:{admin.email}")
    return to_container_read(container)


@router.post("/sync", response_model=SyncSummary, status_code=status.HTTP_200_OK)
def trigger_sheet_sync(
    session: SessionDep,
    provider: SheetProviderDep,
    _admin: AdminUserDep,
) -> SyncSummary:
    """Run one two-way synchronization cycle between PostgreSQL and the Sheet (Admin only)."""
    return sync_sheet_and_db(session, provider)


@router.get("/{container_id}", response_model=ContainerRead, status_code=status.HTTP_200_OK)
def get_container(container: ContainerDep, _user: CurrentUserDep) -> ContainerRead:
    """Fetch a single active container by primary key."""
    return to_container_read(container)


@router.patch("/{container_id}", response_model=ContainerRead, status_code=status.HTTP_200_OK)
def update_container(
    payload: ContainerUpdate,
    container: ContainerDep,
    session: SessionDep,
    admin: AdminUserDep,
) -> ContainerRead:
    """Partially update a container and append per-field audit log entries (Admin only)."""
    updated = update_container_with_audit(
        session,
        container,
        payload,
        actor=f"user:{admin.email}",
    )
    return to_container_read(updated)


@router.delete("/{container_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_container(
    container: ContainerDep,
    session: SessionDep,
    admin: AdminUserDep,
) -> Response:
    """Soft-delete a container so audit history remains intact (Admin only)."""
    soft_delete_container_with_audit(session, container, actor=f"user:{admin.email}")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{container_id}/audit", response_model=list[AuditLogRead])
def get_container_audit(
    container: ContainerDep,
    session: SessionDep,
    _user: CurrentUserDep,
) -> list[AuditLogRead]:
    """Return immutable audit log entries for a container, newest first."""
    entries = crud.list_audit_logs_for_entity(
        session,
        entity_type="container",
        entity_id=container.id,
    )
    return [AuditLogRead.model_validate(entry) for entry in entries]
