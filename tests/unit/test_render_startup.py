"""Regression tests for Render startup behavior."""

import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.methods import GetUpdates

from bot import main as main_module


class _FailingConnection:
    async def __aenter__(self) -> object:
        raise OSError("password=secret")

    async def __aexit__(self, *_: object) -> None:
        return None


class _FailingEngine:
    def connect(self) -> _FailingConnection:
        return _FailingConnection()


@pytest.mark.asyncio
async def test_database_failure_logs_target_without_password(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setenv("BOT_TOKEN", "token")
    monkeypatch.setenv("DATABASE_URL", "postgresql://user:p%40ss@127.0.0.1:1/cloud")
    main_module.get_settings.cache_clear()
    monkeypatch.setattr(main_module, "engine", _FailingEngine())
    caplog.set_level(logging.ERROR)

    try:
        assert await main_module.check_database(logging.getLogger("test")) is False
    finally:
        main_module.get_settings.cache_clear()

    assert (
        "database check failed: dialect=postgresql host=127.0.0.1 port=1" in caplog.text
    )
    assert "check DATABASE_URL" in caplog.text
    assert "p%40ss" not in caplog.text


@pytest.mark.asyncio
async def test_conflict_retries_with_exponential_backoff(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dispatcher = SimpleNamespace(start_polling=AsyncMock())
    bot = object()
    sleeps: list[int] = []

    dispatcher.start_polling.side_effect = [
        main_module.TelegramConflictError(GetUpdates(), "conflict"),
        None,
    ]
    monkeypatch.setattr(
        main_module.asyncio, "sleep", AsyncMock(side_effect=sleeps.append)
    )

    await main_module.poll_with_retry(dispatcher, bot, logging.getLogger("test"))

    assert sleeps == [5]
