"""Service transaction policy.

Public service operations commit on success and roll back on any exception.
DbSessionMiddleware must not commit after a service operation; it should roll
back any unhandled errors that escape a handler.
"""

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from functools import wraps
from typing import Concatenate, ParamSpec, Protocol, TypeVar

from sqlalchemy.ext.asyncio import AsyncSession

P = ParamSpec("P")
R = TypeVar("R")


class _HasSession(Protocol):
    session: AsyncSession


S = TypeVar("S", bound=_HasSession)


@asynccontextmanager
async def service_transaction(session: AsyncSession) -> AsyncIterator[None]:
    """Commit a successful service call and roll it back if it fails."""

    committed = False
    try:
        yield
        await session.commit()
        committed = True
    finally:
        if not committed:
            await session.rollback()


def transactional(
    function: Callable[Concatenate[S, P], Awaitable[R]],
) -> Callable[Concatenate[S, P], Awaitable[R]]:
    """Wrap a service operation in its commit/rollback policy."""

    @wraps(function)
    async def wrapper(service: S, *args: P.args, **kwargs: P.kwargs) -> R:
        async with service_transaction(service.session):
            return await function(service, *args, **kwargs)

    return wrapper
