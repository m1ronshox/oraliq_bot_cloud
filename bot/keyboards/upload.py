"""Callback factories and keyboards for the upload flow."""

from typing import Literal

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.db.models import Category
from bot.keyboards.library import FileCallback
from bot.utils import texts


class UploadCategoryCallback(CallbackData, prefix="up"):
    """Callback for choosing a category."""

    action: Literal["cat"]
    token: str
    category_id: int


class UploadActionCallback(CallbackData, prefix="up"):
    """Callback for upload actions."""

    action: Literal["none", "dup", "cancel"]
    token: str


def category_keyboard(
    categories: list[Category], suggested_id: int | None, token: str
) -> InlineKeyboardMarkup:
    """Build the category selection keyboard."""

    builder = InlineKeyboardBuilder()
    shown = categories[:20]
    ordered = sorted(shown, key=lambda item: item.id != suggested_id)
    buttons = [
        InlineKeyboardButton(
            text=("⭐ " if category.id == suggested_id else "") + category.name,
            callback_data=UploadCategoryCallback(
                action="cat", token=token, category_id=category.id
            ).pack(),
        )
        for category in ordered
    ]
    builder.add(*buttons)
    builder.adjust(2)
    builder.row(
        InlineKeyboardButton(
            text=texts.UPLOAD_NO_CATEGORY,
            callback_data=UploadActionCallback(action="none", token=token).pack(),
        ),
        InlineKeyboardButton(
            text=texts.CANCEL,
            callback_data=UploadActionCallback(action="cancel", token=token).pack(),
        ),
    )
    return builder.as_markup()


def duplicate_keyboard(token: str) -> InlineKeyboardMarkup:
    """Build duplicate confirmation buttons."""

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=texts.UPLOAD_DUPLICATE_CONFIRM,
                    callback_data=UploadActionCallback(
                        action="dup", token=token
                    ).pack(),
                ),
                InlineKeyboardButton(
                    text=texts.CANCEL,
                    callback_data=UploadActionCallback(
                        action="cancel", token=token
                    ).pack(),
                ),
            ]
        ]
    )


def open_keyboard(file_id: int) -> InlineKeyboardMarkup:
    """Build a button that opens a stored file."""

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=texts.UPLOAD_OPEN,
                    callback_data=FileCallback(action="open", file_id=file_id).pack(),
                )
            ]
        ]
    )
