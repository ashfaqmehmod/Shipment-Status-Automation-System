"""Business logic for container mutations with transactional audit logging."""

from datetime import date

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import crud
from app.models import Container
from app.schemas import ContainerCreate, ContainerRead, ContainerUpdate, compute_days_to_port
from app.services.audit import record_field_changes


def to_container_read(container: Container, *, today: date | None = None) -> ContainerRead:
    """Serialize an ORM Container into ContainerRead including computed days_to_port."""
    dto = ContainerRead.model_validate(container)
    return dto.model_copy(update={"days_to_port": compute_days_to_port(dto.eta, dto.status, today)})


def create_container_with_audit(
    session: Session,
    payload: ContainerCreate,
    *,
    actor: str = "api",
) -> Container:
    """Create a container and record its initial audit event in one transaction."""
    try:
        container = crud.create_container(session, payload.model_dump())
        record_field_changes(
            session,
            entity_type="container",
            entity_id=container.id,
            container_no=container.container_no,
            old_values={},
            new_values={"created": container.container_no, "status": container.status},
            actor=actor,
        )
        session.commit()
    except IntegrityError:
        # WHY: Clear the failed transaction immediately so callers reusing the session stay healthy.
        session.rollback()
        raise
    session.refresh(container)
    return container


def update_container_with_audit(
    session: Session,
    container: Container,
    payload: ContainerUpdate,
    *,
    actor: str = "api",
    source_email_id: str | None = None,
) -> Container:
    """Apply partial updates and record per-field audit rows atomically."""
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        return container
    old_values = {field_name: getattr(container, field_name) for field_name in changes}
    crud.update_container(session, container, changes)
    record_field_changes(
        session,
        entity_type="container",
        entity_id=container.id,
        container_no=container.container_no,
        old_values=old_values,
        new_values=changes,
        actor=actor,
        source_email_id=source_email_id,
    )
    session.commit()
    session.refresh(container)
    return container


def soft_delete_container_with_audit(
    session: Session,
    container: Container,
    *,
    actor: str = "api",
) -> None:
    """Soft-delete a container and record the deletion event atomically."""
    crud.soft_delete_container(session, container)
    record_field_changes(
        session,
        entity_type="container",
        entity_id=container.id,
        container_no=container.container_no,
        old_values={"deleted_at": None},
        new_values={"deleted_at": container.deleted_at},
        actor=actor,
    )
    session.commit()
