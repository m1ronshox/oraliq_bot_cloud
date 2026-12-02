"""Unit tests for upload metadata and pending storage."""

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from bot.db.models import FileType
from bot.services.pending_uploads import PendingUploadStore
from bot.utils.files import extract_file_metadata, sanitize_file_name


def _message(**fields: object) -> SimpleNamespace:
    defaults = {
        "document": None,
        "photo": None,
        "video": None,
        "audio": None,
        "voice": None,
        "video_note": None,
        "caption": None,
    }
    defaults.update(fields)
    return SimpleNamespace(**defaults)


def test_extract_metadata_for_supported_types() -> None:
    document = SimpleNamespace(
        file_name="../hisobot.pdf",
        mime_type="application/pdf",
        file_size=12,
        file_id="doc-id",
        file_unique_id="doc-unique",
    )
    result = extract_file_metadata(_message(document=document))
    assert result is not None
    assert result.file_type is FileType.DOCUMENT
    assert result.file_name == "hisobot.pdf"
    assert result.file_size == 12

    photo = [
        SimpleNamespace(file_size=2, file_id="small", file_unique_id="small-u"),
        SimpleNamespace(file_size=20, file_id="large", file_unique_id="large-u"),
    ]
    result = extract_file_metadata(_message(photo=photo, caption="  Surat  "))
    assert result is not None
    assert result.file_id == "large"
    assert result.file_name == "Surat.jpg"
    assert result.file_type is FileType.PHOTO

    voice = SimpleNamespace(file_size=None, file_id="voice", file_unique_id="voice-u")
    result = extract_file_metadata(_message(voice=voice))
    assert result is not None
    assert result.file_name.endswith(".ogg")
    assert result.file_type is FileType.VOICE

    note = SimpleNamespace(file_size=3, file_id="note", file_unique_id="note-u")
    result = extract_file_metadata(_message(video_note=note))
    assert result is not None
    assert result.file_name.endswith(".mp4")
    assert result.file_type is FileType.VIDEO


def test_sanitize_filename_keeps_extension_and_never_empty() -> None:
    assert sanitize_file_name("../x") == "x"
    assert sanitize_file_name("\x00  hisobot   final.pdf  ") == "hisobot final.pdf"
    long_name = "a" * 300 + ".pdf"
    result = sanitize_file_name(long_name)
    assert len(result) == 255
    assert result.endswith(".pdf")
    assert sanitize_file_name("   ") == "file"


def test_pending_store_expires_caps_and_scopes_tokens() -> None:
    now = [datetime(2026, 1, 1, tzinfo=timezone.utc)]
    store = PendingUploadStore(
        ttl=timedelta(minutes=15), max_per_user=2, clock=lambda: now[0]
    )
    metadata = extract_file_metadata(
        _message(
            document=SimpleNamespace(
                file_name="a.txt",
                file_size=1,
                file_id="a",
                file_unique_id="a-u",
            )
        )
    )
    assert metadata is not None
    first = store.add(1, metadata)
    second = store.add(1, metadata)
    third = store.add(1, metadata)
    assert store.get(1, first) is None
    assert store.get(1, second) is not None
    assert store.get(2, third) is None
    assert store.pop(1, third) is not None
    assert store.get(1, third) is None
    now[0] += timedelta(minutes=16)
    assert store.get(1, second) is None
