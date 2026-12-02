"""Application entry point."""

import asyncio
import logging
import sys

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.exceptions import TelegramConflictError
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand
from alembic.config import Config
from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, text
from sqlalchemy.engine import make_url

from bot.config import get_settings, normalize_database_url
from bot.db.session import async_session_factory, engine
from bot.handlers.admin import router as admin_router
from bot.handlers.categories import router as categories_router
from bot.handlers.files import router as files_router
from bot.handlers.search import router as search_router
from bot.handlers.start import router as start_router
from bot.handlers.upload import pending_uploads
from bot.handlers.upload import router as upload_router
from bot.health import start_health_server
from bot.logging_config import setup_logging
from bot.middlewares.db_session import DbSessionMiddleware
from bot.middlewares.errors import handle_error
from bot.middlewares.throttling import ThrottlingMiddleware
from bot.middlewares.user import UserMiddleware
from bot.preflight import PreflightError, validate_environment
from bot.utils import texts


async def check_database(logger: logging.Logger) -> bool:
    """Verify connectivity and that the database is migrated to the current head."""

    settings = get_settings()
    url = make_url(normalize_database_url(settings.database_url))
    dialect = url.get_backend_name()
    host = url.host or ("local" if dialect == "sqlite" else "unknown")
    port = url.port or (5432 if dialect == "postgresql" else "-")
    try:
        async with engine.connect() as connection:
            await connection.execute(text("SELECT 1"))
            has_version_table = await connection.run_sync(
                lambda sync_connection: inspect(sync_connection).has_table(
                    "alembic_version"
                )
            )
            if not has_version_table:
                logger.error(
                    "database migrations are missing; run: alembic upgrade head"
                )
                return False
            current_revision = await connection.run_sync(
                lambda sync_connection: MigrationContext.configure(
                    sync_connection
                ).get_current_revision()
            )
    except Exception as exc:
        logger.error(
            "database check failed: dialect=%s host=%s port=%s "
            "error=%s; check DATABASE_URL",
            dialect,
            host,
            port,
            type(exc).__name__,
        )
        return False

    script = ScriptDirectory.from_config(Config("alembic.ini"))
    head_revision = script.get_current_head()
    if current_revision != head_revision:
        logger.error(
            "database migrations are not up to date; run: alembic upgrade head"
        )
        return False
    return True


async def poll_with_retry(
    dispatcher: Dispatcher, bot: Bot, logger: logging.Logger
) -> None:
    """Keep polling after temporary Telegram long-polling conflicts."""

    backoff = 5
    while True:
        try:
            await dispatcher.start_polling(bot)
            return
        except TelegramConflictError:
            logger.warning(
                "Telegram polling conflict; retrying in %s seconds",
                backoff,
            )
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 60)


async def main() -> None:
    """Start the bot and poll for updates."""

    try:
        validate_environment()
    except PreflightError as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(1) from None

    settings = get_settings()
    setup_logging(settings.log_level)
    logger = logging.getLogger(__name__)
    health_runner = None
    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )
    dispatcher = Dispatcher(storage=MemoryStorage())
    dispatcher.update.middleware(DbSessionMiddleware(async_session_factory))
    dispatcher.update.middleware(UserMiddleware())
    dispatcher.update.middleware(ThrottlingMiddleware())
    dispatcher.include_router(start_router)
    dispatcher.include_router(admin_router)
    dispatcher.include_router(categories_router)
    dispatcher.include_router(search_router)
    dispatcher.include_router(files_router)
    dispatcher.include_router(upload_router)
    dispatcher.errors.register(handle_error)

    try:
        try:
            health_runner = await start_health_server(settings.port)
        except OSError:
            logger.error(
                "health server failed to bind on 0.0.0.0:%s; exiting",
                settings.port,
            )
            raise SystemExit(1) from None
        if not await check_database(logger):
            raise SystemExit(1)
        await bot.delete_webhook(drop_pending_updates=False)
        await bot.set_my_commands(
            [
                BotCommand(command="start", description=texts.COMMAND_START),
                BotCommand(command="help", description=texts.COMMAND_HELP),
                BotCommand(command="cancel", description=texts.COMMAND_CANCEL),
                BotCommand(command="search", description=texts.COMMAND_SEARCH),
                BotCommand(command="storage", description=texts.COMMAND_STORAGE),
            ]
        )
        me = await bot.get_me()
        logger.info("Starting bot polling as @%s", me.username or me.first_name)
        await pending_uploads.start_periodic_cleanup()
        await poll_with_retry(dispatcher, bot, logger)
    finally:
        await pending_uploads.close()
        if health_runner is not None:
            await health_runner.cleanup()
        await bot.session.close()
        logger.info("Bot session closed")


if __name__ == "__main__":
    asyncio.run(main())
