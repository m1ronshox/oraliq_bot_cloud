"""Tests for repository ownership and service behavior."""

import os
from collections.abc import AsyncIterator
from typing import Any
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import event, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from bot.config import get_settings
from bot.db.base import Base
from bot.db.models import File, FileType, User
from bot.repositories.categories import CategoryRepository
from bot.repositories.files import FileRepository
from bot.repositories.users import UserRepository
from bot.services.categories import CategoryService
from bot.services.errors import (
    CategoryExists,
    CategoryNotFound,
    DuplicateFile,
    FileNotFound,
    InvalidName,
    ProtectedCategory,
    QuotaExceeded,
)
from bot.services.files import ALL, FileService
from bot.services.search import SearchService
from bot.services.users import DEFAULT_CATEGORIES, UserService

SESSION_DATABASES = [
    pytest.param("sqlite", id="sqlite"),
    pytest.param("pg", id="pg", marks=pytest.mark.pg),
]


@pytest_asyncio.fixture(params=SESSION_DATABASES)
async def session_factory(
    request: pytest.FixtureRequest,
) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    if request.param == "pg":
        if not os.getenv("TEST_DATABASE_URL"):
            pytest.skip("TEST_DATABASE_URL is not configured")
        database_url = os.environ["TEST_DATABASE_URL"]
        schema = f"test_bot_{uuid4().hex}"
        admin_engine = create_async_engine(database_url)
        async with admin_engine.begin() as connection:
            await connection.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
            await connection.execute(text(f'CREATE SCHEMA "{schema}"'))
        await admin_engine.dispose()
        engine = create_async_engine(
            database_url,
            connect_args={"server_settings": {"search_path": f"{schema},public"}},
        )
        try:
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
            yield async_sessionmaker(engine, expire_on_commit=False)
        finally:
            await engine.dispose()
            admin_engine = create_async_engine(database_url)
            async with admin_engine.begin() as connection:
                await connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin_engine.dispose()
        return

    engine = create_async_engine("sqlite+aiosqlite://")

    @event.listens_for(engine.sync_engine, "connect")
    def enable_foreign_keys(dbapi_connection: Any, _connection_record: object) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    yield async_sessionmaker(engine, expire_on_commit=False)
    await engine.dispose()


async def _create_user(session: AsyncSession, telegram_id: int) -> User:
    user = User(telegram_id=telegram_id)
    session.add(user)
    await session.flush()
    return user


async def _create_file(
    repository: FileRepository,
    user_id: int,
    name: str = "file.txt",
    unique_id: str = "unique",
    category_id: int | None = None,
    size: int = 5,
) -> File:
    return await repository.add(
        user_id=user_id,
        file_name=name,
        telegram_file_id=f"telegram-{unique_id}",
        file_unique_id=unique_id,
        file_type=FileType.DOCUMENT,
        size=size,
        category_id=category_id,
    )


async def test_user_repository_get_create_and_profile_refresh(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        repository = UserRepository(session)
        assert await repository.get_by_telegram_id(1) is None

        user = await repository.create(1, "first", "First")
        await session.commit()
        assert await repository.get_by_telegram_id(1) == user

        updated = await repository.get_or_create(1, "second", "Second")
        assert updated.id == user.id
        assert updated.username == "second"
        assert updated.full_name == "Second"

        created = await repository.get_or_create(2, "another", "Another")
        assert created.telegram_id == 2
        await session.commit()


async def test_category_repository_scopes_every_operation(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        owner = await _create_user(session, 10)
        other = await _create_user(session, 20)
        repository = CategoryRepository(session)
        own_category = await repository.create(owner.id, "Personal")
        other_category = await repository.create(other.id, "Private")
        await _create_file(
            FileRepository(session),
            other.id,
            "private.txt",
            "category-private",
            other_category.id,
        )
        await _create_file(
            FileRepository(session),
            owner.id,
            "personal.txt",
            "category-own",
            own_category.id,
        )
        await session.commit()

        assert [c.id for c in await repository.list(owner.id)] == [own_category.id]
        assert await repository.get(owner.id, other_category.id) is None
        assert await repository.get_by_name(owner.id, "PRIVATE") is None
        assert await repository.count_files(owner.id, other_category.id) == 0
        assert await repository.count_files(owner.id, own_category.id) == 1
        assert await repository.rename(owner.id, other_category.id, "Changed") is None
        assert not await repository.delete(owner.id, other_category.id)

        renamed = await repository.rename(owner.id, own_category.id, "Renamed")
        assert renamed is not None and renamed.name == "Renamed"
        assert await repository.get_by_name(owner.id, "RENAMED") == own_category
        assert await repository.delete(owner.id, own_category.id)
        await session.commit()
        assert await repository.get(owner.id, own_category.id) is None


async def test_file_repository_ownership_and_soft_delete_filters(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        owner = await _create_user(session, 11)
        other = await _create_user(session, 21)
        categories = CategoryRepository(session)
        own_category = await categories.create(owner.id, "Own")
        other_category = await categories.create(other.id, "Other")
        repository = FileRepository(session)
        own_file = await _create_file(
            repository, owner.id, "own.txt", "own", own_category.id
        )
        other_file = await _create_file(
            repository, other.id, "private.txt", "private", other_category.id
        )
        await session.commit()

        assert await repository.get(owner.id, other_file.id) is None
        assert (
            await repository.get(owner.id, other_file.id, include_deleted=True) is None
        )
        assert (
            await repository.list_by_category(owner.id, other_category.id, 0, 8) == []
        )
        assert await repository.count_by_category(owner.id, other_category.id) == 0
        assert await repository.search_by_name(owner.id, "private", 0, 8) == []
        assert await repository.count_search(owner.id, "private") == 0
        assert await repository.find_duplicate(owner.id, "private") is None
        assert await repository.usage(owner.id) == (5, 1)

        assert (
            await repository.move_to_category(owner.id, other_file.id, own_category.id)
            is None
        )
        assert (
            await repository.move_to_category(owner.id, own_file.id, other_category.id)
            is None
        )
        assert await repository.rename(owner.id, other_file.id, "stolen.txt") is None
        assert await repository.soft_delete(owner.id, other_file.id) is None

        assert await repository.list_by_category(owner.id, own_category.id, 0, 8) == [
            own_file
        ]
        assert await repository.count_by_category(owner.id, own_category.id) == 1
        assert await repository.search_by_name(owner.id, "OWN", 0, 8) == [own_file]
        assert await repository.count_search(owner.id, "own") == 1
        assert await repository.find_duplicate(owner.id, "own") == own_file
        moved = await repository.move_to_category(owner.id, own_file.id, None)
        assert moved is not None and moved.category_id is None
        renamed = await repository.rename(owner.id, own_file.id, "renamed.txt")
        assert renamed is not None and renamed.file_name == "renamed.txt"
        await repository.soft_delete(owner.id, own_file.id)
        await session.commit()
        assert await repository.get(owner.id, own_file.id) is None
        assert await repository.get(owner.id, own_file.id, include_deleted=True)
        assert await repository.find_duplicate(owner.id, "own") is None
        assert await repository.usage(owner.id) == (0, 0)

        source = await categories.create(owner.id, "Source")
        moved_file = await _create_file(
            repository, owner.id, "to move.txt", "move", source.id
        )
        await session.commit()
        assert (
            await repository.reassign_category_files(
                other.id, source.id, own_category.id
            )
            == 0
        )
        assert (
            await repository.reassign_category_files(
                owner.id, source.id, own_category.id
            )
            == 1
        )
        assert moved_file.category_id == own_category.id


async def test_services_register_defaults_and_enforce_category_rules(
    session_factory: async_sessionmaker[AsyncSession],
) -> None:
    async with session_factory() as session:
        user = await UserService(session).register(30, "first", "User")
        user_id = user.id
        categories = await CategoryService(session).list(user.id)
        boshqa_id = next(c.id for c in categories if c.name == "Boshqa")
        assert {category.name for category in categories} == set(DEFAULT_CATEGORIES)
        assert all(category.is_default for category in categories)

        user = await UserService(session).register(30, "updated", "Updated")
        user_id = user.id
        assert user.username == "updated"
        assert len(await CategoryService(session).list(user.id)) == 5

        service = CategoryService(session)
        custom = await service.create(user_id, "  Archive  ")
        custom_id = custom.id
        assert custom.name == "Archive"
        with pytest.raises(CategoryExists):
            await service.create(user_id, "archive")
        with pytest.raises(InvalidName):
            await service.create(user_id, "   ")
        with pytest.raises(ProtectedCategory):
            await service.delete(user_id, boshqa_id)
        with pytest.raises(CategoryNotFound):
            await service.get(user_id, custom_id + 100)
        attached = await FileRepository(session).add(
            user_id,
            "archive.txt",
            "archive-telegram",
            "archive-unique",
            FileType.DOCUMENT,
            1,
            category_id=custom_id,
        )
        attached_id = attached.id
        await FileRepository(session).soft_delete(user_id, attached.id)
        await session.commit()
        await service.delete(user_id, custom_id)
        with pytest.raises(CategoryNotFound):
            await service.get(user_id, custom_id)
        other_category = await service.get(user_id, boshqa_id)
        attached = await FileRepository(session).get(user_id, attached_id, True)
        assert attached is not None
        assert attached.category_id == other_category.id
        assert attached.is_deleted


async def test_file_service_quota_duplicates_category_and_search(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BOT_TOKEN", "test-token")
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite://")
    monkeypatch.setenv("MAX_FILE_SIZE_MB", "100")
    monkeypatch.setenv("USER_QUOTA_BYTES", "10")
    monkeypatch.setenv("USER_QUOTA_FILES", "2")
    get_settings.cache_clear()
    try:
        async with session_factory() as session:
            user = await UserService(session).register(40)
            user_id = user.id
            service = FileService(session)
            first = await service.save_file(
                user_id,
                "budget%_file.txt",
                "tg-1",
                "u-1",
                FileType.DOCUMENT,
                6,
            )
            original_category_id = first.category_id
            first_id = first.id
            assert first.category_id is not None
            with pytest.raises(DuplicateFile) as duplicate_error:
                await service.save_file(
                    user_id,
                    "different.txt",
                    "tg-2",
                    "u-1",
                    FileType.DOCUMENT,
                    1,
                )
            assert duplicate_error.value.existing_file.file_name == "budget%_file.txt"
            assert (
                duplicate_error.value.existing_file.category_id == original_category_id
            )
            duplicate_copy = await service.save_file(
                user_id,
                "duplicate-copy.txt",
                "tg-copy",
                "u-1",
                FileType.DOCUMENT,
                1,
                allow_duplicate=True,
            )
            assert duplicate_copy.id != first_id
            with pytest.raises(QuotaExceeded):
                await service.save_file(
                    user_id,
                    "large.txt",
                    "tg-3",
                    "u-2",
                    FileType.DOCUMENT,
                    5,
                )

            search_service = SearchService(session)
            assert await search_service.search(user_id, "  budget%_file  ") == [first]
            assert await search_service.count(user_id, "budget%_file") == 1
            with pytest.raises(InvalidName):
                await search_service.search(user_id, " x ")

            other = await UserService(session).register(41)
            assert await search_service.search(other.id, "budget%_file") == []
            other_id = other.id
            for index in range(2):
                await service.save_file(
                    other_id,
                    f"other-{index}.txt",
                    f"other-tg-{index}",
                    f"other-u-{index}",
                    FileType.DOCUMENT,
                    1,
                )
            with pytest.raises(QuotaExceeded):
                await service.save_file(
                    other_id,
                    "over-count.txt",
                    "other-tg-over",
                    "other-u-over",
                    FileType.DOCUMENT,
                    1,
                )

            file_repository = FileRepository(session)
            terms = (
                ("o'", "o'zbek g'isht shahar choy"),
                ("g'", "o'zbek g'isht shahar choy"),
                ("sh", "o'zbek g'isht shahar choy"),
                ("ch", "o'zbek g'isht shahar choy"),
                ("Ўзб", "Ўзбекистон файл"),
            )
            for index, (query, name) in enumerate(terms, start=10):
                await _create_file(
                    file_repository,
                    user_id,
                    name,
                    f"search-{index}",
                )
            await session.commit()
            for query, _ in terms:
                results = await search_service.search(user_id, query)
                assert results

            renamed = await service.rename(user_id, first_id, "  renamed.txt ")
            assert renamed.file_name == "renamed.txt"
            moved = await service.move(
                user_id,
                first_id,
                next(
                    category.id
                    for category in await CategoryService(session).list(user_id)
                    if category.name == "Boshqa"
                ),
            )
            assert moved.category_id != original_category_id
            await service.soft_delete(user_id, first_id)
            with pytest.raises(FileNotFound):
                await service.rename(user_id, first_id, "gone.txt")
    finally:
        get_settings.cache_clear()


async def test_file_service_suggests_categories_for_every_file_type(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BOT_TOKEN", "test-token")
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite://")
    monkeypatch.setenv("MAX_FILE_SIZE_MB", "20")
    monkeypatch.setenv("USER_QUOTA_BYTES", "1024")
    monkeypatch.setenv("USER_QUOTA_FILES", "10")
    get_settings.cache_clear()
    try:
        async with session_factory() as session:
            user = await UserService(session).register(50)
            service = FileService(session)
            expected = {
                FileType.DOCUMENT: "Hujjatlar",
                FileType.PHOTO: "Rasmlar",
                FileType.VIDEO: "Videolar",
                FileType.AUDIO: "Audio",
                FileType.VOICE: "Audio",
                FileType.OTHER: "Boshqa",
            }
            categories = {
                category.name: category
                for category in await CategoryService(session).list(user.id)
            }
            for index, (file_type, category_name) in enumerate(expected.items()):
                stored = await service.save_file(
                    user.id,
                    f"typed-{index}",
                    f"telegram-{index}",
                    f"unique-{index}",
                    file_type,
                    1,
                )
                assert stored.category_id == categories[category_name].id
    finally:
        get_settings.cache_clear()


async def test_file_service_deleted_restore_all_mode_and_ownership(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("BOT_TOKEN", "test-token")
    monkeypatch.setenv("DATABASE_URL", "sqlite+aiosqlite://")
    monkeypatch.setenv("MAX_FILE_SIZE_MB", "20")
    monkeypatch.setenv("USER_QUOTA_BYTES", "100")
    monkeypatch.setenv("USER_QUOTA_FILES", "3")
    get_settings.cache_clear()
    try:
        async with session_factory() as session:
            owner = await UserService(session).register(60)
            owner_id = owner.id
            other = await UserService(session).register(61)
            other_id = other.id
            service = FileService(session)

            owner_files = [
                await service.save_file(
                    owner_id,
                    f"owner-{index}.txt",
                    f"owner-tg-{index}",
                    f"owner-unique-{index}",
                    FileType.DOCUMENT,
                    2,
                )
                for index in range(3)
            ]
            own_file_ids = [file.id for file in owner_files]
            other_file = await service.save_file(
                other_id,
                "other.txt",
                "other-tg",
                "other-unique",
                FileType.DOCUMENT,
                1,
            )
            other_file_id = other_file.id

            all_files = await service.list_by_category(owner_id, ALL, 0, 10)
            assert [file.id for file in all_files] == list(reversed(own_file_ids))
            assert await service.count_by_category(owner_id, ALL) == 3
            assert await service.list_by_category(owner_id, ALL, 1, 1) == [all_files[1]]
            assert await service.list_by_category(owner_id, None, 0, 10) == []
            assert await service.get(owner_id, own_file_ids[0]) == owner_files[0]
            assert await service.find_duplicate(owner_id, "owner-unique-1")
            suggested = await service.suggest_category(owner_id, FileType.PHOTO)
            assert suggested.name == "Rasmlar"

            deleted = await service.soft_delete(owner_id, own_file_ids[0])
            deleted_id = deleted.id
            assert await service.count_deleted(owner_id) == 1
            assert await service.list_deleted(owner_id, 0, 10) == [deleted]

            with pytest.raises(FileNotFound):
                await service.get(other_id, deleted_id)
            with pytest.raises(FileNotFound):
                await service.restore(other_id, deleted_id)
            assert await service.list_by_category(other_id, ALL, 0, 10) == [other_file]
            assert await service.list_deleted(other_id, 0, 10) == []
            assert await service.count_deleted(other_id) == 0
            assert await service.get(other_id, other_file_id) == other_file
            assert await service.find_duplicate(other_id, "owner-unique-0") is None
            assert (
                await service.suggest_category(other_id, FileType.PHOTO)
            ).user_id == (other_id)

            monkeypatch.setenv("USER_QUOTA_BYTES", "3")
            get_settings.cache_clear()
            with pytest.raises(QuotaExceeded):
                await service.restore(owner_id, deleted_id)

            monkeypatch.setenv("USER_QUOTA_BYTES", "100")
            monkeypatch.setenv("USER_QUOTA_FILES", "2")
            get_settings.cache_clear()
            with pytest.raises(QuotaExceeded):
                await service.restore(owner_id, deleted_id)

            monkeypatch.setenv("USER_QUOTA_BYTES", "6")
            monkeypatch.setenv("USER_QUOTA_FILES", "3")
            get_settings.cache_clear()
            restored = await service.restore(owner_id, deleted_id)
            assert not restored.is_deleted
            assert restored.deleted_at is None
            assert await service.count_deleted(owner_id) == 0
            assert await service.count_by_category(owner_id, ALL) == 3
    finally:
        get_settings.cache_clear()


async def test_failed_service_operation_rolls_back_partial_changes(
    session_factory: async_sessionmaker[AsyncSession],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async with session_factory() as session:
        user = await UserService(session).register(70)
        user_id = user.id
        categories = CategoryService(session)
        custom = await categories.create(user_id, "Temporary")
        category_id = custom.id
        file = await FileRepository(session).add(
            user_id,
            "temporary.txt",
            "temporary-telegram",
            "temporary-unique",
            FileType.DOCUMENT,
            1,
            category_id=category_id,
        )
        file_id = file.id
        await session.commit()

        service = CategoryService(session)
        original_reassign = service.files.reassign_category_files

        async def fail_after_reassign(*args: Any, **kwargs: Any) -> int:
            await original_reassign(*args, **kwargs)
            raise RuntimeError("Simulated failure after reassign")

        monkeypatch.setattr(
            service.files, "reassign_category_files", fail_after_reassign
        )
        with pytest.raises(RuntimeError, match="Simulated failure"):
            await service.delete(user_id, category_id)

        assert await categories.get(user_id, category_id) is not None
        unchanged_file = await FileRepository(session).get(
            user_id, file_id, include_deleted=True
        )
        assert unchanged_file is not None
        assert unchanged_file.category_id == category_id
