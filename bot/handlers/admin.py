"""Private Telegram admin commands."""

from asyncio import Lock

from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import Command, CommandObject
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import get_settings
from bot.services.admin import AdminService
from bot.utils import texts

router = Router(name="admin")
router.message.filter(F.chat.type == ChatType.PRIVATE)
broadcast_lock = Lock()


@router.message(Command("admin"))
async def admin_handler(message: Message, session: AsyncSession) -> None:
    """Show the account count and announcement instructions to the admin."""

    settings = get_settings()
    if message.from_user is None:
        return
    if message.from_user.id != settings.admin_telegram_id:
        await message.answer(texts.ADMIN_ACCESS_DENIED.format(id=message.from_user.id))
        return
    count = await AdminService(session, settings.page_size).count_registered()
    await message.answer(texts.ADMIN_PANEL.format(count=count))


@router.message(Command("broadcast"))
async def broadcast_handler(
    message: Message, command: CommandObject, session: AsyncSession, bot: Bot
) -> None:
    """Send the admin's announcement and report its results."""

    settings = get_settings()
    if message.from_user is None or message.from_user.id != settings.admin_telegram_id:
        return
    announcement = (command.args or "").strip()
    if not announcement:
        await message.answer(texts.ADMIN_BROADCAST_USAGE)
        return
    if broadcast_lock.locked():
        await message.answer(texts.ADMIN_BROADCAST_BUSY)
        return

    async with broadcast_lock:
        await message.answer(texts.ADMIN_BROADCAST_STARTED)
        sent, failed = await AdminService(session, settings.page_size).broadcast(
            bot, announcement
        )
        await message.answer(
            texts.ADMIN_BROADCAST_RESULT.format(sent=sent, failed=failed)
        )
