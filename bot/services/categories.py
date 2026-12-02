"""Category business logic."""

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import Category
from bot.repositories.categories import CategoryRepository
from bot.repositories.files import FileRepository
from bot.services import transactional
from bot.services.errors import (
    CategoryExists,
    CategoryNotFound,
    InvalidName,
    ProtectedCategory,
)


class CategoryService:
    """Validate and manage user-owned categories."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.categories = CategoryRepository(session)
        self.files = FileRepository(session)

    @transactional
    async def create(self, user_id: int, name: str) -> Category:
        """Create a unique user category."""

        clean_name = self._normalize_name(name)
        if await self.categories.get_by_name(user_id, clean_name):
            raise CategoryExists
        try:
            return await self.categories.create(user_id, clean_name)
        except IntegrityError as error:
            raise CategoryExists from error

    @transactional
    async def list(self, user_id: int) -> list[Category]:
        """List a user's categories."""

        return await self.categories.list(user_id)

    @transactional
    async def get(self, user_id: int, category_id: int) -> Category:
        """Get one of the user's categories."""

        category = await self.categories.get(user_id, category_id)
        if category is None:
            raise CategoryNotFound
        return category

    @transactional
    async def rename(self, user_id: int, category_id: int, name: str) -> Category:
        """Rename a user-owned non-default category."""

        category = await self.categories.get(user_id, category_id)
        if category is None:
            raise CategoryNotFound
        if category.is_default:
            raise ProtectedCategory
        clean_name = self._normalize_name(name)
        duplicate = await self.categories.get_by_name(user_id, clean_name)
        if duplicate is not None and duplicate.id != category_id:
            raise CategoryExists
        try:
            renamed = await self.categories.rename(user_id, category_id, clean_name)
            if renamed is None:
                raise CategoryNotFound
            return renamed
        except IntegrityError as error:
            raise CategoryExists from error

    @transactional
    async def delete(self, user_id: int, category_id: int) -> None:
        """Move a category's files to Boshqa and delete that category."""

        category = await self.categories.get(user_id, category_id)
        if category is None:
            raise CategoryNotFound
        if category.is_default:
            raise ProtectedCategory
        destination = await self.categories.get_by_name(user_id, "Boshqa")
        if destination is None:
            raise CategoryNotFound("Default category Boshqa is missing")
        await self.files.reassign_category_files(user_id, category.id, destination.id)
        deleted = await self.categories.delete(user_id, category.id)
        if not deleted:
            raise CategoryNotFound

    @transactional
    async def count_files(self, user_id: int, category_id: int) -> int:
        """Count active files in a user's category."""

        if await self.categories.get(user_id, category_id) is None:
            raise CategoryNotFound
        return await self.categories.count_files(user_id, category_id)

    @staticmethod
    def _normalize_name(name: str) -> str:
        clean_name = name.strip()
        if not 1 <= len(clean_name) <= 64:
            raise InvalidName
        return clean_name
