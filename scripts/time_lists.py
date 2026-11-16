# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Time every list in the app with a busy day's numbers: 300 events, receipts, loans or
changes; then the start-up intro's frames.

Run from the project folder (it takes about a minute):
    Mac:     venv/bin/python scripts/time_lists.py
    Windows: venv\\Scripts\\python scripts\\time_lists.py

Each line is one list: how long it takes to show it, lay it out and draw it (the
slower of two tries). Over 1 second is marked SLOW. The last line is the intro: how
many frames a second it paints at its busiest moment (1366 × 690, the smallest window);
under 30 is marked SLOW. Not part of the tests: how fast a PC is should never stop a
build. Everything is made in a temporary folder, deleted at the end; the shop's data is
never touched.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

# Lets "python scripts/time_lists.py" find the pawnshop package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pawnshop.repo import NewLoan, NewLostCase, Repo, Told  # noqa: E402

N = 300  # a busy day
SLOW = 1.0  # seconds
INTRO_FPS = 30  # the start-up intro must paint at least this many frames a second
INTRO_NAME = "Start-up intro, at its busiest"
TODAY = date(2026, 10, 21)


class Clock:
    """The repository's clock, moved on a minute for each thing done."""

    def __init__(self) -> None:
        self.now = datetime(2026, 10, 21, 8, 0)

    def __call__(self) -> datetime:
        return self.now

    def tick(self) -> None:
        self.now += timedelta(minutes=1)


# ------------------------------------------------------------ a busy day's records


def old_loans(repo: Repo, clock: Clock, n: int, day: date = date(2026, 9, 1), amount: int | None = None,
              prefix: str = "A") -> list:
    """n loans pawned on `day` (typed in that night)."""
    clock.now = datetime.combine(day, datetime.min.time()).replace(hour=20)
    loans = repo.add_loans([
        NewLoan(day, f"{prefix}-{i}", f"Customer {prefix}{i}", f"No. {i}, Pyay Road, Kamayut",
                amount or (100 + i) * 1000, "Gold ring, 1 kyattha")
        for i in range(n)
    ])
    clock.now = datetime(2026, 10, 21, 8, 0)
    return loans


def busy_day(repo: Repo, clock: Clock, n: int = N) -> None:
    """n - 1 events today, in these shares of 300: 100 redeems, 80 renewals, 40 partial
    payments, 20 receipts given back, 19 Admin edits and 40 Night entry saves (setting
    the password is the last one)."""
    def share(k: int) -> int:
        return k * n // N

    redeems, renewals, partials, edits = share(100), share(80), share(40), share(19)
    loans = iter(old_loans(repo, clock, redeems + renewals + partials + edits))
    for _ in range(redeems):
        clock.tick()
        loan = next(loans)
        repo.redeem(loan.id, today=TODAY, expected_total=repo.quote_redeem(loan, TODAY).total)
    for _ in range(renewals):
        clock.tick()
        loan = next(loans)
        repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=repo.quote_renew(loan, TODAY, 1).total)
    for _ in range(partials):
        clock.tick()
        loan = next(loans)
        repo.partial_payment(loan.id, today=TODAY, principal_paid=50_000,
                             expected_total=repo.quote_partial(loan, TODAY, 50_000).total)
    for job in repo.open_write_jobs()[:share(20)]:
        clock.tick()
        repo.give_back(job.id)
    for _ in range(edits):
        clock.tick()
        loan = next(loans)
        repo.update_loan(loan.id, {"address": loan.address + ", Yangon"}, "Address finished")
    for i in range(share(40)):
        clock.tick()
        repo.add_loans([NewLoan(TODAY, f"N-{i}-{j}", f"New customer {i}{j}", "Bogyoke Road", 300_000, "Gold chain")
                        for j in range(3)])


def renewed_today(repo: Repo, clock: Clock, n: int) -> None:
    """n receipts waiting for the boss."""
    for loan in old_loans(repo, clock, n):
        clock.tick()
        repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=repo.quote_renew(loan, TODAY, 1).total)


def lost_cases(repo: Repo, n: int) -> None:
    for i in range(n):
        repo.open_lost_case(NewLostCase(f"Customer {i}", "Pyay Road", None, Told(original_amount=455_000), TODAY, None),
                            today=TODAY)


# ------------------------------------------------------------ timing the screens


class Timer:
    """A test shop in a folder of its own, with its windows open off screen."""

    def __init__(self, folder: Path, n: int):
        from PySide6.QtWidgets import QApplication

        self.app = QApplication.instance()
        self.folder, self.n, self.count = folder, n, 0

    def settle(self) -> None:
        for _ in range(3):
            self.app.processEvents()

    def shop(self, height: int = 728):
        from pawnshop import db, security
        from pawnshop.ui.boss_screen import BossScreen
        from pawnshop.ui.main_window import MainWindow
        from pawnshop.ui.store import Store

        self.count += 1
        folder = self.folder / str(self.count)
        clock = Clock()
        repo = Repo(db.connect(folder / "pawnshop.db"), now=clock)
        repo.conn.execute("PRAGMA synchronous = OFF")  # a throwaway database: no waiting for the disk
        repo.set_password(*security.hash_password("1234"), "Timing")
        store = Store(repo, today=lambda: TODAY)
        boss = BossScreen(store)
        window = MainWindow(store, boss, lambda: None, is_sample=False, night_draft=folder / "draft.json")
        window.resize(1366, height)
        window.show()
        self.settle()
        return repo, store, window, boss, clock

    def timed(self, run: Callable[[], object]) -> float:
        """The slower of two tries: run, then lay out and draw what it returns
        (once the screen has finished opening)."""
        self.settle()
        slowest = 0.0
        for _ in range(2):
            start = time.perf_counter()
            widget = run()
            self.settle()
            widget.grab()
            slowest = max(slowest, time.perf_counter() - start)
        return slowest

    def close(self, window, boss) -> None:
        window.night_entry.entries.clear()  # closing would otherwise ask about unsaved loans
        window.hide()
        boss.hide()
        window.deleteLater()
        boss.deleteLater()
        window.store.repo.conn.close()
        self.settle()

    # Each list: (what it is, how to time it).

    def diary(self) -> float:
        repo, store, window, boss, clock = self.shop()
        busy_day(repo, clock, self.n)
        window.tab_bar.setCurrentIndex(4)
        window.history_gate.unlock()
        history = window.history
        seconds = self.timed(lambda: (history.refresh(), window)[1])
        self.close(window, boss)
        return seconds

    def all_days(self) -> float:
        repo, store, window, boss, clock = self.shop()
        busy_day(repo, clock, self.n)
        window.tab_bar.setCurrentIndex(4)
        window.history_gate.unlock()
        history = window.history
        history.scope.buttons[True].click()
        history.search_input.setText("customer")
        seconds = self.timed(lambda: (history.refresh(), window)[1])
        self.close(window, boss)
        return seconds

    def boss_screen(self) -> float:
        repo, store, window, boss, clock = self.shop()
        renewed_today(repo, clock, self.n)
        boss.resize(1920, 1080)
        boss.show()
        seconds = self.timed(lambda: (boss.refresh(), boss)[1])
        self.close(window, boss)
        return seconds

    def counter_strip(self) -> float:
        repo, store, window, boss, clock = self.shop(1000)
        renewed_today(repo, clock, self.n)
        strip = window.counter.strip
        strip.expand()
        seconds = self.timed(lambda: (strip.refresh(), window)[1])
        self.close(window, boss)
        return seconds

    def counter_search(self) -> float:
        repo, store, window, boss, clock = self.shop()
        old_loans(repo, clock, self.n, amount=500_000)
        counter = window.counter
        counter.date_input.set_value(date(2026, 9, 1))
        counter.amount_input.set_value(500_000)
        seconds = self.timed(lambda: (counter.search_button.click(), window)[1])
        self.close(window, boss)
        return seconds

    def counter_search_by_date(self) -> float:
        """The date alone (spec 6.2): every loan from that day, each amount different."""
        repo, store, window, boss, clock = self.shop()
        old_loans(repo, clock, self.n)
        counter = window.counter
        counter.date_input.set_value(date(2026, 9, 1))
        counter.amount_input.setText("")
        seconds = self.timed(lambda: (counter.search_button.click(), window)[1])
        self.close(window, boss)
        return seconds

    def night_entry(self) -> float:
        repo, store, window, boss, clock = self.shop()
        window.tab_bar.setCurrentIndex(1)
        window.night_gate.unlock()
        night = window.night_entry
        night.entries = [NewLoan(TODAY, f"N-{i}", f"Customer {i}", "Bogyoke Road", 300_000, "Gold chain")
                         for i in range(self.n - 1)]
        night._refresh_list()

        def add_one():  # the date is the app's: today (the clock says 8:00 AM)
            night.name_input.setText("U Mya")
            night.address_input.setText("Pyay Road")
            night.amount_input.set_value(200_000)
            night.description_input.setText("Gold ring")
            night.add()
            return window

        seconds = self.timed(add_one)
        self.close(window, boss)
        return seconds

    def reports_payments(self) -> float:
        repo, store, window, boss, clock = self.shop()
        for loan in old_loans(repo, clock, self.n):
            clock.tick()
            repo.redeem(loan.id, today=TODAY, expected_total=repo.quote_redeem(loan, TODAY).total)
        window.tab_bar.setCurrentIndex(2)
        window.reports.show_figures()  # the payments table, as the boss sees it
        seconds = self.timed(lambda: (window.reports.refresh(), window)[1])
        self.close(window, boss)
        return seconds

    def reports_forfeit(self) -> float:
        repo, store, window, boss, clock = self.shop()
        old_loans(repo, clock, self.n, day=date(2025, 8, 1))
        window.tab_bar.setCurrentIndex(2)
        seconds = self.timed(lambda: (window.reports.refresh(), window)[1])
        self.close(window, boss)
        return seconds

    def admin_forfeit(self) -> float:
        repo, store, window, boss, clock = self.shop()
        old_loans(repo, clock, self.n, day=date(2025, 8, 1))
        window.tab_bar.setCurrentIndex(3)
        window.admin_gate.unlock()
        admin = window.admin
        admin.show_section("forfeit")
        seconds = self.timed(lambda: (admin.forfeit.refresh(), window)[1])
        self.close(window, boss)
        return seconds

    def change_log(self) -> float:
        repo, store, window, boss, clock = self.shop()
        for loan in old_loans(repo, clock, self.n):
            clock.tick()
            repo.update_loan(loan.id, {"address": loan.address + ", Yangon"}, "Address finished")
        window.tab_bar.setCurrentIndex(3)
        window.admin_gate.unlock()
        admin = window.admin
        admin.show_section("log")

        def every_page():
            admin.change_log.refresh()
            while admin.change_log.more_button.isVisible():
                admin.change_log.show_more()
            return window

        seconds = self.timed(every_page)
        self.close(window, boss)
        return seconds

    def lost_receipts(self) -> float:
        repo, store, window, boss, clock = self.shop()
        lost_cases(repo, self.n)
        window.tab_bar.setCurrentIndex(5)
        lost = window.lost
        lost.show_list()
        lost.list_tabs.buttons["open"].click()
        seconds = self.timed(lambda: (lost._fill_list(), window)[1])
        self.close(window, boss)
        return seconds

    def lost_find(self) -> float:
        repo, store, window, boss, clock = self.shop()
        old_loans(repo, clock, self.n)  # every one a "Gold ring"
        window.tab_bar.setCurrentIndex(5)
        lost = window.lost
        lost.show_find()
        lost.find_form.item_input.setText("gold ring")
        seconds = self.timed(lambda: (lost._update_find_matches(), window)[1])
        self.close(window, boss)
        return seconds

    def collect_when_busy(self) -> float:
        repo, store, window, boss, clock = self.shop()
        busy_day(repo, clock, self.n)
        old_loans(repo, clock, self.n, day=date(2025, 8, 1), prefix="F")
        lost_cases(repo, self.n)
        boss.resize(1920, 1080)
        boss.show()

        def collected():  # what the other screens do after a payment at the Counter
            store.loans_changed.emit()
            store.jobs_changed.emit()
            store.lost_changed.emit()
            return window

        seconds = self.timed(collected)
        self.close(window, boss)
        return seconds


LISTS = [
    ("History diary, a day with 300 events", Timer.diary),
    ("History, All days search", Timer.all_days),
    ("Boss screen, 300 receipts to write", Timer.boss_screen),
    ("Counter, 300 receipts for the boss", Timer.counter_strip),
    ("Counter, 300 loans with the same first line", Timer.counter_search),
    ("Counter, 300 loans from one day, by the date alone", Timer.counter_search_by_date),
    ("Night entry, adding an entry to 300", Timer.night_entry),
    ("Reports, 300 payments", Timer.reports_payments),
    ("Reports, 300 loans past the 1-year date", Timer.reports_forfeit),
    ("Admin, Forfeit items (300)", Timer.admin_forfeit),
    ("Admin, change log (300 changes)", Timer.change_log),
    ("Lost receipts, 300 open cases", Timer.lost_receipts),
    ("Lost receipts, 300 loans match the search", Timer.lost_find),
    ("Counter, one payment while every list is busy", Timer.collect_when_busy),
]


def time_lists(n: int = N, report: Callable[[str, float], None] | None = None) -> list[tuple[str, float]]:
    """Time each list with n items; `report` is told each one as it is done."""
    _app()
    folder = Path(tempfile.mkdtemp(prefix="pawnshop-timing-"))
    try:
        timer = Timer(folder, n)
        results = []
        for name, run in LISTS:
            seconds = run(timer)
            results.append((name, seconds))
            if report:
                report(name, seconds)
        return results
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def time_intro(frames_per_second: int = 60, size: tuple[int, int] | None = None) -> tuple[float, float]:
    """Paint every frame of the start-up intro (as the app does, `frames_per_second`) and
    return how many frames a second its busiest quarter of a second managed, and when that was."""
    from PySide6.QtGui import QImage, QPainter

    from pawnshop.ui.intro import FINISH, Scene
    from pawnshop.ui.main_window import MIN_HEIGHT, MIN_WIDTH

    _app()
    w, h = size or (MIN_WIDTH, MIN_HEIGHT)
    scene = Scene()
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)

    def paint(t: float) -> float:
        start = time.perf_counter()
        painter = QPainter(image)
        scene.paint(painter, w, h, t)
        painter.end()
        return time.perf_counter() - start

    paint(0)  # the first frame, which the app shows while it opens, makes what is kept
    frames = [(i / frames_per_second, paint(i / frames_per_second)) for i in range(int(FINISH * frames_per_second) + 1)]
    span = max(1, frames_per_second // 4)
    busiest = max(range(len(frames) - span + 1), key=lambda i: sum(s for _, s in frames[i:i + span]))
    seconds = sum(s for _, s in frames[busiest:busiest + span]) / span
    return 1 / seconds, frames[busiest + span // 2][0]


def _app():
    from pawnshop import app as app_module
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance()
    if app is None:
        app = QApplication(sys.argv[:1])
        app_module.apply_style(app)
        app_module.setup_keyboard(app)
    return app


def _off_screen() -> None:
    """Draw off screen, so no windows pop up, if this Qt has the plugin for it."""
    from PySide6.QtCore import QLibraryInfo

    platforms = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)) / "platforms"
    if any(platforms.glob("*offscreen*")):
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def main() -> int:
    _off_screen()
    # Nothing here uses the shop's data folder; if anything asked for it, it gets a temporary one.
    os.environ["PAWNSHOP_DATA_DIR"] = tempfile.mkdtemp(prefix="pawnshop-timing-data-")
    print(f"Timing every list with {N} items (about a minute)...\n")

    def report(name: str, seconds: float) -> None:
        flag = "   SLOW" if seconds > SLOW else ""
        print(f"  {seconds:5.2f} s   {name}{flag}", flush=True)

    results = time_lists(N, report)
    fps, at = time_intro()
    print(f"  {fps:5.0f} fps {INTRO_NAME} ({at:.1f} s){'   SLOW' if fps < INTRO_FPS else ''}", flush=True)
    shutil.rmtree(os.environ["PAWNSHOP_DATA_DIR"], ignore_errors=True)
    slow = [name for name, seconds in results if seconds > SLOW] + ([INTRO_NAME] if fps < INTRO_FPS else [])
    print()
    if slow:
        print(f"{len(slow)} line(s) marked SLOW. Please send a photo of this screen.")
    else:
        print(f"Every list took less than {SLOW:.0f} second, and the intro kept {INTRO_FPS} frames a second.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
