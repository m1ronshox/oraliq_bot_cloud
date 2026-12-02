"""Start, help and cancellation handlers."""

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from bot.keyboards.main_menu import main_menu
from bot.services.users import UserService
from bot.utils import texts

router = Router(name="start")


@router.message(Command("start"))
async def start_handler(
    message: Message, state: FSMContext, session: AsyncSession
) -> None:
    """Register the user and show the main menu."""

    user = message.from_user
    if user is None:
        return
    registered = await UserService(session).register(
        user.id, user.username, user.full_name
    )
    await UserService(session).ensure_default_categories(registered.id)
    await state.clear()
    await message.answer(
        texts.START_GREETING.format(name=user.first_name), reply_markup=main_menu()
    )


@router.message(Command("help"))
@router.message(F.text == texts.HELP_BUTTON)
async def help_handler(message: Message) -> None:
    """Show the short usage guide."""

    await message.answer(texts.HELP, reply_markup=main_menu())


@router.message(Command("cancel"))
async def cancel_handler(message: Message, state: FSMContext) -> None:
    """Clear the FSM state and return to the menu."""

    await state.clear()
    await message.answer(texts.CANCELLED, reply_markup=main_menu())
