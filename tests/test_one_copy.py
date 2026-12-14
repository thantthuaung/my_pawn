# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""One copy of the app at a time (14 Dec 2026, spec section 8). Pressing the desktop icon while the
app is open brings the open window to the front (back from the taskbar if minimized) instead of a
second copy on the same records. The practice app and the real one: one at a time, with a message.
A copy that froze is never opened twice; one that crashed leaves nothing that stops the next start;
the app starting again by itself (App size) waits for the old copy to close.

The open copy is a real second process here, as on the laptop: the lock and the line are the
computer's, not Python's."""
import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest
from PySide6.QtCore import QLockFile

from pawnshop.ui import one_copy
from pawnshop.ui import strings as s
from test_app_restart import PROJECT, child_environment, sample_records

# The open copy: takes the lock, opens its line (unless "no line"), shows a window and minimizes it,
# and says on its output what happens. "frozen": its line never answers (no event loop).
# "close after": it closes by itself a moment later, as the app does before starting itself again.
OPEN_COPY = textwrap.dedent("""
    import sys, time
    from pathlib import Path
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QWidget
    from pawnshop.ui import one_copy

    app = QApplication([])
    folder, kind, mode = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
    held = one_copy.claim(folder, kind, tell=print)
    assert isinstance(held, one_copy.Held), held
    window = QWidget()
    window.showMaximized()
    window.showMinimized()
    original = one_copy.bring_forward
    def bring_forward(w):
        original(w)
        print("SHOWN", "minimized" if w.isMinimized() else "not minimized", flush=True)
    one_copy.bring_forward = bring_forward
    if mode != "no line":
        held.listen(lambda: window)
    print("READY", flush=True)
    if mode == "frozen":
        time.sleep(120)
    if mode == "close after":
        QTimer.singleShot(1500, lambda: (held.release(), print("RELEASED", flush=True), app.quit()))
    QTimer.singleShot(120_000, app.quit)
    app.exec()
""")


@pytest.fixture
def quick(monkeypatch):
    """A copy that doesn't answer is given up on sooner here than on the laptop."""
    monkeypatch.setattr(one_copy, "CONNECT_MS", 1500)
    monkeypatch.setattr(one_copy, "ANSWER_MS", 1500)


@pytest.fixture
def open_copy(tmp_path):
    """Starts the open copy in another process; each is stopped at the end."""
    started = []

    def start(folder, kind=one_copy.REAL, mode="normal"):
        child = subprocess.Popen([sys.executable, "-c", OPEN_COPY, str(folder), kind, mode], cwd=PROJECT,
                                 env=child_environment(tmp_path / "unused"), stdout=subprocess.PIPE,
                                 stderr=subprocess.PIPE, text=True)
        started.append(child)
        assert read_line(child) == "READY"
        return child

    yield start
    for child in started:
        child.kill()
        child.wait()


def read_line(child, seconds=30):
    """The open copy's next line (it prints only what the test waits for)."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        line = child.stdout.readline()
        if line:
            return line.strip()
        assert child.poll() is None, child.stderr.read()[-2000:]
    raise AssertionError("the open copy said nothing")


def second(folder, kind=one_copy.REAL, wait_ms=0):
    said = []
    outcome = one_copy.claim(folder, kind, wait_ms=wait_ms, tell=said.append)
    return outcome, said


def test_a_second_start_brings_the_open_window_forward_and_opens_nothing(tmp_path, qapp, open_copy):
    child = open_copy(tmp_path)
    outcome, said = second(tmp_path)
    assert outcome == one_copy.BROUGHT_FORWARD and said == []  # not a word: the window is simply in front
    assert read_line(child) == "SHOWN not minimized"  # back from the taskbar
    # and again: the third press too
    assert second(tmp_path) == (one_copy.BROUGHT_FORWARD, [])
    assert read_line(child) == "SHOWN not minimized"
    assert child.poll() is None  # the open one goes on as it was


@pytest.mark.parametrize("open_kind, wanted, message", [
    (one_copy.PRACTICE, one_copy.REAL, "Pawn Shop (practice) is open. Close it first, then open Pawn Shop."),
    (one_copy.REAL, one_copy.PRACTICE, "Pawn Shop is open. Close it first, then open Pawn Shop (practice)."),
])
def test_the_practice_app_and_the_real_one_open_one_at_a_time(tmp_path, qapp, open_copy, open_kind, wanted, message):
    """So staff never type real payments into the practice app: the open one comes to the front to be closed."""
    child = open_copy(tmp_path, open_kind)
    outcome, said = second(tmp_path, wanted)
    assert outcome == one_copy.OTHER_OPEN and said == [message]
    assert read_line(child) == "SHOWN not minimized"


def test_after_a_crash_the_next_start_opens(tmp_path, qapp, open_copy):
    """A copy that crashed (or the laptop switched off) leaves its lock file and, on the Mac, its line's
    file: neither stops the next start."""
    child = open_copy(tmp_path)
    child.kill()
    child.wait()
    assert (tmp_path / one_copy.LOCK_FILE).exists()  # left behind
    held, said = second(tmp_path)
    assert isinstance(held, one_copy.Held) and said == []
    try:
        assert held.listen(lambda: None)  # its line opens again too
    finally:
        held.release()
    assert not (tmp_path / one_copy.LOCK_FILE).exists()


@pytest.mark.parametrize("mode", ["frozen", "no line"])
def test_a_copy_that_isnt_answering_is_never_opened_twice(tmp_path, qapp, open_copy, quick, mode):
    """It may be in the middle of saving: nothing opens, and staff are told what to do."""
    open_copy(tmp_path, mode=mode)
    started = time.monotonic()
    outcome, said = second(tmp_path)
    assert outcome == one_copy.NOT_ANSWERING
    assert said == ["Pawn Shop is already open but isn't answering. Wait a minute; if it still doesn't answer, "
                    "end it in Task Manager or restart the laptop."]
    assert time.monotonic() - started < 10


def test_started_again_by_itself_it_waits_for_the_old_copy_to_close(tmp_path, qapp, open_copy):
    """App size: the old copy is closing; the new one takes over, and brings nothing forward."""
    child = open_copy(tmp_path, mode="close after")
    held, said = second(tmp_path, wait_ms=10_000)
    try:
        assert isinstance(held, one_copy.Held) and said == []
        assert read_line(child) == "RELEASED"  # it waited for it, and asked it nothing
    finally:
        held.release()


def test_started_again_while_the_old_copy_stays_open_it_brings_it_forward(tmp_path, qapp, open_copy):
    """Someone pressed the icon while it was starting again, and that one opened first: no second copy."""
    child = open_copy(tmp_path)
    assert second(tmp_path, wait_ms=500) == (one_copy.BROUGHT_FORWARD, [])
    assert read_line(child) == "SHOWN not minimized"


def test_other_records_folders_are_not_the_same_app(tmp_path, qapp, open_copy):
    """The lock is the records folder's: tests and checks with their own folder never meet the shop's app."""
    open_copy(tmp_path / "shop")
    held, said = second(tmp_path / "elsewhere")
    assert isinstance(held, one_copy.Held) and said == []
    held.release()


def test_a_lock_from_another_computer_is_cleared(tmp_path, qapp):
    """The records folder copied from another laptop with a crashed copy's lock: Qt can't check that
    computer's programs and would keep it for ever; the app clears it."""
    (tmp_path / one_copy.LOCK_FILE).write_text("4321\nPawnShop\nOLD-LAPTOP\nsome-other-machine-id\nboot\n",
                                               encoding="utf-8")
    held, said = second(tmp_path)
    assert isinstance(held, one_copy.Held) and said == []
    held.release()


def test_a_lock_this_copy_holds_is_not_taken_by_another_start_in_it(tmp_path, qapp):
    """The lock itself (no line opened): a second claim can't have it while the first holds it."""
    first = one_copy.claim(tmp_path, one_copy.REAL, tell=print)
    try:
        lock = QLockFile(str(tmp_path / one_copy.LOCK_FILE))
        lock.setStaleLockTime(0)
        assert not lock.tryLock(0)
    finally:
        first.release()


def test_the_line_has_one_short_name_for_each_records_folder(tmp_path):
    shop = one_copy.line_name(tmp_path / "Data")
    assert shop == one_copy.line_name(tmp_path / "Data" / ".." / "Data")  # the same folder however it is written
    assert shop != one_copy.line_name(tmp_path / "Other")
    assert len(shop) < 40  # the Mac keeps it as a file whose whole path has a length limit


# ------------------------------------------------------------ the app itself


def run_app(data, *extra):
    return subprocess.Popen([sys.executable, "-m", "pawnshop.app", "--sample", *extra], cwd=PROJECT,
                            env=child_environment(data), stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)


def wait_for(log, text, child, seconds=60):
    end = time.monotonic() + seconds
    while not (log.exists() and text in log.read_text(encoding="utf-8")):
        assert child.poll() is None, child.stderr.read()[-2000:]
        assert time.monotonic() < end, f"timed out waiting for {text!r}"
        time.sleep(0.2)


def test_the_app_opened_twice_from_its_icon_is_one_app(tmp_path):
    """The very app, twice, as two presses of the practice icon: the second brings the first forward
    and ends; the records are opened once."""
    data = tmp_path / "data"
    records = sample_records(data)
    log = records.with_suffix(".log")
    first = run_app(data)
    try:
        wait_for(log, f"Started with {records}", first)
        again = run_app(data)
        assert again.wait(timeout=60) == 0, again.stderr.read()[-2000:]
        wait_for(log, "the open window came to the front", first)
        assert log.read_text(encoding="utf-8").count("Started with") == 1  # opened once
        assert first.poll() is None
    finally:
        first.kill()
        first.wait()


def test_the_app_asks_for_its_turn_before_anything_else_and_waits_when_started_again(tmp_path):
    """main(): the practice icon as practice, the real one as real; started again by itself, it waits
    for the old copy; a second start ends without opening anything (no app size, no window)."""
    data = tmp_path / "data"
    records = sample_records(data)
    script = textwrap.dedent("""
        import sys
        from pawnshop import app
        from pawnshop.ui import app_size, one_copy
        app_size.start = lambda *a: print("OPENED") or sys.exit(9)
        def claim(folder, kind, *, wait_ms, tell):
            print("CLAIM", folder.name, kind, wait_ms)
            return one_copy.BROUGHT_FORWARD
        one_copy.claim = claim
        sys.exit(app.main(sys.argv[1:]))
    """)

    def main(*args):
        done = subprocess.run([sys.executable, "-c", script, *args], cwd=PROJECT, env=child_environment(data),
                              capture_output=True, text=True, timeout=60)
        assert done.returncode == 0, done.stderr[-2000:]
        assert "OPENED" not in done.stdout
        return done.stdout.split()

    assert main("--sample") == ["CLAIM", "data", "practice", "0"]
    assert main() == ["CLAIM", "data", "real", "0"]
    assert main("--sample", "--restarted", "Size changed to 80%", "--records", str(records)) == [
        "CLAIM", "data", "practice", str(one_copy.RESTART_WAIT_MS)]
