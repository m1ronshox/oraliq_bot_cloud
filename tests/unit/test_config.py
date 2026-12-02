"""Tests for application settings."""

import pytest

from bot.config import Settings, get_settings, normalize_database_url


@pytest.mark.parametrize(
    ("database_url", "expected"),
    [
        (
            "postgres://user:pass@db.example:5432/cloud",
            "postgresql+asyncpg://user:pass@db.example:5432/cloud",
        ),
        (
            "postgresql://user:p%40ss%3Aword@db.example:5432/cloud?sslmode=require&application_name=bot",
            "postgresql+asyncpg://user:p%40ss%3Aword@db.example:5432/cloud?application_name=bot&ssl=require",
        ),
        (
            "postgresql+asyncpg://user:pass@db.example/cloud?sslmode=verify-full",
            "postgresql+asyncpg://user:pass@db.example/cloud?ssl=require",
        ),
        (
            "postgresql://user:pass@db.example/cloud?sslmode=unknown&connect_timeout=5",
            "postgresql+asyncpg://user:pass@db.example/cloud?connect_timeout=5&sslmode=unknown",
        ),
        ("sqlite://", "sqlite://"),
        ("sqlite+aiosqlite:///./dev.db", "sqlite+aiosqlite:///./dev.db"),
    ],
)
def test_normalize_database_url(database_url: str, expected: str) -> None:
    assert normalize_database_url(database_url) == expected


def test_normalize_database_url_preserves_special_password() -> None:
    url = "postgresql://user:p%40ss%3Aword%21@localhost:5432/db"

    assert normalize_database_url(url) == (
        "postgresql+asyncpg://user:p%40ss%3Aword%21@localhost:5432/db"
    )


def test_default_file_limits() -> None:
    fields = Settings.model_fields
    assert fields["max_file_size_mb"].default == 50
    assert fields["user_quota_bytes"].default == 5 * 1024**3
    assert fields["user_quota_files"].default == 2000


def test_settings_load_from_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BOT_TOKEN", "test-token")
    monkeypatch.setenv("DATABASE_URL", "postgresql+asyncpg://test:test@localhost/test")
    monkeypatch.setenv("LOG_LEVEL", "INFO")
    monkeypatch.setenv("MAX_FILE_SIZE_MB", "20")
    monkeypatch.setenv("USER_QUOTA_BYTES", str(1024**3))
    monkeypatch.setenv("USER_QUOTA_FILES", "500")
    monkeypatch.setenv("PAGE_SIZE", "8")
    get_settings.cache_clear()

    try:
        settings = get_settings()

        assert settings.bot_token == "test-token"
        assert settings.database_url == (
            "postgresql+asyncpg://test:test@localhost/test"
        )
        assert settings.log_level == "INFO"
        assert settings.max_file_size_mb == 20
        assert settings.user_quota_bytes == 1024**3
        assert settings.user_quota_files == 500
        assert settings.page_size == 8
    finally:
        get_settings.cache_clear()
