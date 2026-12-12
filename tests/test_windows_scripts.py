# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The shop laptop's updater, scripts/windows/update_laptop.bat, and go_back.bat (12 Dec 2026):
what can be checked without Windows. Each is a .bat whose first lines start PowerShell on the
file itself (PowerShell skips them as a comment). They run for real only on the laptop; on the
Mac, scripts/windows/check_on_mac.sh runs them on a pretend D:\\PawnShop."""
import re
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
SCRIPTS = [PROJECT / "scripts" / "windows" / name for name in ("update_laptop.bat", "go_back.bat")]
# Variables that differ only in case are the same variable in PowerShell: an exit code called
# $code once replaced the code folder, $Code (found on the Mac, 12 Dec 2026). These pairs are a
# function's parameter and a variable of another function, never the same one.
SEPARATE = {"text", "folder", "files", "bytes", "parts"}


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda path: path.name)
def test_plain_english_letters_only_and_the_batch_part_first(script):
    raw = script.read_bytes()
    assert raw.isascii(), "plain English letters only (the laptop's console)"
    lines = raw.decode("ascii").splitlines()
    assert lines[0] == "<# : batch part"  # cmd: a label; PowerShell: the start of a comment
    end = lines.index("#>")
    batch = lines[1:end]
    assert batch[0] == "@echo off" and batch[-1].startswith("exit /b")  # cmd never reads past it
    assert any("powershell.exe" in line and "ReadAllText($env:UPDATE_BAT)" in line for line in batch)
    assert not any("#>" in line for line in batch)


@pytest.mark.parametrize("script", SCRIPTS, ids=lambda path: path.name)
def test_no_two_variables_differ_only_in_case(script):
    names = set(re.findall(r"\$([A-Za-z_][A-Za-z0-9_]*)", script.read_text(encoding="ascii")))
    by_case = {}
    for name in names:
        by_case.setdefault(name.lower(), set()).add(name)
    clashes = {low: spellings for low, spellings in by_case.items() if len(spellings) > 1 and low not in SEPARATE}
    assert clashes == {}


def test_the_files_the_updater_needs_in_a_zip_are_all_in_the_project():
    """The updater stops if the zip lacks any of these: they must all be here, or a good zip
    would be refused. Boss OK's file and adb are not in the zip: they come from the old folder."""
    text = SCRIPTS[0].read_text(encoding="ascii")
    [needed] = re.findall(r"foreach \(\$need in ([^)]*)\)", text)
    names = re.findall(r"'([^']+)'", needed)
    assert "scripts/windows/go_back.bat" in names and "pawnshop.spec" in names
    assert [name for name in names if not (PROJECT / name).is_file()] == []


def test_bat_files_get_windows_line_endings_in_the_zip():
    assert "*.bat text eol=crlf" in (PROJECT / ".gitattributes").read_text(encoding="utf-8").splitlines()
