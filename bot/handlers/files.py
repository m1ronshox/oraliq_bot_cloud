"""Handlers for listing and managing stored files."""

import html

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import get_settings
from bot.db.models import FileType, User
from bot.keyboards.library import (
    FileCallback,
    FileMoveCallback,
    file_actions_keyboard,
    file_list_keyboard,
    move_file_keyboard,
    trash_keyboard,
)
from bot.repositories.files import CategoryFilter
from bot.services.categories import CategoryService
from bot.services.errors import (
    CategoryNotFound,
    FileNotFound,
    InvalidName,
    QuotaExceeded,
)
from bot.services.files import ALL, FileService
from bot.states import FileStates
from bot.utils import texts

router = Router(name="files")


@router.message(F.text == texts.FILES_BUTTON)
@router.message(Command("storage"))
async def files_handler(message: Message, session: AsyncSession, db_user: User) -> None:
    """Show the user's active files."""

    await show_files_message(message, session, db_user.id, ALL, 0)


@router.callback_query(FileCallback.filter(F.action == "page"))
async def file_page(
    callback: CallbackQuery,
    callback_data: FileCallback,
    session: AsyncSession,
    db_user: User,
) -> None:
    """Render the selected active-file page."""

    await callback.answer()
    if isinstance(callback.message, Message):
        await show_files_message(
            callback.message,
            session,
            db_user.id,
            ALL if callback_data.category_id == -1 else callback_data.category_id,
            callback_data.offset,
        )


@router.callback_query(FileCallback.filter(F.action == "open"))
async def open_file(
    callback: CallbackQuery,
    callback_data: FileCallback,
    session: AsyncSession,
    db_user: User,
) -> None:
    """Send an owned Telegram file back to its owner."""

    try:
        file = await FileService(session).get(db_user.id, callback_data.file_id)
    except FileNotFound:
        await callback.answer(texts.FILE_NOT_FOUND, show_alert=False)
        return
    await callback.answer()
    if not isinstance(callback.message, Message):
        return
    message = callback.message
    if file.file_type == FileType.PHOTO:
        await message.answer_photo(file.telegram_file_id)
    elif file.file_type == FileType.VIDEO:
        await message.answer_video(file.telegram_file_id)
    elif file.file_type == FileType.AUDIO:
        await message.answer_audio(file.telegram_file_id)
    elif file.file_type == FileType.VOICE:
        await message.answer_voice(file.telegram_file_id)
    else:
        await message.answer_document(file.telegram_file_id)
    await message.answer(
        texts.FILE_ACTIONS,
        reply_markup=file_actions_keyboard(file.id),
    )


@router.callback_query(FileCallback.filter(F.action == "rename"))
async def begin_file_rename(
    callback: CallbackQuery, callback_data: FileCallback, state: FSMContext
) -> None:
    """Ask for a new name for an owned file."""

    await callback.answer()
    await state.set_state(FileStates.waiting_name)
    await state.update_data(file_id=callback_data.file_id)
    if isinstance(callback.message, Message):
        await callback.message.answer(texts.FILE_ENTER_NAME)


@router.message(FileStates.waiting_name)
async def file_name(
    message: Message, state: FSMContext, session: AsyncSession, db_user: User
) -> None:
    """Rename a file using the next text message."""

    if not message.text:
        await message.answer(texts.FILE_ENTER_NAME)
        return
    data = await state.get_data()
    file_id = data.get("file_id")
    if file_id is None:
        await state.clear()
        await message.answer(texts.FILE_NOT_FOUND)
        return
    try:
        file = await FileService(session).rename(db_user.id, int(file_id), message.text)
    except FileNotFound:
        await message.answer(texts.FILE_NOT_FOUND)
        await state.clear()
        return
    except InvalidName:
        await message.answer(texts.CATEGORY_INVALID)
        return
    await state.clear()
    await message.answer(
        texts.FILE_RENAMED.format(name=html.escape(file.file_name)),
        parse_mode="HTML",
    )


@router.callback_query(FileCallback.filter(F.action == "delete"))
async def delete_file(
    callback: CallbackQuery,
    callback_data: FileCallback,
    session: AsyncSession,
    db_user: User,
) -> None:
    """Soft-delete an owned file."""

    try:
        await FileService(session).soft_delete(db_user.id, callback_data.file_id)
    except FileNotFound:
        await callback.answer(texts.FILE_NOT_FOUND, show_alert=False)
        return
    await callback.answer()
    if callback.message:
        await callback.message.answer(texts.FILE_DELETED)


@router.callback_query(FileCallback.filter(F.action == "move"))
async def begin_file_move(
    callback: CallbackQuery,
    callback_data: FileCallback,
    session: AsyncSession,
    db_user: User,
) -> None:
    """Show owned categories for moving a file."""

    try:
        await FileService(session).get(db_user.id, callback_data.file_id)
    except FileNotFound:
        await callback.answer(texts.FILE_NOT_FOUND, show_alert=False)
        return
    categories = await CategoryService(session).list(db_user.id)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(
            texts.FILE_CATEGORIES,
            reply_markup=move_file_keyboard(callback_data.file_id, categories),
        )


@router.callback_query(FileMoveCallback.filter())
async def move_file(
    callback: CallbackQuery,
    callback_data: FileMoveCallback,
    session: AsyncSession,
    db_user: User,
) -> None:
    """Move an owned file to an owned category."""

    try:
        await FileService(session).move(
            db_user.id, callback_data.file_id, callback_data.category_id
        )
    except (FileNotFound, CategoryNotFound):
        await callback.answer(texts.FILE_NOT_FOUND, show_alert=False)
        return
    await callback.answer()
    if callback.message:
        await callback.message.answer(texts.FILE_MOVED)


@router.callback_query(FileCallback.filter(F.action == "restore"))
async def trash_or_restore(
    callback: CallbackQuery,
    callback_data: FileCallback,
    session: AsyncSession,
    db_user: User,
) -> None:
    """Show the trash or restore one of its owned files."""

    await callback.answer()
    if not isinstance(callback.message, Message):
        return
    message = callback.message
    if callback_data.file_id == 0:
        await show_trash_message(message, session, db_user.id, 0)
        return
    try:
        await FileService(session).restore(db_user.id, callback_data.file_id)
        await message.answer(texts.FILE_RESTORED)
    except FileNotFound:
        await message.answer(texts.FILE_NOT_FOUND)
    except QuotaExceeded:
        used, count = await FileService(session).usage(db_user.id)
        settings = get_settings()
        await message.answer(
            texts.UPLOAD_QUOTA.format(
                used_mb=used / 1024 / 1024,
                limit_mb=settings.user_quota_bytes / 1024 / 1024,
                count=count,
                limit_count=settings.user_quota_files,
            )
        )
    await show_trash_message(message, session, db_user.id, callback_data.offset)


async def show_files_message(
    message: Message,
    session: AsyncSession,
    user_id: int,
    category_id: CategoryFilter,
    page: int,
    title: str = texts.FILES_TITLE,
) -> None:
    """Render one paginated active-file list."""

    page_size = get_settings().page_size
    offset = max(0, page) * page_size
    service = FileService(session)
    files = await service.list_by_category(user_id, category_id, offset, page_size)
    total = await service.count_by_category(user_id, category_id)
    if not files:
        await message.answer(f"{title}\n{texts.FILES_EMPTY}")
        return
    categories = await CategoryService(session).list(user_id)
    category_names = {category.id: category.name for category in categories}
    body = [title]
    for file in files:
        category = (
            texts.UPLOAD_NO_CATEGORY
            if file.category_id is None
            else category_names.get(file.category_id, texts.UPLOAD_NO_CATEGORY)
        )
        body.append(
            texts.FILES_ITEM.format(
                name=html.escape(file.file_name),
                category=html.escape(category),
                size=file.size / 1024 / 1024,
            )
        )
    category_value = category_id if isinstance(category_id, int) else -1
    await message.answer(
        "\n".join(body),
        parse_mode="HTML",
        reply_markup=file_list_keyboard(
            files, page, (total + page_size - 1) // page_size, category_value
        ),
    )


async def show_trash_message(
    message: Message, session: AsyncSession, user_id: int, page: int
) -> None:
    """Render one paginated soft-deleted-file list."""

    page_size = get_settings().page_size
    offset = max(0, page) * page_size
    service = FileService(session)
    files = await service.list_deleted(user_id, offset, page_size)
    total = await service.count_deleted(user_id)
    if not files:
        await message.answer(f"{texts.TRASH_TITLE}\n{texts.TRASH_EMPTY}")
        return
    body = [texts.TRASH_TITLE]
    for file in files:
        body.append(
            texts.FILES_ITEM.format(
                name=html.escape(file.file_name),
                category=texts.UPLOAD_NO_CATEGORY,
                size=file.size / 1024 / 1024,
            )
        )
    await message.answer(
        "\n".join(body),
        parse_mode="HTML",
        reply_markup=trash_keyboard(files, page, (total + page_size - 1) // page_size),
    )
