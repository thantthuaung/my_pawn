# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
import atexit
import os
import shutil
import sqlite3
import tempfile
from pathlib import Path
from urllib.parse import unquote, urlparse

# Draw the screens off screen, so the UI tests need no monitor.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

# The tests never touch the shop's data folder: anything that asks pawnshop.paths
# for it gets this temporary folder instead (and the guard below catches the rest).
TEST_DATA_DIR = Path(tempfile.mkdtemp(prefix="pawnshop-tests-"))
os.environ["PAWNSHOP_DATA_DIR"] = str(TEST_DATA_DIR)
atexit.register(shutil.rmtree, TEST_DATA_DIR, ignore_errors=True)

import pytest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

PROJECT = Path(__file__).resolve().parent.parent
TOOLS_FOLDERS = {".git", "venv", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache"}


def files_under(folder: Path) -> set[str]:
    """Every file under `folder`, but for what tools and the Mac keep there by themselves."""
    found = set()
    for here, folders, names in os.walk(folder):
        folders[:] = [name for name in folders if name not in TOOLS_FOLDERS]
        found.update(os.path.join(here, name) for name in names if name != ".DS_Store")
    return found


PROJECT_FILES = files_under(PROJECT)  # as the test run starts


@pytest.fixture(scope="session")
def qapp():
    from pawnshop import app as app_module

    app = QApplication.instance() or QApplication([])
    app_module.apply_style(app)
    app_module.setup_keyboard(app)
    return app


def _file_of(database: object) -> Path | None:
    text = os.fspath(database) if not isinstance(database, str) else database
    if text.startswith("file:"):
        text = unquote(urlparse(text).path)
    return None if text in ("", ":memory:") else Path(text).resolve()


@pytest.fixture(autouse=True)
def never_the_real_data_folder(monkeypatch):
    """A test that would open a database, make a folder, or write or move a file
    in the real data folder fails at once, before anything is created there."""
    from pawnshop import paths

    real = paths.real_data_folder().resolve()

    def check(path: Path | None) -> None:
        if path is not None and path.is_relative_to(real):
            raise AssertionError(f"a test tried to use {path}, in the real data folder")

    connect, mkdir, open_, replace = sqlite3.connect, Path.mkdir, Path.open, os.replace

    def guarded_connect(database, *args, **kwargs):
        check(_file_of(database))
        return connect(database, *args, **kwargs)

    def guarded_mkdir(self, *args, **kwargs):
        check(self.resolve())
        return mkdir(self, *args, **kwargs)

    def guarded_open(self, mode="r", *args, **kwargs):
        if any(letter in mode for letter in "wax+"):
            check(self.resolve())
        return open_(self, mode, *args, **kwargs)

    def guarded_replace(source, target, *args, **kwargs):
        check(Path(target).resolve())
        return replace(source, target, *args, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", guarded_connect)
    monkeypatch.setattr(Path, "mkdir", guarded_mkdir)
    monkeypatch.setattr(Path, "open", guarded_open)
    monkeypatch.setattr(os, "replace", guarded_replace)


@pytest.fixture(autouse=True)
def nothing_new_in_the_project_folder():
    """A test run never leaves new files in the project folder. Looked at after each test,
    so the failure names the test that did it, and git ignoring the file can't hide it."""
    yield
    left = files_under(PROJECT) - PROJECT_FILES
    if left:
        PROJECT_FILES.update(left)  # fails this test, not every one after it
        names = ", ".join(sorted(os.path.relpath(path, PROJECT) for path in left))
        pytest.fail(f"this test left new files in the project folder: {names}. Use tmp_path.")


@pytest.fixture(autouse=True)
def quick_passwords(monkeypatch):
    """Fewer hashing rounds, so the many unlocks in the tests stay fast."""
    from pawnshop import security

    monkeypatch.setattr(security, "ROUNDS", 1_000)


@pytest.fixture
def shop(tmp_path, qapp):
    from helpers import Shop

    shop = Shop(tmp_path, qapp)
    yield shop
    shop.close()
