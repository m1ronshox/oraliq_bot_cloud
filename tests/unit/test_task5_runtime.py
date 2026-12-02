"""Regression tests for the Task 5 runtime wiring."""

import importlib
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram import Dispatcher
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from bot.db.base import Base
from bot.middlewares.db_session import DbSessionMiddleware
from bot.middlewares.throttling import ThrottlingMiddleware
from bot.middlewares.user import UserMiddleware
from bot.utils import texts


def _message(**fields: object) -> SimpleNamespace:
    values = {
        "document": None,
        "photo": None,
        "video": None,
        "audio": None,
        "voice": None,
        "video_note": None,
        "caption": None,
        "media_group_id": None,
        "from_user": SimpleNamespace(id=9001, username="tester", full_name="Test User"),
        "chat": SimpleNamespace(id=9001, type="private"),
    }
    values.update(fields)
    values["answer"] = AsyncMock()
    return SimpleNamespace(**values)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kind", "payload"),
    [
        (
            "photo",
            [
                SimpleNamespace(
                    file_size=100,
                    file_id="photo-file",
                    file_unique_id="photo-unique",
                )
            ],
        ),
        (
            "document",
            SimpleNamespace(
                file_name="document.pdf",
                file_size=100,
                file_id="document-file",
                file_unique_id="document-unique",
            ),
        ),
        (
            "video",
            SimpleNamespace(
                file_name="video.mp4",
                file_size=100,
                file_id="video-file",
                file_unique_id="video-unique",
            ),
        ),
        (
            "audio",
            SimpleNamespace(
                file_name="audio.mp3",
                file_size=100,
                file_id="audio-file",
                file_unique_id="audio-unique",
            ),
        ),
        (
            "voice",
            SimpleNamespace(
                file_size=100,
                file_id="voice-file",
                file_unique_id="voice-unique",
            ),
        ),
        (
            "video_note",
            SimpleNamespace(
                file_size=100,
                file_id="video-note-file",
                file_unique_id="video-note-unique",
            ),
        ),
    ],
)
async def test_supported_files_reach_upload_router_with_middlewares(
    kind: str, payload: object
) -> None:
    engine = create_async_engine("sqlite+aiosqlite://")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    dispatcher = Dispatcher()
    upload_module = importlib.import_module("bot.handlers.upload")
    upload_module = importlib.reload(upload_module)
    dispatcher.include_router(upload_module.router)
    message = _message(**{kind: payload})

    update = SimpleNamespace(message=message, callback_query=None)

    async def route_message(event: SimpleNamespace, data: dict[str, object]) -> None:
        assert "db_user" in data
        await dispatcher.propagate_event("message", event.message, **data)

    data: dict[str, object] = {}
    await DbSessionMiddleware(session_factory)(
        lambda event, values: UserMiddleware()(
            lambda nested_event, nested_values: ThrottlingMiddleware(clock=lambda: 1.0)(
                route_message, nested_event, nested_values
            ),
            event,
            values,
        ),
        update,
        data,
    )

    message.answer.assert_awaited_once()
    assert message.answer.await_args.args[0] == texts.UPLOAD_CATEGORY_HEADER
    await engine.dispose()


@pytest.mark.asyncio
async def test_help_button_uses_the_same_text_as_help_command() -> None:
    message = _message(text=texts.HELP_BUTTON)

    from bot.handlers.start import help_handler

    await help_handler(message)

    guide = message.answer.await_args.args[0]
    assert guide == texts.HELP
    for action in (
        texts.UPLOAD_BUTTON,
        texts.CATEGORIES_BUTTON,
        texts.SEARCH_BUTTON,
        texts.FILES_BUTTON,
        "/search",
        "/storage",
        "/cancel",
    ):
        assert action in guide
    assert "/help" not in guide
