"""User registration and initialization logic."""

from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import Category, User
from bot.repositories.categories import CategoryRepository
from bot.repositories.users import UserRepository
from bot.services import transactional

DEFAULT_CATEGORIES = ("Hujjatlar", "Rasmlar", "Videolar", "Audio", "Boshqa")


class UserService:
    """Register users and ensure their default categories exist."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.users = UserRepository(session)
        self.categories = CategoryRepository(session)

    @transactional
    async def register(
        self,
        telegram_id: int,
        username: str | None = None,
        full_name: str | None = None,
    ) -> User:
        """Create or refresh a user and ensure their default categories."""

        user = await self.users.get_or_create(telegram_id, username, full_name)
        await self._ensure_default_categories(user.id)
        return user

    @transactional
    async def ensure_default_categories(self, user_id: int) -> list[Category]:
        """Create any missing default categories and return all categories."""

        return await self._ensure_default_categories(user_id)

    async def _ensure_default_categories(self, user_id: int) -> list[Category]:
        for name in DEFAULT_CATEGORIES:
            existing = await self.categories.get_by_name(user_id, name)
            if existing is None:
                await self.categories.create(user_id, name, is_default=True)
            elif not existing.is_default:
                existing.is_default = True
        await self.session.flush()
        return await self.categories.list(user_id)
