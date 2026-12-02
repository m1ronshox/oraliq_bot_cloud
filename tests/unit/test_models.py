"""Tests for database models."""

from typing import Any

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from bot.db.base import Base
from bot.db.models import Category, File, FileType, User


async def test_models_unique_names_and_foreign_key_actions() -> None:
    engine = create_async_engine("sqlite+aiosqlite://")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(dbapi_connection: Any, _connection_record: object) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with session_factory() as session:
        user = User(telegram_id=12345, username="test", full_name="Test User")
        session.add(user)
        await session.flush()

        category = Category(user_id=user.id, name="Documents")
        file = File(
            user_id=user.id,
            category_id=None,
            file_name="report.pdf",
            telegram_file_id="telegram-id",
            file_unique_id="unique-id",
            file_type=FileType.DOCUMENT,
            mime_type="application/pdf",
            size=1024,
        )
        session.add_all([category, file])
        await session.commit()
        category_id = category.id
        file_id = file.id
        user_id = user.id

    with pytest.raises(IntegrityError):
        async with session_factory() as session:
            session.add(Category(user_id=user_id, name="documents"))
            await session.commit()

    async with session_factory() as session:
        session.add(Category(user_id=user_id, name="Pictures"))
        await session.commit()

    async with session_factory() as session:
        category = await session.get(Category, category_id)
        file = await session.get(File, file_id)
        assert category is not None
        assert file is not None

        file.category_id = category_id
        await session.commit()

        await session.delete(category)
        await session.commit()
        await session.refresh(file)
        assert file.category_id is None

        user = await session.get(User, user_id)
        assert user is not None
        await session.delete(user)
        await session.commit()

    async with session_factory() as session:
        assert await session.scalar(select(Category.id)) is None
        assert await session.scalar(select(File.id)) is None
        assert await session.scalar(select(User.id)) is None

    await engine.dispose()
