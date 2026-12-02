"""Tests for the optional HTTP health server."""

import pytest
from aiohttp.test_utils import TestClient, TestServer

from bot.health import create_health_app, start_health_server


@pytest.mark.asyncio
async def test_health_endpoints_return_ok_without_database() -> None:
    async with TestClient(TestServer(create_health_app())) as client:
        for path in ("/", "/health"):
            response = await client.get(path)
            assert response.status == 200
            assert await response.text() == "ok"


@pytest.mark.asyncio
async def test_health_server_is_not_started_without_port() -> None:
    assert await start_health_server(None) is None


@pytest.mark.asyncio
async def test_health_server_stops_cleanly() -> None:
    runner = await start_health_server(0)
    assert runner is not None
    await runner.cleanup()
