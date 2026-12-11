# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""A pytest plugin for the break checks' runs (run.py): once the summary is written, the process
ends at once, instead of Qt destroying every window left over one by one. The tests' temporary
data folder is removed first, as conftest's own clean-up would."""
import os
import shutil
import sys

_status = 0


def pytest_sessionfinish(session, exitstatus):
    global _status
    _status = int(exitstatus)


def pytest_unconfigure(config):
    conftest = sys.modules.get("conftest")
    if conftest is not None and hasattr(conftest, "TEST_DATA_DIR"):
        shutil.rmtree(conftest.TEST_DATA_DIR, ignore_errors=True)
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_status)
