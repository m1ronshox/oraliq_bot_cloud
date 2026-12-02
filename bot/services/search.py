"""File search business logic."""

from sqlalchemy.ext.asyncio import AsyncSession

from bot.db.models import File
from bot.repositories.files import FileRepository
from bot.services import transactional
from bot.services.errors import InvalidName


class SearchService:
    """Normalize user search input and query their files."""

    def __init__(self, session: AsyncSession) -> None:
        self.session = session
        self.files = FileRepository(session)

    @transactional
    async def search(
        self, user_id: int, query: str, offset: int = 0, limit: int = 8
    ) -> list[File]:
        """Return a paginated search result for a normalized query."""

        normalized = self.normalize_query(query)
        return await self.files.search_by_name(user_id, normalized, offset, limit)

    @transactional
    async def count(self, user_id: int, query: str) -> int:
        """Count results for a normalized query."""

        normalized = self.normalize_query(query)
        return await self.files.count_search(user_id, normalized)

    @staticmethod
    def normalize_query(query: str) -> str:
        """Trim a query, collapse whitespace, and require two characters."""

        normalized = " ".join(query.split())
        if len(normalized) < 2:
            raise InvalidName
        return normalized
