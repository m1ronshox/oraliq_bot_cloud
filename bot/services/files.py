"""File business logic."""

from typing import Literal

from sqlalchemy.ext.asyncio import AsyncSession

from bot.config import get_settings
from bot.db.models import Category, File, FileType
from bot.repositories.categories import CategoryRepository
from bot.repositories.files import ALL, CategoryFilter, FileRepository
from bot.services import transactional
from bot.services.errors import (
    CategoryNotFound,
    DuplicateFile,
    FileNotFound,
    InvalidName,
    QuotaExceeded,
)

CATEGORY_BY_FILE_TYPE = {
    FileType.DOCUMENT: "Hujjatlar",
    FileType.PHOTO: "Rasmlar",
    FileType.VIDEO: "Videolar",
    FileType.AUDIO: "Audio",
    FileType.VOICE: "Audio",
    FileType.OTHER: "Boshqa",
}


class FileService:
    """Enforce file ownership, duplicate, and quota rules."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.files = FileRepository(session)
        self.categories = CategoryRepository(session)

    @transactional
    async def save_file(
        self,
        user_id: int,
        file_name: str,
        telegram_file_id: str,
        file_unique_id: str,
        file_type: FileType,
        size: int,
        category_id: int | None = None,
        mime_type: str | None = None,
        allow_duplicate: bool = False,
        uncategorized: bool = False,
    ) -> File:
        """Save a file after checking duplicates and configured quotas."""

        clean_name = self._validate_name(file_name)
        if size < 0:
            raise InvalidName
        settings = get_settings()
        if size > settings.max_file_size_mb * 1024 * 1024:
            raise QuotaExceeded
        duplicate = await self.files.find_duplicate(user_id, file_unique_id)
        if duplicate is not None and not allow_duplicate:
            raise DuplicateFile(duplicate)
        used_bytes, file_count = await self.files.usage(user_id)
        if (
            used_bytes + size > settings.user_quota_bytes
            or file_count >= settings.user_quota_files
        ):
            raise QuotaExceeded

        target_category = (
            None
            if uncategorized
            else await self._resolve_category(user_id, file_type, category_id)
        )
        return await self.files.add(
            user_id=user_id,
            file_name=clean_name,
            telegram_file_id=telegram_file_id,
            file_unique_id=file_unique_id,
            file_type=file_type,
            size=size,
            category_id=None if target_category is None else target_category.id,
            mime_type=mime_type,
        )

    @transactional
    async def get(self, user_id: int, file_id: int) -> File:
        """Return an active file owned by the user."""

        file = await self.files.get(user_id, file_id)
        if file is None:
            raise FileNotFound
        return file

    @transactional
    async def list_by_category(
        self,
        user_id: int,
        category_id: int | None | Literal["all"],
        offset: int,
        limit: int,
    ) -> list[File]:
        """Return a paginated active-file list; ALL skips category filtering."""

        await self._validate_category_filter(user_id, category_id)
        return await self.files.list_by_category(user_id, category_id, offset, limit)

    @transactional
    async def count_by_category(
        self, user_id: int, category_id: int | None | Literal["all"]
    ) -> int:
        """Count active files for a category or ALL."""

        await self._validate_category_filter(user_id, category_id)
        return await self.files.count_by_category(user_id, category_id)

    @transactional
    async def find_duplicate(self, user_id: int, file_unique_id: str) -> File | None:
        """Find the user's active file with this Telegram unique identifier."""

        return await self.files.find_duplicate(user_id, file_unique_id)

    @transactional
    async def suggest_category(self, user_id: int, file_type: FileType) -> Category:
        """Return the user's default category suggested for a file type."""

        return await self._resolve_category(user_id, file_type, None)

    @transactional
    async def restore(self, user_id: int, file_id: int) -> File:
        """Restore a deleted file after rechecking the user's storage quota."""

        file = await self.files.get(user_id, file_id, include_deleted=True)
        if file is None or not file.is_deleted:
            raise FileNotFound
        settings = get_settings()
        if file.size > settings.max_file_size_mb * 1024 * 1024:
            raise QuotaExceeded
        used_bytes, file_count = await self.files.usage(user_id)
        if (
            used_bytes + file.size > settings.user_quota_bytes
            or file_count >= settings.user_quota_files
        ):
            raise QuotaExceeded
        restored = await self.files.restore(user_id, file_id)
        if restored is None:
            raise FileNotFound
        return restored

    @transactional
    async def list_deleted(self, user_id: int, offset: int, limit: int) -> list[File]:
        """Return a paginated list of the user's soft-deleted files."""

        return await self.files.list_deleted(user_id, offset, limit)

    @transactional
    async def count_deleted(self, user_id: int) -> int:
        """Count the user's soft-deleted files."""

        return await self.files.count_deleted(user_id)

    @transactional
    async def rename(self, user_id: int, file_id: int, name: str) -> File:
        """Rename one of the user's active files."""

        clean_name = self._validate_name(name)
        file = await self.files.rename(user_id, file_id, clean_name)
        if file is None:
            raise FileNotFound
        return file

    @transactional
    async def soft_delete(self, user_id: int, file_id: int) -> File:
        """Soft-delete one of the user's active files."""

        file = await self.files.soft_delete(user_id, file_id)
        if file is None:
            raise FileNotFound
        return file

    @transactional
    async def move(self, user_id: int, file_id: int, category_id: int) -> File:
        """Move a user's active file to one of their categories."""

        category = await self.categories.get(user_id, category_id)
        if category is None:
            raise CategoryNotFound
        file = await self.files.move_to_category(user_id, file_id, category_id)
        if file is None:
            raise FileNotFound
        return file

    @transactional
    async def usage(self, user_id: int) -> tuple[int, int]:
        """Return active file bytes and count for a user."""

        return await self.files.usage(user_id)

    async def _validate_category_filter(
        self, user_id: int, category_id: CategoryFilter
    ) -> None:
        if category_id == ALL:
            return
        if isinstance(category_id, int):
            if await self.categories.get(user_id, category_id) is None:
                raise CategoryNotFound

    async def _resolve_category(
        self,
        user_id: int,
        file_type: FileType,
        category_id: int | None,
    ) -> Category:
        if category_id is None:
            category_name = CATEGORY_BY_FILE_TYPE[file_type]
            category = await self.categories.get_by_name(user_id, category_name)
            if category is None:
                raise CategoryNotFound
            return category
        category = await self.categories.get(user_id, category_id)
        if category is None:
            raise CategoryNotFound
        return category

    @staticmethod
    def _validate_name(name: str) -> str:
        clean_name = name.strip()
        if not 1 <= len(clean_name) <= 255:
            raise InvalidName
        return clean_name
