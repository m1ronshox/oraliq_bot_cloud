"""Category data access."""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import Category, File


class CategoryRepository:
    """User-scoped category queries and persistence operations."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def create(
        self, user_id: int, name: str, is_default: bool = False
    ) -> Category:
        """Create and flush a category for a user."""

        category = Category(user_id=user_id, name=name, is_default=is_default)
        self.session.add(category)
        await self.session.flush()
        return category

    async def list(self, user_id: int) -> list[Category]:
        """List a user's categories."""

        statement = (
            select(Category)
            .where(Category.user_id == user_id)
            .order_by(Category.is_default.desc(), func.lower(Category.name))
        )
        return list((await self.session.scalars(statement)).all())

    async def get(self, user_id: int, category_id: int) -> Category | None:
        """Get a category only if it belongs to the user."""

        statement = select(Category).where(
            Category.user_id == user_id,
            Category.id == category_id,
        )
        return await self.session.scalar(statement)

    async def rename(
        self, user_id: int, category_id: int, name: str
    ) -> Category | None:
        """Rename a user's category."""

        category = await self.get(user_id, category_id)
        if category is None:
            return None
        category.name = name
        await self.session.flush()
        return category

    async def delete(self, user_id: int, category_id: int) -> bool:
        """Delete a category owned by the user."""

        category = await self.get(user_id, category_id)
        if category is None:
            return False
        await self.session.delete(category)
        await self.session.flush()
        return True

    async def get_by_name(self, user_id: int, name: str) -> Category | None:
        """Find a user's category by a case-insensitive name."""

        statement = select(Category).where(
            Category.user_id == user_id,
            func.lower(Category.name) == name.lower(),
        )
        return await self.session.scalar(statement)

    async def count_files(self, user_id: int, category_id: int) -> int:
        """Count active files in a category owned by the user."""

        statement = select(func.count(File.id)).where(
            File.user_id == user_id,
            File.category_id == category_id,
            File.is_deleted.is_(False),
        )
        return int(await self.session.scalar(statement) or 0)
