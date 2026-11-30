"""Alembic migrations build exactly the schema the models describe, and reverse cleanly."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect

from services.storage.models import Base

POSTGRES_URL = os.environ.get("TEST_POSTGRES_URL")
ROOT = Path(__file__).resolve().parents[2]


def alembic_config(url: str) -> Config:
    config = Config(str(ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT / "services/storage/migrations"))
    config.set_main_option("sqlalchemy.url", url)
    config.attributes["configure_logger"] = False
    return config


def sync_url(async_url: str) -> str:
    # Schema inspection uses the stdlib sqlite3 driver (only for the SQLite case).
    return async_url.replace("+aiosqlite", "")


@pytest.fixture(
    params=[
        pytest.param("sqlite", id="sqlite"),
        pytest.param(
            "postgres",
            id="postgres",
            marks=[
                pytest.mark.integration,
                pytest.mark.skipif(not POSTGRES_URL, reason="TEST_POSTGRES_URL not set"),
            ],
        ),
    ]
)
def migration_url(request: pytest.FixtureRequest, tmp_path: Path) -> str:
    if request.param == "postgres":
        assert POSTGRES_URL
        return POSTGRES_URL
    return f"sqlite+aiosqlite:///{(tmp_path / 'migrate.db').as_posix()}"


def test_upgrade_matches_models_and_downgrade_is_clean(migration_url: str) -> None:
    config = alembic_config(migration_url)
    command.downgrade(config, "base")
    command.upgrade(config, "head")

    if migration_url.startswith("sqlite"):
        engine = create_engine(sync_url(migration_url))
        with engine.connect() as connection:
            context = MigrationContext.configure(connection, opts={"compare_type": True})
            assert compare_metadata(context, Base.metadata) == []
            tables = set(inspect(connection).get_table_names())
        engine.dispose()
        assert set(Base.metadata.tables) <= tables

    command.downgrade(config, "base")
    if migration_url.startswith("sqlite"):
        engine = create_engine(sync_url(migration_url))
        with engine.connect() as connection:
            remaining = set(inspect(connection).get_table_names()) - {"alembic_version"}
        engine.dispose()
        assert remaining == set()
