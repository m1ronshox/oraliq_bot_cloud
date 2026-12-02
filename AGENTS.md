# AGENTS.md: Personal Cloud Storage Bot

## Project
A Telegram bot where each user uploads files, organizes them into categories,
searches them by name, and retrieves them again. Bot UI language: Uzbek (Latin).
Code, comments, docstrings, commit messages: English.

## Stack (do not change without asking)
- Python 3.12, aiogram 3.x (async), SQLAlchemy 2.x (async, asyncpg),
  Alembic, PostgreSQL 16, pydantic-settings, pytest + pytest-asyncio,
  ruff (lint + format), mypy, Docker + docker-compose.
- Tests use SQLite (aiosqlite) where code is DB-agnostic. PostgreSQL-only tests
  (trigram search, migrations) are marked @pytest.mark.pg and run when
  TEST_DATABASE_URL is set.
- File storage: Telegram file_id (storage sits behind an interface so
  S3/MinIO can be added later).

## Architecture (strict layering)
handlers -> services -> repositories -> models
- handlers: parse Telegram updates, call services, render replies/keyboards.
  No SQL and no business logic.
- services: business rules (quota, duplicates, ownership). Services own
  commit/rollback (see bot/services/__init__.py). Middleware must not commit.
- repositories: all DB queries. Every query on user data MUST filter by user_id.
- keyboards: inline keyboard builders and CallbackData factories.
- middlewares: db session injection, user loading, throttling, error handling.

## Folder layout
bot/
  main.py config.py logging_config.py
  handlers/ services/ repositories/ keyboards/ middlewares/ states/ utils/
  db/ (base.py, session.py, models.py, migrations)
tests/
  unit/ integration/

## Rules
1. Security: a user must never read, change, or delete another user's data.
   Ownership is checked in the repository query itself (WHERE user_id = :uid).
   A foreign id must behave exactly like a nonexistent id (same exception).
2. Never log or print BOT_TOKEN, file contents, or full user messages.
3. Secrets come only from the environment (.env, never committed). Never read,
   print, or copy the contents of .env. Keep .env.example current.
4. Type hints everywhere. Public functions get short docstrings.
5. Use CallbackData factories, never hand-built callback strings.
6. Lists are paginated (PAGE_SIZE from settings). Never send unbounded lists.
7. Soft delete files (is_deleted flag); never hard-delete in user flows.
8. Every user-visible error is a friendly Uzbek message from
   bot/utils/texts.py. Raw exceptions are logged, never shown to users.
9. Keep changes small and scoped to the current task. No unrelated refactors.
10. Add or update tests for every behavior you add.
11. The bot works in private chats only.
12. When using parse_mode HTML, escape user-provided text with html.escape.

## Definition of done (every task)
- ruff check . and ruff format --check . pass
- mypy bot passes (minimal, documented ignores only)
- pytest passes (and with TEST_DATABASE_URL set when available)
- No TODO left without an explanation in the final message
- Final message lists: files changed, how to verify, open questions

## Commands (Windows PowerShell)
- run: python -m bot.main
- tests: python -m pytest -q
- lint: python -m ruff check . ; python -m ruff format --check .
- types: python -m mypy bot
- migrate: alembic upgrade head
