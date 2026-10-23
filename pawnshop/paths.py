# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Where the database files live (spec section 8).

Normally Qt's AppLocalDataLocation (see real_data_folder). Tests, checks and
experiments set the PAWNSHOP_DATA_DIR environment variable to another folder,
so they never touch the shop's data. (Changing HOME does not do this: on the Mac,
Qt finds Application Support without looking at HOME.)
"""
from __future__ import annotations

import os
from pathlib import Path

from PySide6.QtCore import QCoreApplication, QStandardPaths

APP_NAME = "PawnShop"
DB_FILENAME = "pawnshop.db"
SAMPLE_DB_FILENAME = "pawnshop_sample.db"
DATA_DIR_VARIABLE = "PAWNSHOP_DATA_DIR"

# Windows: %LOCALAPPDATA%\PawnShop. Mac: ~/Library/Application Support/PawnShop.
DATA_LOCATION = QStandardPaths.StandardLocation.AppLocalDataLocation


def real_data_folder() -> Path:
    """The shop's own data folder, whatever PAWNSHOP_DATA_DIR says."""
    QCoreApplication.setApplicationName(APP_NAME)
    return Path(QStandardPaths.writableLocation(DATA_LOCATION))


def data_folder() -> Path:
    """PAWNSHOP_DATA_DIR if it is set, otherwise the real data folder."""
    override = os.environ.get(DATA_DIR_VARIABLE, "").strip()
    return Path(override).expanduser().resolve() if override else real_data_folder()


def is_overridden() -> bool:
    return data_folder() != real_data_folder()


def real_db_path() -> Path:
    return data_folder() / DB_FILENAME


def sample_db_path() -> Path:
    """The test database for trying the screens. Never the real one."""
    return data_folder() / SAMPLE_DB_FILENAME
