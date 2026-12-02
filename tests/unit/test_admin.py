"""Tests for admin access and announcement delivery."""

from collections.abc import AsyncIterator
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.methods import SendMessage
from aiogram.types import Update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from bot.config import Settings
from bot.db.base import Base
from bot.db.models import User
from bot.handlers import admin
from bot.services.admin import AdminService
from bot.utils import texts

ADMIN_ID = 9000000001
SECOND_ADMIN_ID = 9000000002


@pytest.fixture(scope="module")
def dispatcher() -> Dispatcher:
    """Wire the admin router once for the command tests."""

    result = Dispatcher()
    result.include_router(admin.router)
    return result


@pytest.fixture
async def session() -> AsyncIterator[AsyncSession]:
    """Create an isolated database with two registered users."""

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    try:
        async with engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        async with async_sessionmaker(engine)() as database:
            database.add_all([User(telegram_id=ADMIN_ID), User(telegram_id=44)])
            await database.commit()
            yield database
    finally:
        await engine.dispose()


@pytest.mark.parametrize(
    ("sender", "chat_type", "text", "expected"),
    [
        (44, "private", "/admin", texts.ADMIN_ACCESS_DENIED.format(id=44)),
        (
            9000000003,
            "private",
            "/admin",
            texts.ADMIN_ACCESS_DENIED.format(id=9000000003),
        ),
        (44, "private", "/broadcast Test", None),
        (ADMIN_ID, "group", "/broadcast Test", None),
        (ADMIN_ID, "private", "/admin", texts.ADMIN_PANEL.format(count=2)),
        (SECOND_ADMIN_ID, "private", "/admin", texts.ADMIN_PANEL.format(count=2)),
        (ADMIN_ID, "private", "/broadcast", texts.ADMIN_BROADCAST_USAGE),
        (
            SECOND_ADMIN_ID,
            "private",
            "/broadcast A < B",
            texts.ADMIN_BROADCAST_RESULT.format(sent=2, failed=0),
        ),
    ],
)
async def test_admin_commands(
    sender: int,
    chat_type: str,
    text: str,
    expected: str | None,
    session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
    dispatcher: Dispatcher,
) -> None:
    monkeypatch.delenv("ADMIN_TELEGRAM_ID", raising=False)
    monkeypatch.setenv("ADMIN_TELEGRAM_IDS", f"[{ADMIN_ID},{SECOND_ADMIN_ID}]")
    settings = Settings(
        BOT_TOKEN="123:TEST", DATABASE_URL="sqlite+aiosqlite://", _env_file=None
    )
    assert settings.admin_telegram_ids == {ADMIN_ID, SECOND_ADMIN_ID}
    assert not settings.is_admin(settings.admin_telegram_id)
    monkeypatch.setattr(admin, "get_settings", lambda: settings)
    request = AsyncMock()
    bot = Bot(settings.bot_token, session=request)
    update = Update.model_validate(
        {
            "update_id": 1,
            "message": {
                "message_id": 1,
                "date": 0,
                "from": {"id": sender, "is_bot": False, "first_name": "Test"},
                "chat": {
                    "id": sender if chat_type == "private" else -123,
                    "type": chat_type,
                },
                "text": text,
            },
        }
    )
    await dispatcher.feed_update(bot, update, session=session)
    if expected is None:
        request.assert_not_awaited()
    else:
        assert request.await_args.args[1].text == expected
        if text == "/broadcast A < B":
            copies = [call.args[1] for call in request.await_args_list[1:-1]]
            assert [copy.chat_id for copy in copies] == [44, ADMIN_ID]
            assert all(
                copy.text == "A < B" and copy.parse_mode is None for copy in copies
            )
        else:
            request.assert_awaited_once()


async def test_broadcast_retries_and_continues_after_failure(
    session: AsyncSession,
) -> None:
    bot = AsyncMock(spec=Bot)
    method = SendMessage(chat_id=44, text="Test")
    bot.send_message.side_effect = [
        TelegramRetryAfter(method=method, message="Rate limited", retry_after=0),
        TelegramForbiddenError(method=method, message="Blocked"),
        None,
    ]

    assert await AdminService(session, page_size=1).broadcast(bot, "Test") == (1, 1)
    assert [call.args[0] for call in bot.send_message.await_args_list] == [
        44,
        44,
        ADMIN_ID,
    ]
