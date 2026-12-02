"""Pure Telegram file metadata helpers."""

import unicodedata
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from bot.db.models import FileType

_TASHKENT = ZoneInfo("Asia/Tashkent")


@dataclass(frozen=True, slots=True)
class FileMetadata:
    """Metadata needed to persist one Telegram file."""

    file_name: str
    mime_type: str | None
    file_size: int | None
    file_id: str
    file_unique_id: str
    file_type: FileType


def sanitize_file_name(name: str | None, fallback: str = "file") -> str:
    """Return a safe, non-empty filename with a maximum length of 255."""

    value = name or ""
    value = "".join(char for char in value if unicodedata.category(char) != "Cc")
    value = value.replace("/", "").replace("\\", "")
    while ".." in value:
        value = value.replace("..", "")
    value = " ".join(value.split()).strip()
    if not value:
        value = fallback

    dot = value.rfind(".")
    extension = value[dot:] if dot > 0 else ""
    stem = value[:dot] if extension else value
    if len(value) > 255:
        stem = stem[: max(1, 255 - len(extension))]
        value = stem + extension
    return value[:255] or fallback


def generated_file_name(file_type: FileType, now: datetime | None = None) -> str:
    """Create a deterministic, timezone-aware fallback filename."""

    timestamp = (now or datetime.now(_TASHKENT)).astimezone(_TASHKENT)
    return f"{file_type.value}_{timestamp:%Y%m%d_%H%M%S}"


def _value(item: Any, name: str, default: Any = None) -> Any:
    return getattr(item, name, default)


def extract_file_metadata(message: Any) -> FileMetadata | None:
    """Extract metadata from a document, photo, video, audio, voice or note."""

    if _value(message, "document") is not None:
        item = message.document
        file_type = FileType.DOCUMENT
        extension = ""
    elif _value(message, "photo"):
        item = max(message.photo, key=lambda photo: _value(photo, "file_size", 0) or 0)
        file_type = FileType.PHOTO
        caption = _value(message, "caption", "") or ""
        name = sanitize_file_name(caption[:60], generated_file_name(file_type))
        return FileMetadata(
            file_name=sanitize_file_name(name + ".jpg"),
            mime_type="image/jpeg",
            file_size=_value(item, "file_size"),
            file_id=_value(item, "file_id", ""),
            file_unique_id=_value(item, "file_unique_id", ""),
            file_type=file_type,
        )
    elif _value(message, "video") is not None:
        item = message.video
        file_type = FileType.VIDEO
        extension = ""
    elif _value(message, "audio") is not None:
        item = message.audio
        file_type = FileType.AUDIO
        extension = ""
    elif _value(message, "voice") is not None:
        item = message.voice
        file_type = FileType.VOICE
        extension = ".ogg"
    elif _value(message, "video_note") is not None:
        item = message.video_note
        file_type = FileType.VIDEO
        extension = ".mp4"
    else:
        return None

    raw_name = _value(item, "file_name")
    if raw_name:
        name = sanitize_file_name(raw_name)
    else:
        name = generated_file_name(file_type) + extension
    return FileMetadata(
        file_name=name,
        mime_type=_value(item, "mime_type"),
        file_size=_value(item, "file_size"),
        file_id=_value(item, "file_id", ""),
        file_unique_id=_value(item, "file_unique_id", ""),
        file_type=file_type,
    )
