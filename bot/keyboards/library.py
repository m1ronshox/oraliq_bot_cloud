"""Inline keyboards for categories, search results, and stored files."""

from typing import Literal

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from bot.db.models import Category, File
from bot.utils import texts


class CategoryCallback(CallbackData, prefix="cat"):
    """Callback for category management and browsing."""

    action: Literal["show", "create", "rename", "delete", "page"]
    category_id: int
    offset: int = 0


class FileCallback(CallbackData, prefix="fl"):
    """Callback for file actions and pagination."""

    action: Literal["open", "rename", "delete", "move", "page", "restore"]
    file_id: int
    offset: int = 0
    category_id: int = -1


class SearchPageCallback(CallbackData, prefix="sr"):
    """Callback for search-result pagination."""

    offset: int


class FileMoveCallback(CallbackData, prefix="mv"):
    """Callback for moving a file to an owned category."""

    file_id: int
    category_id: int


def categories_keyboard(
    categories: list[Category], offset: int = 0
) -> InlineKeyboardMarkup:
    """Build category browsing and management buttons."""

    builder = InlineKeyboardBuilder()
    page_size = 20
    shown = categories[offset * page_size : (offset + 1) * page_size]
    for category in shown:
        builder.row(
            InlineKeyboardButton(
                text=f"📂 {category.name}",
                callback_data=CategoryCallback(
                    action="show", category_id=category.id
                ).pack(),
            )
        )
        if not category.is_default:
            builder.row(
                InlineKeyboardButton(
                    text=texts.CATEGORY_RENAME,
                    callback_data=CategoryCallback(
                        action="rename", category_id=category.id
                    ).pack(),
                ),
                InlineKeyboardButton(
                    text=texts.CATEGORY_DELETE,
                    callback_data=CategoryCallback(
                        action="delete", category_id=category.id
                    ).pack(),
                ),
            )
    builder.row(
        InlineKeyboardButton(
            text=texts.CATEGORY_CREATE,
            callback_data=CategoryCallback(action="create", category_id=0).pack(),
        )
    )
    navigation: list[InlineKeyboardButton] = []
    if offset > 0:
        navigation.append(
            InlineKeyboardButton(
                text=texts.PAGE_PREVIOUS,
                callback_data=CategoryCallback(
                    action="page", category_id=0, offset=offset - 1
                ).pack(),
            )
        )
    if (offset + 1) * page_size < len(categories):
        navigation.append(
            InlineKeyboardButton(
                text=texts.PAGE_NEXT,
                callback_data=CategoryCallback(
                    action="page", category_id=0, offset=offset + 1
                ).pack(),
            )
        )
    if navigation:
        builder.row(*navigation)
    return builder.as_markup()


def file_list_keyboard(
    files: list[File], offset: int, total_pages: int, category_id: int = -1
) -> InlineKeyboardMarkup:
    """Build file action and pagination buttons."""

    builder = InlineKeyboardBuilder()
    for file in files:
        builder.row(
            InlineKeyboardButton(
                text=f"📄 {file.file_name[:48]}",
                callback_data=FileCallback(
                    action="open",
                    file_id=file.id,
                    offset=offset,
                    category_id=category_id,
                ).pack(),
            )
        )
    navigation: list[InlineKeyboardButton] = []
    if offset > 0:
        navigation.append(
            InlineKeyboardButton(
                text=texts.PAGE_PREVIOUS,
                callback_data=FileCallback(
                    action="page",
                    file_id=0,
                    offset=max(0, offset - 1),
                    category_id=category_id,
                ).pack(),
            )
        )
    if offset + 1 < total_pages:
        navigation.append(
            InlineKeyboardButton(
                text=texts.PAGE_NEXT,
                callback_data=FileCallback(
                    action="page",
                    file_id=0,
                    offset=offset + 1,
                    category_id=category_id,
                ).pack(),
            )
        )
    if navigation:
        builder.row(*navigation)
    builder.row(
        InlineKeyboardButton(
            text=texts.BACK,
            callback_data=CategoryCallback(action="show", category_id=0).pack(),
        ),
        InlineKeyboardButton(
            text=texts.FILES_TRASH,
            callback_data=FileCallback(
                action="restore", file_id=0, offset=0, category_id=-2
            ).pack(),
        ),
    )
    return builder.as_markup()


def file_actions_keyboard(file_id: int) -> InlineKeyboardMarkup:
    """Build actions for one stored file."""

    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=texts.FILE_RENAME,
                    callback_data=FileCallback(action="rename", file_id=file_id).pack(),
                ),
                InlineKeyboardButton(
                    text=texts.FILE_MOVE,
                    callback_data=FileCallback(action="move", file_id=file_id).pack(),
                ),
            ],
            [
                InlineKeyboardButton(
                    text=texts.FILE_DELETE,
                    callback_data=FileCallback(action="delete", file_id=file_id).pack(),
                )
            ],
        ]
    )


def move_file_keyboard(
    file_id: int, categories: list[Category]
) -> InlineKeyboardMarkup:
    """Build category choices for moving one file."""

    builder = InlineKeyboardBuilder()
    for category in categories:
        builder.add(
            InlineKeyboardButton(
                text=category.name,
                callback_data=FileMoveCallback(
                    file_id=file_id, category_id=category.id
                ).pack(),
            )
        )
    builder.adjust(2)
    return builder.as_markup()


def trash_keyboard(files: list[File], offset: int, total: int) -> InlineKeyboardMarkup:
    """Build restore buttons for soft-deleted files."""

    builder = InlineKeyboardBuilder()
    for file in files:
        builder.row(
            InlineKeyboardButton(
                text=f"♻️ {file.file_name[:48]}",
                callback_data=FileCallback(
                    action="restore", file_id=file.id, offset=offset, category_id=-2
                ).pack(),
            )
        )
    if offset > 0 or offset + len(files) < total:
        buttons: list[InlineKeyboardButton] = []
        if offset > 0:
            buttons.append(
                InlineKeyboardButton(
                    text=texts.PAGE_PREVIOUS,
                    callback_data=FileCallback(
                        action="restore", file_id=0, offset=offset - 1, category_id=-2
                    ).pack(),
                )
            )
        if offset + len(files) < total:
            buttons.append(
                InlineKeyboardButton(
                    text=texts.PAGE_NEXT,
                    callback_data=FileCallback(
                        action="restore", file_id=0, offset=offset + 1, category_id=-2
                    ).pack(),
                )
            )
        builder.row(*buttons)
    builder.row(
        InlineKeyboardButton(
            text=texts.BACK,
            callback_data=CategoryCallback(action="show", category_id=0).pack(),
        )
    )
    return builder.as_markup()
