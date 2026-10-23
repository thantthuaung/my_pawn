# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The data folder (spec section 8), and the guard that keeps tests away from it."""
import sqlite3
import tempfile
from datetime import date
from pathlib import Path

import pytest

from pawnshop import db, night_draft, paths
from pawnshop.repo import NewLoan


def test_the_tests_use_a_temporary_data_folder():
    folder = paths.data_folder()
    assert folder != paths.real_data_folder()
    assert folder.is_relative_to(Path(tempfile.gettempdir()).resolve())
    assert paths.real_db_path() == folder / "pawnshop.db"
    assert paths.sample_db_path() == folder / "pawnshop_sample.db"
    assert paths.is_overridden()


def test_using_the_real_folder_fails_in_the_tests():
    real = paths.real_data_folder()
    target = real / "pawnshop-guard-check" / "pawnshop.db"
    with pytest.raises(AssertionError, match="real data folder"):
        db.connect(target)  # would make the folder first
    with pytest.raises(AssertionError, match="real data folder"):
        sqlite3.connect(f"{target.as_uri()}?mode=ro", uri=True)
    with pytest.raises(AssertionError, match="real data folder"):
        night_draft.save(real / "pawnshop_night_draft.json", [NewLoan(date(2026, 10, 21), "B-1", "A", "B", 1, "C")],
                         date(2026, 10, 21))
    with pytest.raises(AssertionError, match="real data folder"):
        (real / "pawnshop-guard-check.txt").write_text("x")
    assert not target.parent.exists()
    assert not (real / "pawnshop-guard-check.txt").exists()


def test_pawnshop_data_dir_moves_everything(monkeypatch, tmp_path):
    monkeypatch.setenv("PAWNSHOP_DATA_DIR", str(tmp_path / "elsewhere"))
    assert paths.data_folder() == (tmp_path / "elsewhere").resolve()
    assert paths.real_db_path().parent == (tmp_path / "elsewhere").resolve()
    monkeypatch.setenv("PAWNSHOP_DATA_DIR", "")
    assert paths.data_folder() == paths.real_data_folder()
    assert not paths.is_overridden()


def test_the_real_data_folder_is_the_apps_own_folder():
    assert paths.real_data_folder().name == "PawnShop"
