"""Application settings."""

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url

_POSTGRES_SSLMODES = {"require", "verify-full", "verify-ca", "prefer"}


def normalize_database_url(database_url: str) -> str:
    """Normalize provider PostgreSQL URLs for SQLAlchemy async drivers."""

    if database_url.startswith(("sqlite://", "sqlite+aiosqlite://")):
        return database_url

    url = make_url(database_url)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+asyncpg")

    query = dict(url.query)
    sslmode = query.get("sslmode")
    if sslmode in _POSTGRES_SSLMODES:
        query.pop("sslmode")
        query["ssl"] = "require"
    return url.set(query=query).render_as_string(hide_password=False)


class Settings(BaseSettings):
    """Settings loaded from environment variables or a .env file."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    bot_token: str = Field(validation_alias="BOT_TOKEN")
    database_url: str = Field(validation_alias="DATABASE_URL")
    log_level: str = Field(default="INFO", validation_alias="LOG_LEVEL")
    port: int | None = Field(default=None, validation_alias="PORT")
    max_file_size_mb: int = Field(default=50, validation_alias="MAX_FILE_SIZE_MB")
    user_quota_bytes: int = Field(
        default=5 * 1024**3, validation_alias="USER_QUOTA_BYTES"
    )
    user_quota_files: int = Field(default=2000, validation_alias="USER_QUOTA_FILES")
    page_size: int = Field(default=8, validation_alias="PAGE_SIZE")
    admin_telegram_id: int = Field(
        default=8892625170, ge=0, validation_alias="ADMIN_TELEGRAM_ID"
    )
    admin_telegram_ids: set[int] = Field(
        default_factory=set, validation_alias="ADMIN_TELEGRAM_IDS"
    )

    def is_admin(self, telegram_id: int) -> bool:
        """Check the configured Telegram admin IDs."""

        if self.admin_telegram_ids:
            return telegram_id > 0 and telegram_id in self.admin_telegram_ids
        return telegram_id > 0 and telegram_id == self.admin_telegram_id


@lru_cache
def get_settings() -> Settings:
    """Return the cached application settings."""

    # BaseSettings loads required values from the environment at runtime.
    settings = Settings()  # type: ignore[call-arg]
    settings.database_url = normalize_database_url(settings.database_url)
    return settings
