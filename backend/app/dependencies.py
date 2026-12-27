"""Reusable FastAPI dependency providers including JWT authentication and RBAC."""

from collections.abc import Callable
from functools import lru_cache
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app import crud
from app.config import get_settings
from app.database import get_session
from app.models import Container, User, UserRole
from app.providers.anthropic_llm import AnthropicLLMProvider
from app.providers.base import EmailProvider, LLMProvider, SheetProvider
from app.providers.gmail import GmailEmailProvider
from app.providers.google_sheets import GoogleSheetProvider
from app.providers.mocks import (
    InMemoryEmailProvider,
    InMemorySheetProvider,
    RuleBasedMockLLMProvider,
)
from app.services.auth import decode_access_token

SessionDep = Annotated[Session, Depends(get_session)]
_bearer_scheme = HTTPBearer(auto_error=False)


@lru_cache(maxsize=1)
def get_sheet_provider() -> SheetProvider:
    """Return the configured SheetProvider singleton (mock in dev, Google in prod)."""
    settings = get_settings()
    if settings.sheet_provider == "google":
        return GoogleSheetProvider(
            spreadsheet_id=settings.google_sheets_spreadsheet_id,
            worksheet_name=settings.google_sheets_worksheet_name,
            service_account_file=settings.google_service_account_file,
            service_account_json=settings.google_service_account_json,
            timeout_seconds=settings.google_sheets_timeout_seconds,
        )
    return InMemorySheetProvider()


SheetProviderDep = Annotated[SheetProvider, Depends(get_sheet_provider)]


@lru_cache(maxsize=1)
def get_email_provider() -> EmailProvider:
    """Return the configured EmailProvider singleton (mock in dev, Gmail in prod)."""
    settings = get_settings()
    if settings.email_provider == "gmail":
        return GmailEmailProvider(
            token_file=settings.gmail_token_file,
            token_json=settings.gmail_token_json,
            user_id=settings.gmail_user_id,
            timeout_seconds=settings.gmail_timeout_seconds,
        )
    return InMemoryEmailProvider()


EmailProviderDep = Annotated[EmailProvider, Depends(get_email_provider)]


@lru_cache(maxsize=1)
def get_llm_provider() -> LLMProvider:
    """Return the configured LLMProvider singleton (mock in dev, Anthropic in prod)."""
    settings = get_settings()
    if settings.llm_provider == "anthropic":
        return AnthropicLLMProvider(
            api_key=settings.anthropic_api_key,
            model=settings.anthropic_model,
            timeout_seconds=settings.anthropic_timeout_seconds,
        )
    return RuleBasedMockLLMProvider()


LLMProviderDep = Annotated[LLMProvider, Depends(get_llm_provider)]


def get_current_user(
    session: SessionDep,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
) -> User:
    """Validate Bearer JWT and return the active authenticated User, or raise 401."""
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )
    try:
        payload = decode_access_token(credentials.credentials, get_settings())
        user_id = int(payload["sub"])
    except (jwt.PyJWTError, KeyError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token",
        ) from exc
    user = crud.get_user_by_id(session, user_id)
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or missing",
        )
    return user


CurrentUserDep = Annotated[User, Depends(get_current_user)]


def require_roles(*allowed_roles: UserRole) -> Callable[[User], User]:
    """Build a FastAPI dependency restricting an endpoint to the given RBAC roles."""
    allowed_values = {role.value for role in allowed_roles}

    def _guard(current_user: CurrentUserDep) -> User:
        if current_user.role not in allowed_values:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this action",
            )
        return current_user

    return _guard


AdminUserDep = Annotated[User, Depends(require_roles(UserRole.ADMIN))]
ExportUserDep = Annotated[User, Depends(require_roles(UserRole.ADMIN, UserRole.FINANCE))]


def get_container_or_404(container_id: int, session: SessionDep) -> Container:
    """Fetch an active container by ID or raise HTTP 404."""
    container = crud.get_container_by_id(session, container_id)
    if container is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Container {container_id} not found",
        )
    return container
