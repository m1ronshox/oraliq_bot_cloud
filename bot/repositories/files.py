"""File data access."""

from datetime import UTC, datetime
from typing import Literal, cast

from sqlalchemy import func, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from bot.db.models import Category, File, FileType

ALL: Literal["all"] = "all"
CategoryFilter = int | None | Literal["all"]


def _escaped_like_pattern(query: str) -> str:
    escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


class FileRepository:
    """User-scoped queries and persistence operations for files."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def add(
        self,
        user_id: int,
        file_name: str,
        telegram_file_id: str,
        file_unique_id: str,
        file_type: FileType,
        size: int,
        category_id: int | None = None,
        mime_type: str | None = None,
    ) -> File:
        """Create a file after validating the optional category ownership."""

        if category_id is not None:
            owned_category = await self.session.scalar(
                select(Category.id).where(
                    Category.id == category_id,
                    Category.user_id == user_id,
                )
            )
            if owned_category is None:
                raise ValueError("Category does not belong to user")

        file = File(
            user_id=user_id,
            category_id=category_id,
            file_name=file_name,
            telegram_file_id=telegram_file_id,
            file_unique_id=file_unique_id,
            file_type=file_type,
            mime_type=mime_type,
            size=size,
        )
        self.session.add(file)
        await self.session.flush()
        return file

    async def get(
        self, user_id: int, file_id: int, include_deleted: bool = False
    ) -> File | None:
        """Get a user's file, excluding soft-deleted files by default."""

        statement = select(File).where(
            File.user_id == user_id,
            File.id == file_id,
        )
        if not include_deleted:
            statement = statement.where(File.is_deleted.is_(False))
        return await self.session.scalar(statement)

    async def list_by_category(
        self,
        user_id: int,
        category_id: CategoryFilter,
        offset: int,
        limit: int,
    ) -> list[File]:
        """List active files in one of a user's categories, newest first."""

        conditions = [File.user_id == user_id, File.is_deleted.is_(False)]
        if category_id != ALL:
            conditions.append(
                File.category_id == category_id
                if category_id is not None
                else File.category_id.is_(None)
            )
        statement = (
            select(File)
            .where(*conditions)
            .order_by(File.uploaded_at.desc(), File.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list((await self.session.scalars(statement)).all())

    async def count_by_category(self, user_id: int, category_id: CategoryFilter) -> int:
        """Count active files in one of a user's categories."""

        conditions = [File.user_id == user_id, File.is_deleted.is_(False)]
        if category_id != ALL:
            conditions.append(
                File.category_id == category_id
                if category_id is not None
                else File.category_id.is_(None)
            )
        statement = select(func.count(File.id)).where(*conditions)
        return int(await self.session.scalar(statement) or 0)

    async def search_by_name(
        self,
        user_id: int,
        query: str,
        offset: int,
        limit: int,
    ) -> list[File]:
        """Search active files by a literal case-insensitive substring."""

        statement = select(File).where(
            File.user_id == user_id,
            File.is_deleted.is_(False),
            self._name_matches(query),
        )
        if self.session.get_bind().dialect.name == "postgresql":
            statement = statement.order_by(
                func.similarity(File.file_name, query).desc(),
                File.uploaded_at.desc(),
                File.id.desc(),
            )
        else:
            statement = statement.order_by(File.uploaded_at.desc(), File.id.desc())
        statement = statement.offset(offset).limit(limit)
        return list((await self.session.scalars(statement)).all())

    async def count_search(self, user_id: int, query: str) -> int:
        """Count active files matching a literal case-insensitive substring."""

        statement = select(func.count(File.id)).where(
            File.user_id == user_id,
            File.is_deleted.is_(False),
            self._name_matches(query),
        )
        return int(await self.session.scalar(statement) or 0)

    def _name_matches(self, query: str) -> ColumnElement[bool]:
        pattern = _escaped_like_pattern(query)
        if self.session.get_bind().dialect.name == "postgresql":
            # Match the expression used by the PostgreSQL trigram index.
            return func.lower(File.file_name).like(func.lower(pattern), escape="\\")
        return File.file_name.ilike(pattern, escape="\\")

    async def move_to_category(
        self, user_id: int, file_id: int, category_id: int | None
    ) -> File | None:
        """Move an active file to a category owned by the same user."""

        if category_id is not None:
            category = await self.session.scalar(
                select(Category.id).where(
                    Category.id == category_id,
                    Category.user_id == user_id,
                )
            )
            if category is None:
                return None

        file = await self.get(user_id, file_id)
        if file is None:
            return None
        file.category_id = category_id
        await self.session.flush()
        return file

    async def rename(self, user_id: int, file_id: int, name: str) -> File | None:
        """Rename an active file owned by the user."""

        file = await self.get(user_id, file_id)
        if file is None:
            return None
        file.file_name = name
        await self.session.flush()
        return file

    async def soft_delete(self, user_id: int, file_id: int) -> File | None:
        """Soft-delete an active file owned by the user."""

        file = await self.get(user_id, file_id)
        if file is None:
            return None
        file.is_deleted = True
        file.deleted_at = datetime.now(UTC)
        await self.session.flush()
        return file

    async def find_duplicate(self, user_id: int, file_unique_id: str) -> File | None:
        """Find an active file with the same Telegram unique identifier."""

        statement = select(File).where(
            File.user_id == user_id,
            File.file_unique_id == file_unique_id,
            File.is_deleted.is_(False),
        )
        return await self.session.scalar(statement)

    async def restore(self, user_id: int, file_id: int) -> File | None:
        """Restore a soft-deleted file owned by the user."""

        file = await self.get(user_id, file_id, include_deleted=True)
        if file is None or not file.is_deleted:
            return None
        file.is_deleted = False
        file.deleted_at = None
        await self.session.flush()
        return file

    async def list_deleted(self, user_id: int, offset: int, limit: int) -> list[File]:
        """List a user's soft-deleted files, newest first."""

        statement = (
            select(File)
            .where(File.user_id == user_id, File.is_deleted.is_(True))
            .order_by(File.deleted_at.desc(), File.id.desc())
            .offset(offset)
            .limit(limit)
        )
        return list((await self.session.scalars(statement)).all())

    async def count_deleted(self, user_id: int) -> int:
        """Count a user's soft-deleted files."""

        statement = select(func.count(File.id)).where(
            File.user_id == user_id,
            File.is_deleted.is_(True),
        )
        return int(await self.session.scalar(statement) or 0)

    async def usage(self, user_id: int) -> tuple[int, int]:
        """Return active file bytes and count for a user."""

        statement = select(
            func.coalesce(func.sum(File.size), 0),
            func.count(File.id),
        ).where(
            File.user_id == user_id,
            File.is_deleted.is_(False),
        )
        total_bytes, file_count = (await self.session.execute(statement)).one()
        return int(total_bytes), int(file_count)

    async def reassign_category_files(
        self,
        user_id: int,
        source_category_id: int,
        target_category_id: int,
    ) -> int:
        """Move all owned file rows, including deleted rows, between categories."""

        target = await self.session.scalar(
            select(Category.id).where(
                Category.id == target_category_id,
                Category.user_id == user_id,
            )
        )
        if target is None:
            return 0
        statement = (
            update(File)
            .where(
                File.user_id == user_id,
                File.category_id == source_category_id,
            )
            .values(category_id=target_category_id)
        )
        # A bulk UPDATE without RETURNING yields a CursorResult.
        result = cast("CursorResult[tuple[()]]", await self.session.execute(statement))
        return int(result.rowcount or 0)
