"""Reply keyboard for the main menu."""

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

from bot.utils import texts


def main_menu() -> ReplyKeyboardMarkup:
    """Return the main reply keyboard."""

    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=texts.UPLOAD_BUTTON)],
            [
                KeyboardButton(text=texts.CATEGORIES_BUTTON),
                KeyboardButton(text=texts.SEARCH_BUTTON),
            ],
            [
                KeyboardButton(text=texts.FILES_BUTTON),
                KeyboardButton(text=texts.HELP_BUTTON),
            ],
        ],
        resize_keyboard=True,
    )
