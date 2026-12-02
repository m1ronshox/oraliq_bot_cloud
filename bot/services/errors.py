"""Business-logic exceptions."""

from __future__ import annotations

from bot.db.models import File


class ServiceError(Exception):
    """Base class for expected service errors."""


class QuotaExceeded(ServiceError):
    """The user has reached a configured storage quota."""


class DuplicateFile(ServiceError):
    """The user already stores this Telegram file."""

    def __init__(self, existing_file: File) -> None:
        super().__init__("The user already stores this Telegram file")
        self.existing_file = File(
            id=existing_file.id,
            user_id=existing_file.user_id,
            category_id=existing_file.category_id,
            file_name=existing_file.file_name,
            telegram_file_id=existing_file.telegram_file_id,
            file_unique_id=existing_file.file_unique_id,
            file_type=existing_file.file_type,
            mime_type=existing_file.mime_type,
            size=existing_file.size,
            uploaded_at=existing_file.uploaded_at,
            is_deleted=existing_file.is_deleted,
            deleted_at=existing_file.deleted_at,
        )


class CategoryExists(ServiceError):
    """A category with the same name already exists for the user."""


class CategoryNotFound(ServiceError):
    """A user-owned category could not be found."""


class FileNotFound(ServiceError):
    """A user-owned active file could not be found."""


class InvalidName(ServiceError):
    """A supplied name is empty, too long, or invalid."""


class ProtectedCategory(ServiceError):
    """A default category cannot be deleted or renamed."""
