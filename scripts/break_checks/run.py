# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Deliberate-break checks: each break, made in a fresh copy of the project, must make the tests it
names fail, and the copy with no break must pass. So a test that would let a mistake through is
found. Kept here since 11 Dec 2026, so they can be run again (the older ones, in a temporary
folder, were lost on 27 Nov 2026).

    venv/bin/python scripts/break_checks/run.py burmese_2026_12_11
    venv/bin/python scripts/break_checks/run.py burmese_2026_12_11 --only "red label"
    venv/bin/python scripts/break_checks/run.py --list

Each set is a module in this folder: FILES, what pytest runs (files or single tests), and BREAKS,
each (what it breaks, the file, the text there, the text put in its place, the tests that must
fail: the start of their names). The copies are made in a temporary folder and deleted after;
nothing is written to the project folder or to the shop's data (PAWNSHOP_DATA_DIR points into
the temporary folder too, and the tests' own guard keeps out of the real one)."""
from __future__ import annotations

import argparse
import importlib
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent.parent
SKIP = shutil.ignore_patterns(
    ".git", "venv", ".venv", "__pycache__", ".pytest_cache", ".ruff_cache", "build", ".gradle", ".kotlin", "dist",
    "screenshots", "*.zip", ".idea", ".vscode",
)


def python() -> str:
    venv = PROJECT / "venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    return str(venv) if venv.exists() else sys.executable


COULD_NOT_START = "(the tests could not start)"
STOPPED = "(the run stopped before its summary)"
LONGEST = 20 * 60  # seconds a run may take: the longest set needs a few minutes
TOO_LONG = "(the run took over 20 minutes: it was stopped)"


def run_tests(copy: Path, files: list[str], data: Path) -> tuple[int, list[str], str]:
    """pytest in the copy: (its exit code, the tests that failed, the end of what it printed).
    A break that stops the tests from even starting (an error as the app's code is read) fails
    them all: COULD_NOT_START stands for them. A run that ends without its summary (a crash) is
    STOPPED: it counts as missed, as which tests failed isn't known. So does a run stopped after
    LONGEST (TOO_LONG): a break that makes a test wait for ever (12 Dec 2026: a real "Save as"
    box waited 15 hours, as the Mac's sleep doesn't count towards a time limit) is reported and
    the next break goes on."""
    env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(HERE), PAWNSHOP_DATA_DIR=str(data))
    try:
        done = subprocess.run(
            [python(), "-m", "pytest", "-p", "exit_fast", "-p", "no:cacheprovider", "-q", "-rfE", *files],
            cwd=copy, env=env, capture_output=True, text=True, timeout=LONGEST,
        )
    except subprocess.TimeoutExpired as stopped:  # its output so far comes as bytes
        out = stopped.stdout.decode("utf-8", "replace") if isinstance(stopped.stdout, bytes) else (stopped.stdout or "")
        return 1, [TOO_LONG], out[-1200:]
    lines = done.stdout.splitlines()
    failed = [line.split("::")[1].split(" ")[0] for line in lines if line.startswith(("FAILED ", "ERROR ")) and "::" in line]
    if any("errors during collection" in line or line.startswith("ERROR collecting") for line in lines):
        failed.append(COULD_NOT_START)
    elif done.returncode and not any(" passed" in line or " failed" in line or " error" in line for line in lines[-3:]):
        failed.append(STOPPED)
    return done.returncode, failed, done.stdout[-1200:]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("set", nargs="?", help="the set of breaks: a module in scripts/break_checks")
    parser.add_argument("--list", action="store_true", help="list the sets")
    parser.add_argument("--only", action="append", default=[], help="only the breaks whose name has this text (again for more)")
    args = parser.parse_args(argv)
    sets = sorted(path.stem for path in HERE.glob("*_20*.py"))
    if args.list or not args.set:
        print("\n".join(sets))
        return 0
    sys.path.insert(0, str(HERE))
    checks = importlib.import_module(args.set)
    with tempfile.TemporaryDirectory(prefix="pawnshop-breaks-") as folder:
        copy, data = Path(folder) / "copy", Path(folder) / "data"
        data.mkdir()

        def fresh() -> None:
            shutil.rmtree(copy, ignore_errors=True)
            shutil.copytree(PROJECT, copy, ignore=SKIP)

        fresh()
        code, failed, out = run_tests(copy, checks.FILES, data)
        print(f"no break: exit {code}, failed {failed}", flush=True)
        all_caught = code == 0
        if code:
            print(out)
        for what, name, old, new, expect in checks.BREAKS:
            if args.only and not any(text.lower() in what.lower() for text in args.only):
                continue
            fresh()
            path = copy / name
            text = path.read_text(encoding="utf-8")
            if text.count(old) != 1:
                print(f"[CAN'T MAKE] {what}: the text is in {name} {text.count(old)} times, not once", flush=True)
                all_caught = False
                continue
            path.write_text(text.replace(old, new), encoding="utf-8")
            code, failed, out = run_tests(copy, checks.FILES, data)
            caught = code != 0 and STOPPED not in failed and TOO_LONG not in failed and (
                COULD_NOT_START in failed or all(any(test.startswith(start) for test in failed) for start in expect))
            all_caught &= caught
            print(f"[{'caught' if caught else 'MISSED'}] {what}: {failed}" + ("" if caught else "\n" + out), flush=True)
    print("ALL CAUGHT" if all_caught else "SOME MISSED")
    return 0 if all_caught else 1


if __name__ == "__main__":
    sys.exit(main())
