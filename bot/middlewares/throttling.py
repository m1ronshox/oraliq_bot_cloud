"""Small in-memory per-user update limiter."""

import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from typing import Any

from aiogram import BaseMiddleware
from aiogram.types import CallbackQuery, Message

from bot.utils import texts


class ThrottlingMiddleware(BaseMiddleware):
    """Allow one update per 0.5 seconds and 20 updates per minute."""

    def __init__(self, clock: Callable[[], float] | None = None) -> None:
        self.clock = clock or time.monotonic
        self._recent: dict[int, deque[float]] = defaultdict(deque)
        self._warned_until: dict[int, float] = {}

    async def __call__(
        self,
        handler: Callable[[Any, dict[str, Any]], Awaitable[Any]],
        event: Any,
        data: dict[str, Any],
    ) -> Any:
        user = getattr(event, "from_user", None)
        if user is None:
            nested = getattr(event, "message", None) or getattr(
                event, "callback_query", None
            )
            user = getattr(nested, "from_user", None)
        if user is None:
            return await handler(event, data)
        now = self.clock()
        entries = self._recent[user.id]
        while entries and entries[0] <= now - 60:
            entries.popleft()
        allowed = not entries or now - entries[-1] >= 0.5
        if len(entries) >= 20:
            allowed = False
        entries.append(now)
        if allowed:
            return await handler(event, data)
        if self._warned_until.get(user.id, 0) <= now:
            self._warned_until[user.id] = now + 60
            if isinstance(event, CallbackQuery):
                await event.answer(texts.THROTTLED, show_alert=False)
            elif isinstance(event, Message):
                await event.answer(texts.THROTTLED)
        self._cleanup(now)
        return None

    def _cleanup(self, now: float) -> None:
        for user_id in list(self._recent):
            if not self._recent[user_id] or self._recent[user_id][-1] <= now - 60:
                self._recent.pop(user_id, None)
                self._warned_until.pop(user_id, None)
