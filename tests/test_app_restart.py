# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Admin → Screens → App size starts the app again by itself (11 Dec 2026): staff don't know to
close it and open it again. Only once nothing is open ("Finish these first"), and after a Yes;
it closes as usual but sends the boss no closing summary, and starts again exactly as it was
started: the same command (the practice icon's --sample too) and the same records folder
(PAWNSHOP_DATA_DIR), never other records. Started again, it shows "Size changed to 80%" and opens
the Boss screen and the Customer screen again if they were open."""
import os
import subprocess
import sys
import textwrap
import time
from datetime import date
from pathlib import Path

import pytest
from PySide6.QtCore import QProcess, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QMessageBox

from helpers import PASSWORD, TODAY, add_app
from pawnshop import app as app_module
from pawnshop import db, paths, security
from pawnshop.repo import APP_SIZE, Repo
from pawnshop.ui import strings as s
from test_lost_receipts import with_loan
from test_money_to_count import START, send_on_screen

PROJECT = Path(__file__).resolve().parent.parent


@pytest.fixture
def asked(monkeypatch):
    """The two questions, answered here: what each said, and Yes (or what the test puts in `answer`)."""
    said = {"warning": [], "question": [], "answer": QMessageBox.StandardButton.Yes}
    monkeypatch.setattr(QMessageBox, "warning", lambda parent, title, text, *rest: said["warning"].append(text))

    def question(parent, title, text, *rest):
        said["question"].append(text)
        return said["answer"]

    monkeypatch.setattr(QMessageBox, "question", question)
    return said


def pick_size(shop, choice):
    admin = shop.open_tab(3)
    admin.show_section("screens")
    shop.settle()
    admin.screens.size_row.buttons[choice].click()
    shop.settle()
    return admin.screens


def test_with_nothing_open_it_asks_then_starts_again_without_the_closing_summary(shop, asked, monkeypatch):
    closing = []
    monkeypatch.setattr(shop.store, "check_closing", lambda **kind: closing.append(kind))
    assert shop.boss.isVisible()  # the Shop opens it
    pick_size(shop, "80")
    assert asked["warning"] == []
    assert asked["question"] == [
        "The app starts again now at 80%.\n\nIf the app doesn't open again by itself, open it from the desktop icon."
    ]
    assert shop.repo.app_size() == "80"
    window = shop.window
    assert window.restart_note == "Size changed to 80%" and window.reopen == ["boss"]
    assert not window.isVisible() and not shop.boss.isVisible()  # closed, as usual: app.py starts it again
    assert closing == []  # starting again is not closing for the day


def test_no_means_nothing_changes(shop, asked):
    asked["answer"] = QMessageBox.StandardButton.No
    section = pick_size(shop, "80")
    assert len(asked["question"]) == 1 and shop.repo.app_size() == "fit"
    assert section.size_row.buttons["fit"].isChecked()  # the size in use stays chosen
    assert shop.window.isVisible() and shop.window.restart_note is None


def open_counter_loan(shop):
    shop.find(shop.add_loan(date(2026, 9, 10), 455_000, name="U Mya"))


def type_counter_search(shop):
    shop.counter.date_input.set_value(date(2026, 9, 10))


def counter_given_back_asks(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    shop.repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=shop.repo.quote_renew(loan, TODAY, 1).total)
    shop.store.jobs_changed.emit()
    shop.settle()
    strip = shop.counter.strip
    QTest.mouseClick(strip.bar, Qt.MouseButton.LeftButton)
    strip.cards[0].given_back_button.click()


def counter_paper_day_open(shop):
    shop.counter.paper_button.click()
    page = shop.counter.paper_page
    page.day_input.set_value(date(2026, 10, 9))
    page.day_button.click()
    page.day_password.setText(PASSWORD)
    page.day_password_button.click()


def night_entry_unsaved(shop):
    from test_night_entry import type_loan

    type_loan(shop.open_tab(1))


def night_entry_typing(shop):
    shop.open_tab(1).name_input.setText("Daw Su")


def money_to_count(shop):
    send_on_screen(shop, shop.add_loan(START, 455_000))
    shop.counter.next_customer()


def lost_receipts_typing(shop):
    shop.open_tab(5).find_form.name_input.setText("U Mya")


def lost_case_step_open(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    lost = shop.open_tab(5)
    lost.open_case(with_loan(shop.repo, loan).id)
    lost.edit_button.click()


def admin_edit_changed(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000)
    admin = shop.open_tab(3)
    admin.show_section("edit")
    admin.edit.show_loan(shop.repo.get_loan(loan.id))
    admin.edit.name_input.setText("U Mya Mya")


def admin_phone_being_added(shop):
    admin = shop.open_tab(3)
    admin.show_section("phones")
    phones = admin.phones
    phones.add_button.click()
    phones.first_password.setText(PASSWORD)
    phones.first_button.click()


def boss_phone_asked(shop):
    add_app(shop)
    shop.phones.signin.ask("Open History")


OPEN_THINGS = [
    (open_counter_loan, "Counter: U Mya's loan is open."),
    (type_counter_search, "Counter: a search is typed."),
    (counter_given_back_asks, "Counter: a receipt for the boss is being answered."),
    (counter_paper_day_open, "Counter: payments taken on paper are being entered."),
    (night_entry_unsaved, "Night entry: 1 loan not saved."),
    (night_entry_typing, "Night entry: a loan is being typed."),
    (money_to_count, "Money to count: 1 waiting to be counted."),
    (lost_receipts_typing, "Lost receipts: a search, a case or a step is being typed."),
    (lost_case_step_open, "Lost receipts: a search, a case or a step is being typed."),
    (admin_edit_changed, "Admin → Edit a loan: changes not saved."),
    (admin_phone_being_added, "Admin → Boss's phones: a phone is being added."),
    (boss_phone_asked, "The boss's phone is being asked to OK something."),
]


@pytest.mark.parametrize("make_open, said", OPEN_THINGS, ids=[make.__name__ for make, _ in OPEN_THINGS])
def test_anything_open_waits_and_says_what_to_finish_first(shop, asked, make_open, said):
    make_open(shop)
    shop.settle()
    assert said in shop.window.what_is_open()
    shop.window.change_size("80")
    assert asked["question"] == [] and len(asked["warning"]) == 1
    assert asked["warning"][0].startswith("Not changed yet. Finish these first, then choose the size again:")
    assert f"• {said}" in asked["warning"][0]
    assert shop.repo.app_size() == "fit" and shop.window.isVisible() and shop.window.restart_note is None


def test_with_nothing_open_nothing_is_said_to_be_open(shop):
    assert shop.window.what_is_open() == []


# ------------------------------------------------------------ the same command, the same records


def test_it_starts_again_with_the_same_command_and_nothing_else(tmp_path):
    records = tmp_path / "pawnshop_sample.db"
    program, args = app_module.restart_command(
        ["--sample"], "Size changed to 80%", ["boss"], records, frozen=True, executable=r"D:\PawnShop\App\PawnShop.exe")
    assert program == r"D:\PawnShop\App\PawnShop.exe"  # the built app: itself
    assert args == ["--sample", "--restarted", "Size changed to 80%", "--records", str(records), "--reopen", "boss"]
    program, args = app_module.restart_command(
        [], "Size changed to 67%", [], records, frozen=False, executable="/venv/bin/python", module="pawnshop.app")
    assert (program, args) == ("/venv/bin/python", ["-m", "pawnshop.app", "--restarted", "Size changed to 67%", "--records", str(records)])
    # Started again twice: what the first restart added is not carried along
    again = ["--sample", "--restarted", "Size changed to 80%", "--records", "/x.db", "--reopen", "boss"]
    assert app_module.own_arguments(again) == ["--sample"]


def test_it_is_started_with_this_apps_own_environment_and_folder(monkeypatch, tmp_path):
    started = []
    monkeypatch.setattr(QProcess, "startDetached", lambda *args: started.append(args) or (True, 1234))

    class Window:
        restart_note, reopen = "Size changed to 80%", []

    assert app_module.start_again(["--sample"], Window(), tmp_path / "pawnshop_sample.db")
    [(program, args, folder)] = started  # no environment of its own: this app's, PAWNSHOP_DATA_DIR and all
    assert program == sys.executable and "--sample" in args and folder == os.getcwd()


def child_environment(data):
    return dict(
        os.environ, PAWNSHOP_DATA_DIR=str(data), QT_QPA_PLATFORM="offscreen", PYTHONDONTWRITEBYTECODE="1",
        PYTHONPATH=os.pathsep.join([str(PROJECT), str(PROJECT / "tests")]),
    )


def sample_records(data):
    data.mkdir()
    path = data / paths.SAMPLE_DB_FILENAME
    conn = db.connect(path)
    repo = Repo(conn)
    repo.mark_as_sample()
    repo.set_password(*security.hash_password("1234"), "Set for the test")
    repo.remember(APP_SIZE, "80")
    conn.close()
    return path


def test_started_again_it_opens_the_same_records_and_says_why(tmp_path):
    """The very command app.py runs, in a new process with this app's environment: the sample's
    records, in the same folder, and the note."""
    data = tmp_path / "data"
    records = sample_records(data)
    program, args = app_module.restart_command(
        ["--sample"], "Size changed to 80%", [], records, frozen=False, executable=sys.executable, module="pawnshop.app")
    child = subprocess.Popen([program, *args], cwd=PROJECT, env=child_environment(data),
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    log = records.with_suffix(".log")
    try:
        end = time.monotonic() + 60
        while not (log.exists() and "Started again: Size changed to 80%" in log.read_text(encoding="utf-8")):
            assert child.poll() is None, child.stderr.read().decode(errors="replace")[-2000:]
            assert time.monotonic() < end, "timed out"
            time.sleep(0.2)
    finally:
        child.kill()
        child.wait()
    text = log.read_text(encoding="utf-8")
    assert f"Started with {records}" in text  # the same records, nothing else
    assert sorted(path.name for path in data.glob("*.db")) == [paths.SAMPLE_DB_FILENAME]


def test_started_again_with_other_records_it_opens_nothing(tmp_path):
    data = tmp_path / "data"
    records = sample_records(data)
    elsewhere = tmp_path / "elsewhere" / "pawnshop.db"
    script = textwrap.dedent(f"""
        import sys
        from PySide6.QtWidgets import QMessageBox
        QMessageBox.critical = staticmethod(lambda parent, title, text, *rest: print("SAID:", text))
        from pawnshop import app
        sys.exit(app.main(["--sample", "--restarted", "Size changed to 80%", "--records", {str(elsewhere)!r}]))
    """)
    done = subprocess.run([sys.executable, "-c", script], cwd=PROJECT, env=child_environment(data),
                          capture_output=True, text=True, timeout=60)
    assert done.returncode == 1, done.stderr[-2000:]
    assert "SAID: The app started again with other records" in done.stdout
    assert not elsewhere.exists() and not elsewhere.parent.exists()
    assert "Nothing was opened" in records.with_suffix(".log").read_text(encoding="utf-8")


def test_started_again_it_shows_the_note_and_opens_the_boss_screen(tmp_path, qapp):
    path = tmp_path / "pawnshop.db"
    conn = db.connect(path)
    Repo(conn).set_password(*security.hash_password("1234"), "Set for the test")
    conn.close()
    startup = app_module.Startup(path, sample=False, restarted="Size changed to 80%", reopen=["boss"])
    try:
        end = time.monotonic() + 10
        while startup.window is None and not startup.failed:
            assert time.monotonic() < end, "timed out"
            qapp.processEvents()
            time.sleep(.005)
        qapp.processEvents()
        window = startup.window
        assert window.note_chip.isVisible() and window.note_chip.text() == "Size changed to 80%"
        assert startup.boss.isVisible()
        assert not startup.intro.running  # no intro: straight to the Counter
    finally:
        startup.intro.finish()
        for other in (startup.window, startup.boss):
            if other is not None:
                other.close()
        if startup.conn is not None:
            startup.conn.close()
        qapp.processEvents()
