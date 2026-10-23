# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Set a new password when the old one is forgotten (spec 6.1).

There is no reset button in the app on purpose: only someone at the shop PC,
with the project folder, can do this. Run it from the project folder:

    Windows: venv\\Scripts\\python scripts\\reset_password.py
    Mac:     venv/bin/python scripts/reset_password.py

It asks for the new password twice (nothing shows while you type) and writes
"Password reset" in Admin's change log. Add --sample to reset the sample
database's password instead. The app can stay open: the new password works
straight away.
"""
from __future__ import annotations

import argparse
import getpass
import sys
from collections.abc import Callable
from pathlib import Path

# Lets "python scripts/reset_password.py" find the pawnshop package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pawnshop import db, paths, security  # noqa: E402
from pawnshop.repo import Repo  # noqa: E402
from pawnshop.ui.lock import new_password_problem  # noqa: E402

REASON = "Reset with scripts/reset_password.py"
TRIES = 3


def reset(db_path: Path, ask: Callable[[str], str] = getpass.getpass, say: Callable[[str], None] = print) -> int:
    """Ask for the new password and save it. Returns the exit code (0 = done)."""
    if not db_path.exists():
        say(f"There is no database at {db_path}. Nothing was changed.")
        return 1
    try:
        conn = db.connect(db_path)
    except db.DatabaseTooNew:
        say("This database was made by a newer version of the app. Nothing was changed.")
        return 1
    try:
        repo = Repo(conn)
        say(f"Database: {db_path}")
        for _ in range(TRIES):
            new = ask("New password: ")
            problem = new_password_problem(new, ask("Type it again: "))
            if problem:
                say(problem)
                continue
            repo.set_password(*security.hash_password(new), REASON)
            say("Done. The new password opens Night entry, Reports, Admin and History.")
            say("The reset is in Admin → Change log.")
            return 0
        say("Nothing was changed.")
        return 1
    finally:
        conn.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Set a new password for Night entry, Reports, Admin and History.")
    parser.add_argument("--sample", action="store_true", help="the sample database instead of the real one")
    parser.add_argument("--db", type=Path, help=argparse.SUPPRESS)  # for the tests
    args = parser.parse_args(argv)
    target = args.db or (paths.sample_db_path() if args.sample else paths.real_db_path())
    return reset(target)


if __name__ == "__main__":
    sys.exit(main())
