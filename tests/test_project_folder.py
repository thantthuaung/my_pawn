# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""A test run never leaves new files in the project folder (conftest.py checks after each test),
and never keeps a test's windows (conftest.py frees them after each test)."""
import os
import shutil
import subprocess
import sys

from conftest import PROJECT, files_under


def test_the_excel_file_the_old_test_left_is_gone():
    assert not (PROJECT / "never.xlsx").exists()


def test_it_sees_new_files_even_ones_git_would_ignore(tmp_path):
    before = files_under(tmp_path)
    (tmp_path / "exported.xlsx").write_text("x", encoding="utf-8")
    (tmp_path / "deep" / "er").mkdir(parents=True)
    (tmp_path / "deep" / "er" / "pawnshop.db").write_text("x", encoding="utf-8")
    assert files_under(tmp_path) - before == {
        str(tmp_path / "exported.xlsx"), str(tmp_path / "deep" / "er" / "pawnshop.db"),
    }


def test_it_leaves_out_what_tools_keep_there_by_themselves(tmp_path):
    for folder in ("__pycache__", ".pytest_cache", "venv", ".git"):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "file").write_text("x", encoding="utf-8")
    (tmp_path / ".DS_Store").write_text("x", encoding="utf-8")
    assert files_under(tmp_path) == set()


def test_it_leaves_out_the_phone_apps_build():
    """Gradle's thousands of files (android/.gradle, android/app/build) are the build's, not the tests'."""
    watched = files_under(PROJECT / "android")
    for name in (".gradle", ".kotlin", "build", "app/build"):
        folder = str(PROJECT / "android" / name) + os.sep
        assert not any(path.startswith(folder) for path in watched), name
    assert str(PROJECT / "android" / "app" / "build.gradle.kts") in watched  # its own files are watched


def run_tests_in_a_copy(tmp_path, test_source, **env):
    """A small project of its own with the real conftest.py: its folder is what is watched.
    `env`: more environment variables for it (e.g. PAWNSHOP_DATA_DIR)."""
    project = tmp_path / "project"
    (project / "tests").mkdir(parents=True)
    for name in ("conftest.py", "guard.py", "helpers.py"):  # conftest turns the guard on; `shop` uses helpers
        shutil.copy(PROJECT / "tests" / name, project / "tests" / name)
    (project / "tests" / "test_it.py").write_text(test_source, encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=str(PROJECT), PYTHONDONTWRITEBYTECODE="1", QT_QPA_PLATFORM="offscreen", **env)
    return subprocess.run(
        [sys.executable, "-m", "pytest", "tests/test_it.py", "-q", "-p", "no:cacheprovider"],
        cwd=project, env=env, capture_output=True, text=True, timeout=120,
    )


def test_a_test_that_leaves_a_file_fails_and_is_named(tmp_path):
    done = run_tests_in_a_copy(tmp_path, (
        "from pathlib import Path\n\n"
        "def test_tidy():\n"
        "    pass\n\n"
        "def test_untidy():\n"
        "    (Path(__file__).parent.parent / 'never.xlsx').write_text('x')\n\n"
        "def test_tidy_after_it():\n"
        "    pass\n"
    ))
    assert done.returncode != 0, done.stdout
    assert "this test left new files in the project folder: never.xlsx" in done.stdout
    assert "test_untidy" in done.stdout
    assert "3 passed, 1 error" in done.stdout  # only the test that did it


def test_a_test_that_uses_tmp_path_passes(tmp_path):
    done = run_tests_in_a_copy(tmp_path, (
        "def test_tidy(tmp_path):\n"
        "    (tmp_path / 'exported.xlsx').write_text('x')\n"
    ))
    assert done.returncode == 0, done.stdout


def test_a_tests_windows_are_freed_when_it_ends(tmp_path):
    """Closing only hides them: without conftest's windows_freed, each test's main window, Boss
    screen and the rest stayed in memory until the run ended (the shop laptop's crash, 28 Nov 2026)."""
    done = run_tests_in_a_copy(tmp_path, (
        "from PySide6.QtWidgets import QApplication\n\n"
        "def test_a_shop(shop):\n"
        "    assert shop.window.isVisible() and shop.boss.isVisible()\n\n"
        "def test_a_shop_again(shop):\n"
        "    names = [type(window).__name__ for window in QApplication.topLevelWidgets()]\n"
        "    assert names.count('MainWindow') == 1 and names.count('BossScreen') == 1, names\n\n"
        "def test_none_left(qapp):\n"
        "    assert QApplication.topLevelWidgets() == []\n"
    ))
    assert done.returncode == 0, done.stdout + done.stderr
    assert "3 passed" in done.stdout
