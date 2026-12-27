"""Shipping agent directory CRUD routes."""

from fastapi import APIRouter, HTTPException, Response, status

from app import crud
from app.dependencies import AdminUserDep, CurrentUserDep, SessionDep
from app.models import ShippingAgent
from app.schemas import ShippingAgentCreate, ShippingAgentRead, ShippingAgentUpdate

router = APIRouter(prefix="/api/agents", tags=["agents"])


def _get_agent_or_404(session: SessionDep, agent_id: int) -> ShippingAgent:
    agent = crud.get_agent_by_id(session, agent_id)
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Shipping agent {agent_id} not found",
        )
    return agent


@router.get("", response_model=list[ShippingAgentRead], status_code=status.HTTP_200_OK)
def list_agents(session: SessionDep, _user: CurrentUserDep) -> list[ShippingAgentRead]:
    """List active shipping agents and their last emailed cooldown timestamps."""
    return [ShippingAgentRead.model_validate(a) for a in crud.list_active_agents(session)]


@router.post("", response_model=ShippingAgentRead, status_code=status.HTTP_201_CREATED)
def create_agent(
    payload: ShippingAgentCreate,
    session: SessionDep,
    _admin: AdminUserDep,
) -> ShippingAgentRead:
    """Add a new shipping agent directory entry (Admin only)."""
    agent = crud.create_agent(session, payload.model_dump())
    session.commit()
    session.refresh(agent)
    return ShippingAgentRead.model_validate(agent)


@router.patch("/{agent_id}", response_model=ShippingAgentRead, status_code=status.HTTP_200_OK)
def update_agent(
    agent_id: int,
    payload: ShippingAgentUpdate,
    session: SessionDep,
    _admin: AdminUserDep,
) -> ShippingAgentRead:
    """Update a shipping agent's details or active status (Admin only)."""
    agent = _get_agent_or_404(session, agent_id)
    changes = payload.model_dump(exclude_unset=True)
    if changes:
        crud.update_agent(session, agent, changes)
        session.commit()
        session.refresh(agent)
    return ShippingAgentRead.model_validate(agent)


@router.delete("/{agent_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_agent(
    agent_id: int,
    session: SessionDep,
    _admin: AdminUserDep,
) -> Response:
    """Soft-delete a shipping agent preserving container references (Admin only)."""
    agent = _get_agent_or_404(session, agent_id)
    crud.soft_delete_agent(session, agent)
    session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
