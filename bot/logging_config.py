"""Logging setup."""

import logging

from bot.config import get_settings


class _RedactingFormatter(logging.Formatter):
    def __init__(self, fmt: str, secret: str) -> None:
        super().__init__(fmt)
        self._secret = secret

    def format(self, record: logging.LogRecord) -> str:
        formatted = super().format(record)
        if self._secret:
            return formatted.replace(self._secret, "[REDACTED]")
        return formatted


def setup_logging(level: str) -> None:
    """Configure console logging while redacting the bot token."""

    handler = logging.StreamHandler()
    handler.setFormatter(
        _RedactingFormatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s",
            get_settings().bot_token,
        )
    )
    logging.basicConfig(level=level, handlers=[handler], force=True)
