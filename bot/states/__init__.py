"""Finite-state machine states used by user interaction flows."""

from aiogram.fsm.state import State, StatesGroup


class CategoryStates(StatesGroup):
    """States for creating and renaming categories."""

    waiting_name = State()


class SearchStates(StatesGroup):
    """States for entering a file search query."""

    waiting_query = State()


class FileStates(StatesGroup):
    """States for editing a stored file."""

    waiting_name = State()
