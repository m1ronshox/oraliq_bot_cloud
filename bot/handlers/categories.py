"""Category browsing and management handlers."""

import html

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import User
from bot.handlers.files import show_files_message
from bot.keyboards.library import CategoryCallback, categories_keyboard
from bot.services.categories import CategoryService
from bot.services.errors import (
    CategoryExists,
    CategoryNotFound,
    InvalidName,
    ProtectedCategory,
)
from bot.states import CategoryStates
from bot.utils import texts

router = Router(name="categories")


@router.message(F.text == texts.CATEGORIES_BUTTON)
async def categories_handler(
    message: Message, session: AsyncSession, db_user: User
) -> None:
    """Show the user's categories."""

    await _show_categories(message, session, db_user.id)


@router.callback_query(CategoryCallback.filter(F.action == "show"))
async def show_category(
    callback: CallbackQuery,
    callback_data: CategoryCallback,
    session: AsyncSession,
    db_user: User,
) -> None:
    """Show a category's files or return to the category list."""

    await callback.answer()
    if not isinstance(callback.message, Message):
        return
    message = callback.message
    if callback_data.category_id == 0:
        await _show_categories(message, session, db_user.id)
        return
    try:
        category = await CategoryService(session).get(
            db_user.id, callback_data.category_id
        )
        await show_files_message(
            message,
            session,
            db_user.id,
            callback_data.category_id,
            0,
            title=texts.CATEGORY_FILES_TITLE.format(name=html.escape(category.name)),
        )
    except CategoryNotFound:
        await message.answer(texts.CATEGORY_NOT_FOUND)


@router.callback_query(CategoryCallback.filter(F.action == "create"))
async def begin_category_create(callback: CallbackQuery, state: FSMContext) -> None:
    """Ask for a new category name."""

    await callback.answer()
    await state.set_state(CategoryStates.waiting_name)
    if isinstance(callback.message, Message):
        await callback.message.answer(texts.CATEGORY_ENTER_NAME)


@router.callback_query(CategoryCallback.filter(F.action == "rename"))
async def begin_category_rename(
    callback: CallbackQuery, callback_data: CategoryCallback, state: FSMContext
) -> None:
    """Ask for a replacement category name."""

    await callback.answer()
    await state.set_state(CategoryStates.waiting_name)
    await state.update_data(category_id=callback_data.category_id)
    if isinstance(callback.message, Message):
        await callback.message.answer(texts.CATEGORY_ENTER_NAME)


@router.callback_query(CategoryCallback.filter(F.action == "delete"))
async def delete_category(
    callback: CallbackQuery,
    callback_data: CategoryCallback,
    session: AsyncSession,
    db_user: User,
) -> None:
    """Delete a custom category and move its files to Boshqa."""

    await callback.answer()
    try:
        await CategoryService(session).delete(db_user.id, callback_data.category_id)
        if isinstance(callback.message, Message):
            await callback.message.answer(texts.CATEGORY_DELETED)
            await _show_categories(callback.message, session, db_user.id)
    except ProtectedCategory:
        if isinstance(callback.message, Message):
            await callback.message.answer(texts.CATEGORY_PROTECTED)
    except CategoryNotFound:
        if isinstance(callback.message, Message):
            await callback.message.answer(texts.CATEGORY_NOT_FOUND)


@router.callback_query(CategoryCallback.filter(F.action == "page"))
async def category_page(
    callback: CallbackQuery,
    callback_data: CategoryCallback,
    session: AsyncSession,
    db_user: User,
) -> None:
    """Render another bounded category page."""

    await callback.answer()
    if isinstance(callback.message, Message):
        await _show_categories(
            callback.message, session, db_user.id, callback_data.offset
        )


@router.message(CategoryStates.waiting_name)
async def category_name(
    message: Message, state: FSMContext, session: AsyncSession, db_user: User
) -> None:
    """Create or rename a category from the next text message."""

    if not message.text:
        await message.answer(texts.CATEGORY_INVALID)
        return
    data = await state.get_data()
    category_id = data.get("category_id")
    service = CategoryService(session)
    try:
        if category_id is None:
            category = await service.create(db_user.id, message.text)
            response = texts.CATEGORY_CREATED.format(name=html.escape(category.name))
        else:
            category = await service.rename(db_user.id, int(category_id), message.text)
            response = texts.CATEGORY_RENAMED.format(name=html.escape(category.name))
    except CategoryExists:
        await message.answer(texts.CATEGORY_EXISTS)
        return
    except InvalidName:
        await message.answer(texts.CATEGORY_INVALID)
        return
    except ProtectedCategory:
        await message.answer(texts.CATEGORY_PROTECTED)
        await state.clear()
        return
    except CategoryNotFound:
        await message.answer(texts.CATEGORY_NOT_FOUND)
        await state.clear()
        return
    await state.clear()
    await message.answer(response)
    await _show_categories(message, session, db_user.id)


async def _show_categories(
    message: Message, session: AsyncSession, user_id: int, page: int = 0
) -> None:
    """Render the category list."""

    categories = await CategoryService(session).list(user_id)
    title = texts.CATEGORIES_TITLE
    if len(categories) > 20:
        title += f"\n{texts.CATEGORY_PAGE_NOTE}"
    await message.answer(title, reply_markup=categories_keyboard(categories, page))
