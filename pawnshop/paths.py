"""Where the database files live (spec section 8)."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QCoreApplication, QStandardPaths

APP_NAME = "PawnShop"
DB_FILENAME = "pawnshop.db"
SAMPLE_DB_FILENAME = "pawnshop_sample.db"

# Windows: %LOCALAPPDATA%\PawnShop. Mac: ~/Library/Application Support/PawnShop.
DATA_LOCATION = QStandardPaths.StandardLocation.AppLocalDataLocation


def data_folder() -> Path:
    QCoreApplication.setApplicationName(APP_NAME)
    return Path(QStandardPaths.writableLocation(DATA_LOCATION))


def real_db_path() -> Path:
    return data_folder() / DB_FILENAME


def sample_db_path() -> Path:
    """The test database for trying the screens. Never the real one."""
    return data_folder() / SAMPLE_DB_FILENAME
