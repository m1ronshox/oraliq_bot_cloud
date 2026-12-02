"""Tests for library callback data and keyboards."""

from bot.db.models import Category, File
from bot.keyboards.library import (
    CategoryCallback,
    FileCallback,
    SearchPageCallback,
    categories_keyboard,
    file_actions_keyboard,
)


def test_library_callbacks_are_short_and_round_trip() -> None:
    """Library callbacks remain parseable and below Telegram's limit."""

    callbacks = [
        CategoryCallback(action="show", category_id=123),
        FileCallback(action="open", file_id=456),
        SearchPageCallback(offset=3),
    ]
    for callback in callbacks:
        packed = callback.pack()
        assert len(packed.encode("utf-8")) < 64
        assert type(callback).unpack(packed) == callback


def test_category_and_file_action_keyboards_have_callbacks() -> None:
    """Management keyboards expose category and file actions."""

    category = Category(id=1, user_id=2, name="Archive", is_default=False)
    markup = categories_keyboard([category])
    assert markup.inline_keyboard
    assert markup.inline_keyboard[0][0].callback_data is not None

    file = File(
        id=1,
        user_id=2,
        file_name="report.pdf",
        telegram_file_id="telegram-file",
        file_unique_id="unique-file",
        size=1,
    )
    actions = file_actions_keyboard(file.id)
    assert len(actions.inline_keyboard) == 2
