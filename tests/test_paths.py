# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The data folder (spec section 8), and the guard that keeps tests away from it (guard.py)."""
import os
import shutil
import sqlite3
import sys
import tempfile
from datetime import date, datetime
from pathlib import Path

import pytest
from openpyxl import Workbook

import guard
from pawnshop import app as app_module
from pawnshop import backup, db, export, night_draft, paths
from pawnshop.reports import day_report
from pawnshop.repo import NewLoan, Repo


def test_the_tests_use_a_temporary_data_folder():
    folder = paths.data_folder()
    assert folder != paths.real_data_folder()
    assert folder.is_relative_to(Path(tempfile.gettempdir()).resolve())
    assert paths.real_db_path() == folder / "pawnshop.db"
    assert paths.sample_db_path() == folder / "pawnshop_sample.db"
    assert paths.is_overridden()


CHECK = "pawnshop-guard-check"  # no file of the shop is called this
NEVER = f"{CHECK}-missing"  # moved or deleted: never there, so a broken guard harms nothing


def a_file(tmp_path):
    path = tmp_path / "a.txt"
    path.write_text("x", encoding="utf-8")
    return path


def a_repo(tmp_path):
    return Repo(db.connect(tmp_path / "pawnshop.db"))


# Every way a test could change the real data folder, through the app's code or Python's.
WAYS = {
    "make a database there": lambda real, tmp: db.connect(real / CHECK / "pawnshop.db"),
    "open a database by its link, read-only": lambda real, tmp: sqlite3.connect(
        f"{(real / CHECK / 'pawnshop.db').as_uri()}?mode=ro", uri=True
    ),
    "make a database by its link": lambda real, tmp: sqlite3.connect(f"{(real / CHECK).as_uri()}.db?mode=rwc", uri=True),
    "open a database by a text path": lambda real, tmp: sqlite3.connect(os.path.join(str(real), f"{CHECK}.db")),
    "Night entry's draft": lambda real, tmp: night_draft.save(
        real / f"{CHECK}.json", [NewLoan(date(2026, 10, 21), "B-1", "A", "B", 1, "C")], date(2026, 10, 21)
    ),
    "Path.write_text": lambda real, tmp: (real / f"{CHECK}.txt").write_text("x"),
    "open() with a text path": lambda real, tmp: open(os.path.join(str(real), f"{CHECK}.txt"), "a"),
    "make a folder": lambda real, tmp: (real / CHECK).mkdir(parents=True),
    "os.makedirs": lambda real, tmp: os.makedirs(real / CHECK / "inside"),
    "touch a file": lambda real, tmp: (real / f"{CHECK}.txt").touch(),
    "an Excel file": lambda real, tmp: Workbook().save(real / f"{CHECK}.xlsx"),
    "the Reports export": lambda real, tmp: export.write_report(
        real / f"{CHECK}.xlsx", day_report(a_repo(tmp), date(2026, 10, 21), date(2026, 10, 21)), [],
        sample=False, now=datetime(2026, 10, 21, 21, 0),
    ),
    "the error log": lambda real, tmp: app_module.setup_error_log(real / f"{CHECK}.log"),
    "a backup into it": lambda real, tmp: backup.copy_database(a_repo(tmp).conn, real / CHECK / f"{CHECK}.db"),
    "copy a file into it": lambda real, tmp: shutil.copy(a_file(tmp), real / f"{CHECK}.txt"),
    "move a file into it": lambda real, tmp: os.replace(a_file(tmp), real / f"{CHECK}.txt"),
    "move a file out of it": lambda real, tmp: shutil.move(real / f"{NEVER}.db", tmp / "moved.db"),
    "rename a file out of it": lambda real, tmp: os.rename(real / f"{NEVER}.db", tmp / "moved.db"),
    "delete a file": lambda real, tmp: (real / f"{NEVER}.db").unlink(missing_ok=True),
    "delete a folder": lambda real, tmp: shutil.rmtree(real / NEVER),
    "a temporary file there": lambda real, tmp: tempfile.mkstemp(dir=real, prefix=CHECK),
}


@pytest.mark.parametrize("way", WAYS)
def test_using_the_real_folder_fails_in_the_tests(way, tmp_path):
    real = paths.real_data_folder()
    with pytest.raises(AssertionError, match="real data folder"):
        WAYS[way](real, tmp_path)
    if real.exists():
        assert [path.name for path in real.iterdir() if path.name.startswith(CHECK)] == []


@pytest.mark.skipif(os.name == "nt", reason="making a shortcut (symlink) on Windows needs admin rights")
def test_a_shortcut_to_the_real_folder_does_not_get_past(tmp_path):
    shortcut = tmp_path / "shortcut"
    os.symlink(paths.real_data_folder(), shortcut, target_is_directory=True)
    with pytest.raises(AssertionError, match="real data folder"):
        (shortcut / f"{CHECK}.txt").write_text("x")


@pytest.mark.skipif(sys.platform not in ("win32", "darwin"), reason="only Windows and the Mac ignore capitals")
def test_the_real_folder_in_capitals_does_not_get_past():
    with pytest.raises(AssertionError, match="real data folder"):
        (Path(str(paths.real_data_folder()).upper()) / f"{CHECK}.txt").write_text("x")


def test_reading_and_other_folders_are_allowed(tmp_path):
    real = paths.real_data_folder()
    if real.exists():
        list(real.iterdir())
    (tmp_path / "PawnShop-copy").mkdir()  # a name that starts the same is another folder
    (tmp_path / "PawnShop-copy" / "pawnshop.db").write_text("x")
    sqlite3.connect(":memory:").close()
    sqlite3.connect("file::memory:?cache=shared", uri=True).close()


@pytest.mark.parametrize(
    "link, windows, file",
    [
        # Path.as_uri() on Windows: what the guard missed on the shop PC.
        ("file:///C:/Users/Teddy/AppData/Local/PawnShop/pawnshop.db?mode=ro", True,
         r"C:\Users\Teddy\AppData\Local\PawnShop\pawnshop.db"),
        ("file:///c:/Users/Thant%20Thu/AppData/Local/PawnShop/pawnshop.db", True,
         r"C:\Users\Thant Thu\AppData\Local\PawnShop\pawnshop.db"),
        ("file://localhost/C:/Shop/pawnshop.db", True, r"C:\Shop\pawnshop.db"),
        ("file:C:/Shop/pawnshop.db", True, r"C:\Shop\pawnshop.db"),
        ("file:///C|/Shop/pawnshop.db", True, r"C:\Shop\pawnshop.db"),
        ("file://shop-pc/share/PawnShop/pawnshop.db", True, r"\\shop-pc\share\PawnShop\pawnshop.db"),
        (r"C:\Users\Teddy\AppData\Local\PawnShop\pawnshop.db", True,
         r"C:\Users\Teddy\AppData\Local\PawnShop\pawnshop.db"),
        ("file:///Users/teddy/Library/Application%20Support/PawnShop/pawnshop.db?mode=ro", False,
         "/Users/teddy/Library/Application Support/PawnShop/pawnshop.db"),
        ("file::memory:?cache=shared", False, None),
        ("file:memdb1?mode=memory&cache=shared", True, None),
        (":memory:", True, None),
    ],
)
def test_the_guard_reads_database_links_on_windows_and_the_mac(link, windows, file):
    assert guard.database_file(link, windows=windows) == file


def test_pawnshop_data_dir_moves_everything(monkeypatch, tmp_path):
    monkeypatch.setenv("PAWNSHOP_DATA_DIR", str(tmp_path / "elsewhere"))
    assert paths.data_folder() == (tmp_path / "elsewhere").resolve()
    assert paths.real_db_path().parent == (tmp_path / "elsewhere").resolve()
    monkeypatch.setenv("PAWNSHOP_DATA_DIR", "")
    assert paths.data_folder() == paths.real_data_folder()
    assert not paths.is_overridden()


def test_the_real_data_folder_is_the_apps_own_folder():
    assert paths.real_data_folder().name == "PawnShop"


# The shop laptop keeps its records in D:\PawnShop\Data (PAWNSHOP_DATA_DIR, 28 Nov 2026), not
# in the app's own folder: the tests point the variable elsewhere, and the guard keeps them
# away from the folder it named, in the test run and in the processes the tests start.
SHOP_FOLDER_RUN = """
import os, sqlite3, subprocess, sys
from pathlib import Path
import pytest
from pawnshop import paths

def test_the_tests_use_another_folder():
    assert paths.data_folder() != SHOP.resolve()

def test_writing_there_fails():
    with pytest.raises(AssertionError, match="real data folder"):
        (SHOP / "pawnshop-guard-check.txt").write_text("x")

def test_opening_a_database_there_fails():
    with pytest.raises(AssertionError, match="real data folder"):
        sqlite3.connect(SHOP / "pawnshop.db")

def test_a_process_the_tests_start_guards_it_too():
    code = (
        "import sys\\nimport guard\\nfrom pawnshop import paths\\n"
        "guard.install(paths.real_data_folder())  # as the tests' child processes do\\n"
        "try:\\n    open(sys.argv[1], 'w')\\nexcept AssertionError:\\n    sys.exit(7)\\n"
    )
    path = os.pathsep.join([str(Path(__file__).parent), os.environ["PYTHONPATH"]])
    done = subprocess.run([sys.executable, "-c", code, str(SHOP / "pawnshop-guard-check.txt")],
                          env=dict(os.environ, PYTHONPATH=path), timeout=60)
    assert done.returncode == 7
"""


def test_the_folder_pawnshop_data_dir_names_is_guarded_too(tmp_path):
    from test_project_folder import run_tests_in_a_copy

    shop_folder = tmp_path / "Data"
    shop_folder.mkdir()
    done = run_tests_in_a_copy(tmp_path, f"SHOP = __import__('pathlib').Path({str(shop_folder)!r})\n" + SHOP_FOLDER_RUN,
                               PAWNSHOP_DATA_DIR=str(shop_folder))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "4 passed" in done.stdout
    assert list(shop_folder.iterdir()) == []  # nothing was made there
