# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Write the cases the PC and Boss OK must both pass (tests/shared_cases.py) into tests/shared/:
the 10,000 random loans and the made-up shop's copy with the PC's answers on it. Run it after
a change to the PC's rules or answers (tests/test_shared_cases.py says when), then run Boss OK's
tests: they must give the same.

    venv/bin/python scripts/make_shared_cases.py

It never touches the shop's data folder: the made-up shop is built in a temporary folder."""
from __future__ import annotations

import sys
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(PROJECT / "tests"), str(PROJECT)]

import shared_cases  # noqa: E402


def main() -> int:
    shared_cases.write_all()
    for path in sorted(shared_cases.SHARED.iterdir()):
        print(f"{path.relative_to(PROJECT)}: {path.stat().st_size:,} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
