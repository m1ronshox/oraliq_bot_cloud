"""User data access."""

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import User


class UserRepository:
    """Queries and persistence operations for users."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get_by_telegram_id(self, telegram_id: int) -> User | None:
        """Find a user by their Telegram identifier."""

        statement = select(User).where(User.telegram_id == telegram_id)
        return await self.session.scalar(statement)

    async def create(
        self,
        telegram_id: int,
        username: str | None = None,
        full_name: str | None = None,
    ) -> User:
        """Create and flush a user."""

        user = User(
            telegram_id=telegram_id,
            username=username,
            full_name=full_name,
        )
        self.session.add(user)
        await self.session.flush()
        return user

    async def get_or_create(
        self,
        telegram_id: int,
        username: str | None = None,
        full_name: str | None = None,
    ) -> User:
        """Find or create a user, refreshing their profile fields."""

        user = await self.get_by_telegram_id(telegram_id)
        if user is None:
            return await self.create(telegram_id, username, full_name)

        user.username = username
        user.full_name = full_name
        await self.session.flush()
        return user
