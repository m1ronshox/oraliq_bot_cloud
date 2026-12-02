"""Admin statistics and announcement delivery."""

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramRetryAfter
from sqlalchemy.ext.asyncio import AsyncSession

from bot.repositories.users import UserRepository
from bot.services import transactional

logger = logging.getLogger(__name__)


class AdminService:
    """Provide account totals and deliver announcements in bounded batches."""

    def __init__(self, session: AsyncSession, page_size: int) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.page_size = page_size

    @transactional
    async def count_registered(self) -> int:
        """Return the number of registered users."""

        return await self.users.count_registered()

    @transactional
    async def _recipients(self, after_id: int) -> list[int]:
        return await self.users.broadcast_recipients(after_id, self.page_size)

    async def broadcast(self, bot: Bot, message: str) -> tuple[int, int]:
        """Send plain text to registered users and count delivery outcomes."""

        sent = failed = 0
        after_id = 0
        while recipients := await self._recipients(after_id):
            for chat_id in recipients:
                try:
                    try:
                        await bot.send_message(chat_id, message, parse_mode=None)
                    except TelegramRetryAfter as exc:
                        await asyncio.sleep(exc.retry_after)
                        await bot.send_message(chat_id, message, parse_mode=None)
                except TelegramAPIError as exc:
                    failed += 1
                    logger.debug("Broadcast delivery failed: %s", type(exc).__name__)
                else:
                    sent += 1
                await asyncio.sleep(0.05)
            after_id = recipients[-1]
        return sent, failed
