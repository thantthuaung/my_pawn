# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The test program's own folder: never the shop's data folder, never one with its records."""
from __future__ import annotations

import os
import sys
from pathlib import Path

FOLDER_NAME = "PawnShopPhoneTest"
SHOP_FILES = ("pawnshop.db", "pawnshop_sample.db")  # the app's records: never here


class NotThisFolder(Exception):
    """The folder is (or is inside) the shop's data folder, or holds the shop's records."""


def default_folder() -> Path:
    """%LOCALAPPDATA%\\PawnShopPhoneTest on Windows, ~/PawnShopPhoneTest on the Mac."""
    if sys.platform == "win32" and os.environ.get("LOCALAPPDATA"):
        return Path(os.environ["LOCALAPPDATA"]) / FOLDER_NAME
    return Path.home() / FOLDER_NAME


def shop_data_folder() -> Path | None:
    """Where the app keeps the shop's records on this computer (None if Qt can't say)."""
    try:
        from pawnshop import paths

        return paths.real_data_folder()
    except Exception:  # noqa: BLE001 - the guard below still checks the folder's files
        return None


def check(folder: Path) -> Path:
    """`folder`, made absolute, if the test program may use it."""
    folder = folder.expanduser().resolve()
    shop = shop_data_folder()
    if shop is not None:
        shop = shop.expanduser().resolve()
        if folder == shop or shop in folder.parents:
            raise NotThisFolder(f"{folder} is the shop's data folder: the test keeps to a folder of its own")
    for name in SHOP_FILES:
        if (folder / name).exists():
            raise NotThisFolder(f"{folder} holds the shop's records ({name}): the test keeps to a folder of its own")
    folder.mkdir(parents=True, exist_ok=True)
    return folder
