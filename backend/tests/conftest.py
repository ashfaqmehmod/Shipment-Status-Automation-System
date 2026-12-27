"""Shared pytest fixtures supporting PostgreSQL (TEST_DATABASE_URL) or SQLite fallback."""

import os
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from app import crud
from app.config import get_settings
from app.database import Base, create_db_engine, create_session_factory, get_session
from app.dependencies import get_email_provider, get_llm_provider, get_sheet_provider
from app.main import app
from app.models import UserRole
from app.providers.mocks import (
    InMemoryEmailProvider,
    InMemorySheetProvider,
    RuleBasedMockLLMProvider,
)
from app.services.auth import create_access_token, hash_password


def make_auth_headers(
    session: Session,
    *,
    email: str,
    role: UserRole,
    full_name: str = "Test User",
    password: str = "TestPass123!",
) -> dict[str, str]:
    """Ensure a user exists with the given role and return Bearer auth headers."""
    existing = crud.get_user_by_email(session, email)
    if existing is None:
        existing = crud.create_user(
            session,
            {
                "email": email.strip().lower(),
                "full_name": full_name,
                "password_hash": hash_password(password),
                "role": role.value,
                "is_active": True,
            },
        )
        session.commit()
        session.refresh(existing)
    token = create_access_token(existing, get_settings())
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def test_engine(tmp_path: Path) -> Generator[Engine, None, None]:
    """Use TEST_DATABASE_URL (Postgres) when provided, else an isolated SQLite DB per test."""
    db_url = os.getenv("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test_shipment.db'}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


@pytest.fixture
def db_session(test_engine: Engine) -> Generator[Session, None, None]:
    """Yield a clean SQLAlchemy session bound to the isolated test engine."""
    factory = create_session_factory(test_engine)
    session = factory()
    try:
        yield session
    finally:
        session.close()


@pytest.fixture
def sheet_provider() -> InMemorySheetProvider:
    """Return a fresh in-memory SheetProvider for each test."""
    return InMemorySheetProvider()


@pytest.fixture
def email_provider() -> InMemoryEmailProvider:
    """Return a fresh in-memory EmailProvider for each test."""
    return InMemoryEmailProvider()


@pytest.fixture
def llm_provider() -> RuleBasedMockLLMProvider:
    """Return a deterministic mock LLMProvider for each test."""
    return RuleBasedMockLLMProvider()


def _wire_app_overrides(
    db_session: Session,
    sheet_provider: InMemorySheetProvider,
    email_provider: InMemoryEmailProvider,
    llm_provider: RuleBasedMockLLMProvider,
) -> None:
    def _override_session() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_session] = _override_session
    app.dependency_overrides[get_sheet_provider] = lambda: sheet_provider
    app.dependency_overrides[get_email_provider] = lambda: email_provider
    app.dependency_overrides[get_llm_provider] = lambda: llm_provider


@pytest.fixture
def unauthenticated_client(
    db_session: Session,
    sheet_provider: InMemorySheetProvider,
    email_provider: InMemoryEmailProvider,
    llm_provider: RuleBasedMockLLMProvider,
) -> Generator[TestClient, None, None]:
    """FastAPI TestClient without default Authorization headers (for auth/RBAC tests)."""
    _wire_app_overrides(db_session, sheet_provider, email_provider, llm_provider)
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def client(
    db_session: Session,
    sheet_provider: InMemorySheetProvider,
    email_provider: InMemoryEmailProvider,
    llm_provider: RuleBasedMockLLMProvider,
) -> Generator[TestClient, None, None]:
    """FastAPI TestClient authenticated as an Admin user for standard API tests."""
    _wire_app_overrides(db_session, sheet_provider, email_provider, llm_provider)
    headers = make_auth_headers(
        db_session,
        email="admin-test@example.com",
        role=UserRole.ADMIN,
        full_name="Test Admin",
    )
    try:
        with TestClient(app, headers=headers) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()
