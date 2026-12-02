"""Validate deployment environment before database or Telegram startup."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from urllib.parse import urlsplit

from sqlalchemy.engine import make_url

from bot.config import normalize_database_url

LOCAL_DATABASE_HOSTS = {"localhost", "127.0.0.1", "::1"}
LOCAL_DATABASE_OVERRIDE = "ALLOW_LOCAL_DATABASE"
HOSTED_DATABASE_MESSAGE = (
    "DATABASE_URL points to localhost, but this is a hosted environment. "
    "Set DATABASE_URL in the hosting dashboard to the provider's Internal "
    "Database URL (host looks like dpg-xxxxx-a). Do not copy it from your "
    "local .env."
)


class PreflightError(ValueError):
    """Raised when required deployment configuration is invalid."""


@dataclass(frozen=True)
class DatabaseSummary:
    """Safe database metadata suitable for terminal output and logs."""

    dialect: str
    host: str
    port: str
    database: str


def _database_summary(database_url: str) -> DatabaseSummary:
    """Parse a database URL without exposing credentials in errors or output."""

    try:
        normalized = normalize_database_url(database_url)
        parsed = make_url(normalized)
        split_url = urlsplit(normalized)
        host = split_url.hostname or parsed.host
        dialect = parsed.get_backend_name()
        safe_host = host or ("local" if dialect == "sqlite" else "unknown")
        safe_port = str(parsed.port or (5432 if dialect == "postgresql" else "-"))
        database = parsed.database or (
            split_url.path.lstrip("/") if split_url.path else "-"
        )
        return DatabaseSummary(dialect, safe_host, safe_port, database or "-")
    except Exception:
        raise PreflightError("DATABASE_URL is invalid; check its format.") from None


def validate_environment(
    *,
    database_url: str | None = None,
    environ: dict[str, str] | None = None,
) -> DatabaseSummary:
    """Validate required variables and return non-sensitive database metadata."""

    values = os.environ if environ is None else environ
    missing = []
    if not (values.get("BOT_TOKEN") or "").strip():
        missing.append("BOT_TOKEN")
    configured_value = (
        database_url if database_url is not None else values.get("DATABASE_URL")
    )
    if not (configured_value or "").strip():
        missing.append("DATABASE_URL")
    if missing:
        raise PreflightError(
            "Missing required environment variable(s): " + ", ".join(missing)
        )

    configured_url = (
        database_url if database_url is not None else values["DATABASE_URL"]
    )
    summary = _database_summary(configured_url)
    hosted = values.get("RENDER") is not None or values.get("PORT") is not None
    if (
        hosted
        and summary.host.lower() in LOCAL_DATABASE_HOSTS
        and values.get(LOCAL_DATABASE_OVERRIDE) != "1"
    ):
        raise PreflightError(HOSTED_DATABASE_MESSAGE)

    if hosted and summary.dialect == "sqlite":
        print("WARNING: SQLite uses ephemeral hosted storage; data will be lost.")
    return summary


def main() -> int:
    """Run the environment preflight and return a process exit code."""

    try:
        summary = validate_environment()
    except PreflightError as exc:
        print(str(exc), file=sys.stderr)
        return 1

    print(
        "OK: dialect=%s host=%s port=%s database=%s"
        % (summary.dialect, summary.host, summary.port, summary.database)
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
