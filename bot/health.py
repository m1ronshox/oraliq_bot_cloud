"""Optional HTTP health server for hosted deployments."""

from aiohttp import web


async def _health(_: web.Request) -> web.Response:
    """Return a liveness response without accessing application state."""

    return web.Response(text="ok")


def create_health_app() -> web.Application:
    """Create the health application without starting a listener."""

    app = web.Application()
    app.router.add_get("/", _health)
    app.router.add_get("/health", _health)
    return app


async def start_health_server(port: int | None) -> web.AppRunner | None:
    """Start the health server when a hosting port is configured."""

    if port is None:
        return None

    runner = web.AppRunner(create_health_app())
    await runner.setup()
    try:
        site = web.TCPSite(runner, host="0.0.0.0", port=port)
        await site.start()
    except Exception:
        await runner.cleanup()
        raise
    return runner
