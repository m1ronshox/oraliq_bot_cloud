"""Private-chat user loading middleware."""

from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.enums import ChatType

from bot.services.users import UserService


class UserMiddleware(BaseMiddleware):
    """Load or create the database user for private Telegram updates."""

    async def __call__(
        self,
        handler: Callable[[Any, dict[str, Any]], Awaitable[Any]],
        event: Any,
        data: dict[str, Any],
    ) -> Any:
        message = event if hasattr(event, "chat") else getattr(event, "message", None)
        callback = getattr(event, "callback_query", None)
        if message is None and callback is not None:
            message = getattr(callback, "message", None)
        telegram_user = (
            getattr(event, "from_user", None)
            or getattr(callback, "from_user", None)
            or getattr(message, "from_user", None)
        )
        if message is None or telegram_user is None:
            return await handler(event, data)
        if getattr(message.chat, "type", None) != ChatType.PRIVATE:
            return await handler(event, data)
        session = data.get("session")
        if session is not None:
            data["db_user"] = await UserService(session).register(
                telegram_id=telegram_user.id,
                username=telegram_user.username,
                full_name=telegram_user.full_name,
            )
        return await handler(event, data)
