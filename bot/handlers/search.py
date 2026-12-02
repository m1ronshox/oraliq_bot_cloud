"""File-name search handlers."""

import html

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import get_settings
from bot.db.models import User
from bot.keyboards.library import FileCallback, SearchPageCallback
from bot.services.errors import InvalidName
from bot.services.search import SearchService
from bot.states import SearchStates
from bot.utils import texts

router = Router(name="search")


@router.message(F.text == texts.SEARCH_BUTTON)
@router.message(Command("search"))
async def search_handler(message: Message, state: FSMContext) -> None:
    """Ask the user for a file-name query."""

    await state.set_state(SearchStates.waiting_query)
    await message.answer(texts.SEARCH_ENTER)


@router.message(SearchStates.waiting_query)
async def search_query(
    message: Message, state: FSMContext, session: AsyncSession, db_user: User
) -> None:
    """Search files using the next text message."""

    if not message.text:
        await message.answer(texts.SEARCH_INVALID)
        return
    try:
        normalized = SearchService.normalize_query(message.text)
        await state.update_data(search_query=normalized)
        await _show_results(message, session, db_user.id, normalized, 0)
    except InvalidName:
        await message.answer(texts.SEARCH_INVALID)
        return


@router.callback_query(SearchPageCallback.filter())
async def search_page(
    callback: CallbackQuery,
    callback_data: SearchPageCallback,
    state: FSMContext,
    session: AsyncSession,
    db_user: User,
) -> None:
    """Render another page of the last search."""

    data = await state.get_data()
    query = data.get("search_query")
    if not isinstance(query, str):
        await callback.answer(texts.SEARCH_INVALID, show_alert=False)
        return
    await callback.answer()
    if isinstance(callback.message, Message):
        await _show_results(
            callback.message, session, db_user.id, query, callback_data.offset
        )


async def _show_results(
    message: Message,
    session: AsyncSession,
    user_id: int,
    query: str,
    page: int,
) -> None:
    """Render one page of search results."""

    service = SearchService(session)
    normalized = service.normalize_query(query)
    # Keep the query in FSM storage so pagination callbacks can reuse it.
    page_size = get_settings().page_size
    offset = max(0, page) * page_size
    files = await service.search(user_id, normalized, offset, page_size)
    total = await service.count(user_id, normalized)
    if not files:
        await message.answer(texts.SEARCH_EMPTY)
        return
    lines = [texts.SEARCH_RESULTS.format(query=html.escape(normalized))]
    for file in files:
        lines.append(
            texts.FILES_ITEM.format(
                name=html.escape(file.file_name),
                category=texts.UPLOAD_NO_CATEGORY,
                size=file.size / 1024 / 1024,
            )
        )
    total_pages = (total + page_size - 1) // page_size
    from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

    buttons = [
        [
            InlineKeyboardButton(
                text=file.file_name[:48],
                callback_data=FileCallback(action="open", file_id=file.id).pack(),
            )
        ]
        for file in files
    ]
    navigation: list[InlineKeyboardButton] = []
    if page > 0:
        navigation.append(
            InlineKeyboardButton(
                text=texts.PAGE_PREVIOUS,
                callback_data=SearchPageCallback(offset=page - 1).pack(),
            )
        )
    if page + 1 < total_pages:
        navigation.append(
            InlineKeyboardButton(
                text=texts.PAGE_NEXT,
                callback_data=SearchPageCallback(offset=page + 1).pack(),
            )
        )
    if navigation:
        buttons.append(navigation)
    await message.answer(
        "\n".join(lines),
        parse_mode="HTML",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )
