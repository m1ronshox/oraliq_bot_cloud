"""Unhandled update error handling."""

import logging

from aiogram.types import ErrorEvent
from sqlalchemy.exc import SQLAlchemyError

from bot.services.errors import ServiceError
from bot.utils import texts

logger = logging.getLogger(__name__)


async def handle_error(event: ErrorEvent) -> None:
    """Log unexpected exceptions without exposing update contents."""

    exception = event.exception
    if isinstance(exception, ServiceError):
        return
    update_id = getattr(event.update, "update_id", "unknown")
    update_type = getattr(event.update, "event_type", "unknown")
    if isinstance(exception, SQLAlchemyError):
        logger.error(
            "Database error while handling update type=%s id=%s",
            update_type,
            update_id,
            exc_info=(type(exception), exception, exception.__traceback__),
        )
    else:
        logger.error(
            "Unhandled update type=%s id=%s exception=%s",
            update_type,
            update_id,
            type(exception).__name__,
            exc_info=(type(exception), exception, exception.__traceback__),
        )
    update = event.update
    if update.message is not None:
        await update.message.answer(texts.UNEXPECTED_ERROR)
    elif update.callback_query is not None:
        await update.callback_query.answer(texts.UNEXPECTED_ERROR, show_alert=False)
