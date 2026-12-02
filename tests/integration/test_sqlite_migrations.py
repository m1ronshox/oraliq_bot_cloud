"""SQLite migration smoke test."""

import asyncio
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config


@pytest.mark.asyncio
async def test_sqlite_migration_cycle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Apply, roll back, and reapply the complete schema on SQLite."""

    database_url = f"sqlite+aiosqlite:///{tmp_path / 'migration.db'}"
    monkeypatch.setenv("BOT_TOKEN", "migration-test-token")
    monkeypatch.setenv("DATABASE_URL", database_url)

    def migrate() -> None:
        config = Config("alembic.ini")
        config.set_main_option("sqlalchemy.url", database_url.replace("%", "%%"))
        command.upgrade(config, "head")
        command.downgrade(config, "base")
        command.upgrade(config, "head")

    await asyncio.to_thread(migrate)
