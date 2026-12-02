"""Telegram handlers for receiving and storing files."""

import asyncio
import html
import logging
from dataclasses import dataclass
from typing import Any

from aiogram import F, Router
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import get_settings
from bot.db.models import Category, File, FileType, User
from bot.db.session import async_session_factory
from bot.keyboards.upload import (
    UploadActionCallback,
    UploadCategoryCallback,
    category_keyboard,
    duplicate_keyboard,
    open_keyboard,
)
from bot.services.categories import CategoryService
from bot.services.errors import DuplicateFile, QuotaExceeded
from bot.services.files import FileService
from bot.services.pending_uploads import PendingUploadStore
from bot.utils import texts
from bot.utils.files import FileMetadata, extract_file_metadata

router = Router(name="upload")
logger = logging.getLogger(__name__)
pending_uploads = PendingUploadStore()


@dataclass(slots=True)
class _Album:
    user_id: int
    messages: list[Message]
    task: asyncio.Task[None]


_albums: dict[tuple[int, str], _Album] = {}


def _metadata(message: Message) -> FileMetadata | None:
    return extract_file_metadata(message)


def _validate_metadata(metadata: FileMetadata) -> str | None:
    if metadata.file_size is not None and metadata.file_size <= 0:
        return texts.UPLOAD_ZERO_OR_UNSUPPORTED
    settings = get_settings()
    if (
        metadata.file_size is not None
        and metadata.file_size > settings.max_file_size_mb * 1024 * 1024
    ):
        return texts.UPLOAD_TOO_LARGE.format(limit=settings.max_file_size_mb)
    return None


async def _categories(
    session: AsyncSession, user_id: int, file_type: FileType
) -> tuple[list[Category], int | None]:
    categories = await CategoryService(session).list(user_id)
    suggested = await FileService(session).suggest_category(user_id, file_type)
    return categories, suggested.id


async def _show_category_prompt(
    message: Any,
    user_id: int,
    token: str,
    metadata: FileMetadata,
    session: AsyncSession,
) -> None:
    categories, suggested_id = await _categories(session, user_id, metadata.file_type)
    prompt = texts.UPLOAD_CATEGORY_HEADER
    if len(categories) > 20:
        prompt += "\n" + texts.UPLOAD_CATEGORY_LIMIT_NOTE
    await message.answer(
        prompt,
        reply_markup=category_keyboard(categories, suggested_id, token),
    )


def _file_category(file: File, categories: list[Category]) -> str:
    if file.category_id is None:
        return texts.UPLOAD_NO_CATEGORY
    category = next((item for item in categories if item.id == file.category_id), None)
    return category.name if category else texts.UPLOAD_NO_CATEGORY


async def _duplicate_message(
    message: Any,
    user_id: int,
    token: str,
    existing: File,
    session: AsyncSession,
) -> None:
    categories = await CategoryService(session).list(user_id)
    await message.answer(
        texts.UPLOAD_DUPLICATE.format(
            name=html.escape(existing.file_name),
            category=html.escape(_file_category(existing, categories)),
        ),
        reply_markup=duplicate_keyboard(token),
        parse_mode="HTML",
    )


async def _store_pending(
    message: Message, metadata: FileMetadata, session: AsyncSession, user_id: int
) -> None:
    error = _validate_metadata(metadata)
    if error:
        await message.answer(error)
        return
    service = FileService(session)
    duplicate = await service.find_duplicate(user_id, metadata.file_unique_id)
    token = pending_uploads.add(user_id, metadata)
    if duplicate is not None:
        await _duplicate_message(message, user_id, token, duplicate, session)
    else:
        await _show_category_prompt(message, user_id, token, metadata, session)


async def _album_flush(key: tuple[int, str]) -> None:
    await asyncio.sleep(1.0)
    album = _albums.pop(key, None)
    if album is None or not album.messages:
        return
    message = album.messages[0]
    user_id = album.user_id
    valid: list[FileMetadata] = []
    skipped: list[str] = []
    seen: set[str] = set()
    async with async_session_factory() as session:
        for item_message in album.messages:
            metadata = _metadata(item_message)
            if metadata is None:
                continue
            error = _validate_metadata(metadata)
            if error:
                skipped.append(
                    texts.UPLOAD_ALBUM_TOO_LARGE.format(name=metadata.file_name)
                )
                continue
            if metadata.file_unique_id in seen:
                skipped.append(
                    texts.UPLOAD_ALBUM_DUPLICATE.format(name=metadata.file_name)
                )
                continue
            seen.add(metadata.file_unique_id)
            if await FileService(session).find_duplicate(
                user_id, metadata.file_unique_id
            ):
                skipped.append(
                    texts.UPLOAD_ALBUM_DUPLICATE.format(name=metadata.file_name)
                )
                continue
            valid.append(metadata)
        if not valid:
            await message.answer(
                texts.UPLOAD_ALBUM_SKIPPED.format(items="; ".join(skipped))
            )
            return
        token = pending_uploads.add(user_id, valid)
        categories, suggested_id = await _categories(
            session, user_id, valid[0].file_type
        )
    prompt = texts.UPLOAD_CATEGORY_HEADER
    if len(categories) > 20:
        prompt += "\n" + texts.UPLOAD_CATEGORY_LIMIT_NOTE
    if skipped:
        prompt += "\n" + texts.UPLOAD_ALBUM_SKIPPED.format(items="; ".join(skipped))
    await message.answer(
        prompt, reply_markup=category_keyboard(categories, suggested_id, token)
    )


async def _receive(message: Message, session: AsyncSession, user_id: int) -> None:
    metadata = _metadata(message)
    if metadata is None:
        await message.answer(texts.UPLOAD_ZERO_OR_UNSUPPORTED)
        return
    media_group_id = message.media_group_id
    if media_group_id:
        key = (user_id, media_group_id)
        album = _albums.get(key)
        if album is None:
            task = asyncio.create_task(_album_flush(key))
            _albums[key] = _Album(user_id=user_id, messages=[message], task=task)
        else:
            album.messages.append(message)
        return
    await _store_pending(message, metadata, session, user_id)


@router.message(F.text == texts.UPLOAD_BUTTON)
async def upload_instruction(message: Message) -> None:
    """Explain how to send a file."""

    await message.answer(
        texts.UPLOAD_INSTRUCTIONS.format(limit=get_settings().max_file_size_mb)
    )


@router.message(F.document)
async def receive_document(
    message: Message, session: AsyncSession, db_user: User
) -> None:
    """Receive a document."""

    await _receive(message, session, db_user.id)


@router.message(F.photo)
async def receive_photo(message: Message, session: AsyncSession, db_user: User) -> None:
    """Receive a photo."""

    await _receive(message, session, db_user.id)


@router.message(F.video)
async def receive_video(message: Message, session: AsyncSession, db_user: User) -> None:
    """Receive a video."""

    await _receive(message, session, db_user.id)


@router.message(F.audio)
async def receive_audio(message: Message, session: AsyncSession, db_user: User) -> None:
    """Receive audio."""

    await _receive(message, session, db_user.id)


@router.message(F.voice)
async def receive_voice(message: Message, session: AsyncSession, db_user: User) -> None:
    """Receive a voice message."""

    await _receive(message, session, db_user.id)


@router.message(F.video_note)
async def receive_video_note(
    message: Message, session: AsyncSession, db_user: User
) -> None:
    """Receive a video note."""

    await _receive(message, session, db_user.id)


async def _save_pending(
    callback: CallbackQuery,
    token: str,
    category_id: int | None,
    uncategorized: bool,
    session: AsyncSession,
    user_id: int,
) -> None:
    pending = pending_uploads.pop(user_id, token)
    if pending is None:
        await callback.answer(texts.UPLOAD_EXPIRED, show_alert=False)
        return
    await callback.answer()
    service = FileService(session)
    categories = await CategoryService(session).list(user_id)
    saved = 0
    errors: list[str] = []
    for metadata in pending.items:
        try:
            file = await service.save_file(
                user_id=user_id,
                file_name=metadata.file_name,
                telegram_file_id=metadata.file_id,
                file_unique_id=metadata.file_unique_id,
                file_type=metadata.file_type,
                size=metadata.file_size or 0,
                category_id=category_id,
                mime_type=metadata.mime_type,
                allow_duplicate=pending.allow_duplicate,
                uncategorized=uncategorized,
            )
            saved += 1
            if len(pending.items) == 1 and callback.message:
                category = _file_category(file, categories)
                await callback.message.answer(
                    texts.UPLOAD_SAVED.format(
                        name=html.escape(file.file_name),
                        category=html.escape(category),
                    ),
                    reply_markup=open_keyboard(file.id),
                    parse_mode="HTML",
                )
        except DuplicateFile as error:
            if len(pending.items) == 1 and callback.message:
                retry_token = pending_uploads.add(
                    user_id, metadata, allow_duplicate=False
                )
                await _duplicate_message(
                    callback.message,
                    user_id,
                    retry_token,
                    error.existing_file,
                    session,
                )
            else:
                errors.append(
                    texts.UPLOAD_ALBUM_DUPLICATE.format(name=metadata.file_name)
                )
        except QuotaExceeded:
            used, count = await service.usage(user_id)
            settings = get_settings()
            errors.append(
                f"{metadata.file_name}: "
                + texts.UPLOAD_QUOTA.format(
                    used_mb=used / 1024 / 1024,
                    limit_mb=settings.user_quota_bytes / 1024 / 1024,
                    count=count,
                    limit_count=settings.user_quota_files,
                )
            )
    if len(pending.items) > 1 and callback.message:
        result = texts.UPLOAD_ALBUM_SAVED.format(count=saved)
        if errors:
            result += "\n" + texts.UPLOAD_ALBUM_SKIPPED.format(items="; ".join(errors))
        await callback.message.answer(result)
    elif len(pending.items) == 1 and errors and callback.message:
        await callback.message.answer(errors[0])


@router.callback_query(UploadCategoryCallback.filter())
async def choose_category(
    callback: CallbackQuery,
    callback_data: UploadCategoryCallback,
    session: AsyncSession,
    db_user: User,
) -> None:
    """Save pending uploads in the selected category."""

    await _save_pending(
        callback,
        callback_data.token,
        callback_data.category_id,
        False,
        session,
        db_user.id,
    )


@router.callback_query(UploadActionCallback.filter(F.action == "none"))
async def save_without_category(
    callback: CallbackQuery,
    callback_data: UploadActionCallback,
    session: AsyncSession,
    db_user: User,
) -> None:
    """Save pending uploads without a category."""

    await _save_pending(callback, callback_data.token, None, True, session, db_user.id)


@router.callback_query(UploadActionCallback.filter(F.action == "dup"))
async def confirm_duplicate(
    callback: CallbackQuery,
    callback_data: UploadActionCallback,
    session: AsyncSession,
    db_user: User,
) -> None:
    """Continue a duplicate upload to category selection."""

    pending = pending_uploads.get(db_user.id, callback_data.token)
    if pending is None or callback.message is None:
        await callback.answer(texts.UPLOAD_EXPIRED, show_alert=False)
        return
    pending.allow_duplicate = True
    await callback.answer()
    await _show_category_prompt(
        callback.message,
        db_user.id,
        callback_data.token,
        pending.items[0],
        session,
    )


@router.callback_query(UploadActionCallback.filter(F.action == "cancel"))
async def cancel_upload(
    callback: CallbackQuery,
    callback_data: UploadActionCallback,
    db_user: User,
) -> None:
    """Cancel and consume a pending upload."""

    pending = pending_uploads.pop(db_user.id, callback_data.token)
    if pending is None:
        await callback.answer(texts.UPLOAD_EXPIRED, show_alert=False)
        return
    await callback.answer()
    if callback.message:
        await callback.message.answer(texts.CANCEL)


@router.message()
async def unsupported_update(message: Message) -> None:
    """Explain that only supported file messages can be uploaded."""

    await message.answer(texts.UPLOAD_ZERO_OR_UNSUPPORTED)
