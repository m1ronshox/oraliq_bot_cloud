"""Short-lived in-memory storage for uploads awaiting a category."""

import asyncio
import secrets
import string
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Callable

from bot.utils.files import FileMetadata

_TOKEN_ALPHABET = string.ascii_letters + string.digits


@dataclass(slots=True)
class PendingUpload:
    """One pending upload or album."""

    items: tuple[FileMetadata, ...]
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    allow_duplicate: bool = False


class PendingUploadStore:
    """Bounded TTL store keyed by user and short callback token."""

    def __init__(
        self,
        ttl: timedelta = timedelta(minutes=15),
        max_per_user: int = 20,
        clock: Callable[[], datetime] | None = None,
    ) -> None:
        self.ttl = ttl
        self.max_per_user = max_per_user
        self._clock = clock or (lambda: datetime.now(timezone.utc))
        self._items: dict[tuple[int, str], PendingUpload] = {}
        self._cleanup_task: asyncio.Task[None] | None = None

    def _expired(self, item: PendingUpload) -> bool:
        return self._clock() - item.created_at >= self.ttl

    def cleanup(self) -> None:
        """Remove expired entries."""

        for key, item in list(self._items.items()):
            if self._expired(item):
                self._items.pop(key, None)

    def add(
        self,
        user_id: int,
        metadata: FileMetadata | list[FileMetadata] | tuple[FileMetadata, ...],
        allow_duplicate: bool = False,
    ) -> str:
        """Store metadata and return a token."""

        self.cleanup()
        token = secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:8]
        while (user_id, token) in self._items:
            token = secrets.token_urlsafe(6).replace("-", "").replace("_", "")[:8]
        items = (metadata,) if isinstance(metadata, FileMetadata) else tuple(metadata)
        self._items[(user_id, token)] = PendingUpload(
            items=items,
            created_at=self._clock(),
            allow_duplicate=allow_duplicate,
        )
        user_keys = [key for key in self._items if key[0] == user_id]
        for key in user_keys[: -self.max_per_user]:
            self._items.pop(key, None)
        return token

    def get(self, user_id: int, token: str) -> PendingUpload | None:
        """Return a live entry owned by the user."""

        self.cleanup()
        item = self._items.get((user_id, token))
        return item if item is not None and not self._expired(item) else None

    def pop(self, user_id: int, token: str) -> PendingUpload | None:
        """Consume and remove a live entry owned by the user."""

        self.cleanup()
        item = self._items.pop((user_id, token), None)
        return item if item is not None and not self._expired(item) else None

    async def start_periodic_cleanup(self, interval: float = 60.0) -> None:
        """Start periodic cleanup until the store is closed."""

        if self._cleanup_task is not None:
            return

        async def runner() -> None:
            while True:
                await asyncio.sleep(interval)
                self.cleanup()

        self._cleanup_task = asyncio.create_task(runner())

    async def close(self) -> None:
        """Stop periodic cleanup."""

        if self._cleanup_task is not None:
            self._cleanup_task.cancel()
            self._cleanup_task = None
