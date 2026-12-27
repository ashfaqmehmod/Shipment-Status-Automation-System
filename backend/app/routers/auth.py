"""Authentication and Admin user management routes."""

from fastapi import APIRouter, HTTPException, status

from app import crud
from app.config import get_settings
from app.dependencies import AdminUserDep, CurrentUserDep, SessionDep
from app.schemas import LoginRequest, TokenResponse, UserCreate, UserRead
from app.services.auth import authenticate_user, create_access_token, hash_password

router = APIRouter(prefix="/api", tags=["auth"])


@router.post("/auth/login", response_model=TokenResponse, status_code=status.HTTP_200_OK)
def login(payload: LoginRequest, session: SessionDep) -> TokenResponse:
    """Authenticate email/password and return a signed JWT bearer token."""
    user = authenticate_user(session, payload.email, payload.password)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password",
        )
    token = create_access_token(user, get_settings())
    return TokenResponse(access_token=token, user=UserRead.model_validate(user))


@router.get("/auth/me", response_model=UserRead, status_code=status.HTTP_200_OK)
def read_me(current_user: CurrentUserDep) -> UserRead:
    """Return the currently authenticated user profile."""
    return UserRead.model_validate(current_user)


@router.get("/users", response_model=list[UserRead], status_code=status.HTTP_200_OK)
def list_users(session: SessionDep, _admin: AdminUserDep) -> list[UserRead]:
    """List active dashboard users (Admin only)."""
    return [UserRead.model_validate(u) for u in crud.list_active_users(session)]


@router.post("/users", response_model=UserRead, status_code=status.HTTP_201_CREATED)
def create_user(
    payload: UserCreate,
    session: SessionDep,
    _admin: AdminUserDep,
) -> UserRead:
    """Create a new dashboard user with hashed password and RBAC role (Admin only)."""
    user = crud.create_user(
        session,
        {
            "email": payload.email,
            "full_name": payload.full_name,
            "password_hash": hash_password(payload.password),
            "role": payload.role,
            "is_active": True,
        },
    )
    session.commit()
    session.refresh(user)
    return UserRead.model_validate(user)
