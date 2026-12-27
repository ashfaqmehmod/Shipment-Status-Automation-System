"""Verify Alembic initial migration upgrades and downgrades cleanly."""

from pathlib import Path

import pytest
from alembic.config import Config
from sqlalchemy import create_engine, inspect

from alembic import command

EXPECTED_TABLES = {
    "shipping_agents",
    "containers",
    "email_messages",
    "users",
    "review_queue",
    "alerts",
    "audit_log",
    "system_state",
}


def test_alembic_upgrade_and_downgrade(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    db_path = tmp_path / "migration_test.db"
    db_url = f"sqlite:///{db_path}"
    monkeypatch.setenv("ALEMBIC_DATABASE_URL", db_url)

    backend_dir = Path(__file__).resolve().parent.parent
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))

    command.upgrade(alembic_cfg, "head")
    engine = create_engine(db_url)
    tables_after_upgrade = set(inspect(engine).get_table_names())
    assert EXPECTED_TABLES.issubset(tables_after_upgrade)

    command.downgrade(alembic_cfg, "base")
    tables_after_downgrade = set(inspect(engine).get_table_names())
    assert EXPECTED_TABLES.isdisjoint(tables_after_downgrade)

    command.upgrade(alembic_cfg, "head")
    engine.dispose()
