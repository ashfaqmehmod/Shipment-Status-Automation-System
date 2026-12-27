"""SQLAlchemy 2.0 engine, DeclarativeBase, and session lifecycle helpers."""

import os
from collections.abc import Generator
from typing import Any

from sqlalchemy import JSON, Engine, create_engine, event
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.pool import NullPool

from app.config import get_settings

# WHY: Use native JSONB on PostgreSQL for indexing/performance while falling back to
# standard JSON on SQLite so local tests without Docker run cleanly.
JSONDict = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    """Shared declarative base for all SQLAlchemy ORM models."""


def _enable_sqlite_foreign_keys(dbapi_connection: Any, _connection_record: Any) -> None:
    """Enforce FK constraints in SQLite to mirror PostgreSQL behavior during local tests."""
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def create_db_engine(database_url: str) -> Engine:
    """Create a configured SQLAlchemy engine for PostgreSQL or SQLite."""
    is_sqlite = database_url.startswith("sqlite")
    connect_args: dict[str, Any] = {"check_same_thread": False} if is_sqlite else {}
    engine_kwargs: dict[str, Any] = {
        "pool_pre_ping": not is_sqlite,
        "connect_args": connect_args,
        "future": True,
    }
    # WHY: Serverless invocations should use NullPool against Postgres transaction poolers.
    if os.getenv("VERCEL") and not is_sqlite:
        engine_kwargs["poolclass"] = NullPool
        engine_kwargs["pool_pre_ping"] = False
    engine = create_engine(database_url, **engine_kwargs)
    if is_sqlite:
        event.listen(engine, "connect", _enable_sqlite_foreign_keys)
    return engine


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a sessionmaker bound to the provided engine."""
    return sessionmaker(bind=engine, autocommit=False, autoflush=False, expire_on_commit=False)


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    """Lazily initialize and return the process-wide SQLAlchemy engine."""
    global _engine, _session_factory
    if _engine is None:
        _engine = create_db_engine(get_settings().database_url)
        _session_factory = create_session_factory(_engine)
    return _engine


def get_session() -> Generator[Session, None, None]:
    """Yield a database session per request and always close it cleanly."""
    global _session_factory
    if _session_factory is None:
        get_engine()
    assert _session_factory is not None
    session = _session_factory()
    try:
        yield session
    finally:
        session.close()
