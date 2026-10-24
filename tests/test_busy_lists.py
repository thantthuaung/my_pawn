# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Every list stays quick on a busy day: 300 events, receipts, loans or changes each
show in under half a second (the time to show the list, lay it out and draw it).

Tables are drawn as one widget (fast_table.py); lists of cards make their cards a
batch at a time, the next batch as they are scrolled (widgets.Batches)."""
import time
from datetime import date, datetime, timedelta

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from helpers import TODAY
from pawnshop.history import EventKind
from pawnshop.repo import NewLoan, NewLostCase, Told
from pawnshop.ui.widgets import Batches

N = 300
LIMIT = 0.5  # seconds


class Clock:
    def __init__(self):
        self.now = datetime(2026, 10, 21, 8, 0)

    def __call__(self):
        return self.now

    def tick(self):
        self.now += timedelta(minutes=1)


@pytest.fixture
def busy(shop):
    """The test shop with a clock that moves on, and no waiting for the disk at each save."""
    shop.repo.conn.execute("PRAGMA synchronous = OFF")
    shop.clock = Clock()
    shop.repo.now = shop.clock
    return shop


def old_loans(shop, n, day=date(2026, 9, 1), amount=None, prefix="A"):
    shop.clock.now = datetime.combine(day, datetime.min.time()).replace(hour=20)
    loans = shop.repo.add_loans([
        NewLoan(day, f"{prefix}-{i}", f"Customer {prefix}{i}", f"No. {i}, Pyay Road, Kamayut", amount or (100 + i) * 1000,
                "Gold ring, 1 kyattha")
        for i in range(n)
    ])
    shop.clock.now = datetime(2026, 10, 21, 8, 0)
    return loans


def busy_day(shop):
    """299 events today: 100 redeems, 80 renews, 40 partial payments, 20 receipts given
    back, 19 Admin edits and 40 Night entry saves."""
    repo, clock = shop.repo, shop.clock
    clock.now = datetime(2026, 10, 21, 8, 0)
    loans = old_loans(shop, 240)
    for loan in loans[:100]:
        clock.tick()
        repo.redeem(loan.id, today=TODAY, expected_total=repo.quote_redeem(loan, TODAY).total)
    for loan in loans[100:180]:
        clock.tick()
        repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=repo.quote_renew(loan, TODAY, 1).total)
    for loan in loans[180:220]:
        clock.tick()
        repo.partial_payment(loan.id, today=TODAY, principal_paid=50_000,
                             expected_total=repo.quote_partial(loan, TODAY, 50_000).total)
    for job in repo.open_write_jobs()[:20]:
        clock.tick()
        repo.give_back(job.id)
    for loan in loans[220:239]:
        clock.tick()
        repo.update_loan(loan.id, {"address": loan.address + ", Yangon"}, "Address finished")
    for i in range(40):
        clock.tick()
        repo.add_loans([NewLoan(TODAY, f"N-{i}-{j}", f"New customer {i}{j}", "Bogyoke Road", 300_000, "Gold chain")
                        for j in range(3)])


def renewed_today(shop, n):
    loans = old_loans(shop, n)
    for loan in loans:
        shop.clock.tick()
        shop.repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=shop.repo.quote_renew(loan, TODAY, 1).total)


def shown_in(shop, show, widget):
    """The quicker of two runs: show the list, then lay it out and draw it."""
    best = float("inf")
    for _ in range(2):
        start = time.perf_counter()
        show()
        shop.settle()
        widget.grab()
        best = min(best, time.perf_counter() - start)
    return best


def test_a_day_with_300_events_shows_in_the_diary_in_under_half_a_second(busy):
    busy_day(busy)  # 299, and the test shop's password, set this morning
    history = busy.open_tab(4)
    assert len(history.shown) == N
    kinds = [row.data.kind for row in history.table.rows]
    assert kinds.count(EventKind.NIGHT_ENTRY) == 40 and kinds.count(EventKind.REDEEM) == 100  # one row each
    assert shown_in(busy, history.refresh, busy.window) < LIMIT
    history.search_input.setText("customer A1")  # the search and the type buttons too
    assert shown_in(busy, lambda: history.filters.buttons[EventKind.RENEW].click(), busy.window) < LIMIT
    history.search_input.clear()
    history.filters.buttons[None].click()
    table = history.table
    table.set_current(len(table.rows) - 1)  # the last row is drawn where it should be
    busy.settle()
    assert table.visibleRegion().boundingRect().intersects(table.row_rect(len(table.rows) - 1))


def test_the_counter_with_300_receipts_for_the_boss_and_300_loans_on_one_first_line(busy):
    renewed_today(busy, N)
    busy.window.resize(1366, 1000)  # tall enough for the full strip
    strip = busy.counter.strip
    strip.expand()
    assert shown_in(busy, strip.refresh, busy.window) < LIMIT
    assert len(strip.cards) == Batches.BATCH and strip.batches.left() == N - Batches.BATCH
    busy.settle()
    assert strip.more.text() == f"+{strip.hidden_cards()} more →" and strip.hidden_cards() > N - Batches.BATCH
    strip.scroll.horizontalScrollBar().setValue(strip.scroll.horizontalScrollBar().maximum())  # scrolled to the end
    busy.settle()
    assert len(strip.cards) == 2 * Batches.BATCH  # the next batch

    old_loans(busy, N, day=date(2026, 8, 1), amount=500_000, prefix="S")
    c = busy.counter
    c.date_input.set_value(date(2026, 8, 1))
    c.amount_input.set_value(500_000)
    assert shown_in(busy, c.search_button.click, busy.window) < LIMIT
    assert c.match_count.text().startswith("300 loans") and len(c.result_cards) == Batches.BATCH


def test_the_boss_screen_with_300_receipts(busy):
    renewed_today(busy, N)
    boss = busy.boss
    boss.resize(1920, 1080)
    assert shown_in(busy, boss.refresh, boss) < LIMIT
    assert boss.pill.text() == "300 waiting" and len(boss.cards) == Batches.BATCH


def test_night_entry_with_300_entries_adds_one_quickly(busy):
    night = busy.open_tab(1)
    night.entries = [NewLoan(TODAY, f"N-{i}", f"Customer {i}", "Bogyoke Road", 300_000, "Gold chain") for i in range(N)]
    night._refresh_list()

    def add_one():
        night.date_input.set_value(TODAY)
        night.code_input.setText(f"Z-{len(night.entries)}")
        night.name_input.setText("U Mya")
        night.address_input.setText("Pyay Road")
        night.amount_input.set_value(200_000)
        night.description_input.setText("Gold ring")
        night.add()

    assert shown_in(busy, add_one, busy.window) < LIMIT
    assert len(night.table.rows) == N + 2
    night.table.setFocus()
    busy.settle()
    night.table.set_current(0)
    QTest.keyClick(night.table, Qt.Key.Key_Delete)  # the keyboard's way to the row's ×
    assert len(night.entries) == N + 1 and night.entries[0].item_code == "N-1"


def test_reports_with_300_payments_and_300_loans_past_their_1_year_date(busy):
    loans = old_loans(busy, N)
    for loan in loans:
        busy.clock.tick()
        busy.repo.redeem(loan.id, today=TODAY, expected_total=busy.repo.quote_redeem(loan, TODAY).total)
    old_loans(busy, N, day=date(2025, 8, 1), prefix="F")
    reports = busy.open_tab(2)
    assert shown_in(busy, reports.refresh, busy.window) < LIMIT
    assert len(reports.table.rows) == N + 1  # and the totals
    assert len(reports.past_batches.widgets) == Batches.BATCH and reports.past_batches.left() == N - Batches.BATCH


def test_admin_with_300_items_to_forfeit_and_300_changes(busy):
    loans = old_loans(busy, N, day=date(2025, 8, 1))
    admin = busy.open_tab(3)
    assert shown_in(busy, lambda: admin.show_section("forfeit"), busy.window) < LIMIT
    forfeit = admin.forfeit
    assert len(forfeit.rows) == Batches.BATCH and forfeit.forfeit_button.isVisible()
    assert admin.menu["forfeit"].badge.text() == "300"
    forfeit.rows[-1].setFocus()  # Tab reaching the last row made brings the next batch
    busy.settle()
    assert len(forfeit.rows) == 2 * Batches.BATCH

    for loan in loans:
        busy.clock.tick()
        busy.repo.update_loan(loan.id, {"address": loan.address + ", Yangon"}, "Address finished")
    admin.show_section("log")
    log = admin.change_log

    def every_page():
        log.refresh()
        while log.more_button.isVisible():
            log.show_more()

    assert shown_in(busy, every_page, busy.window) < LIMIT
    assert len(log.table.rows) >= N


def test_lost_receipts_with_300_open_cases(busy):
    for i in range(N):
        busy.repo.open_lost_case(NewLostCase(f"Customer {i}", "Pyay Road", None, Told(original_amount=455_000),
                                             TODAY, None), today=TODAY)
    lost = busy.open_tab(5)
    lost.list_tabs.buttons["open"].click()
    assert shown_in(busy, lost._fill_list, busy.window) < LIMIT
    assert len(lost.cards) == Batches.BATCH
    bar = lost.list_scroll.verticalScrollBar()
    bar.setValue(bar.maximum())  # scrolled down: the next batch
    busy.settle()
    assert len(lost.cards) == 2 * Batches.BATCH
    lost.case_batches.everything()
    assert len(lost.cards) == N and lost.list_tabs.buttons["open"].text() == "Open (300)"


def test_a_payment_at_the_counter_while_every_list_is_busy(busy):
    """What the Counter waits for after Collect: the other screens catching up."""
    busy_day(busy)
    old_loans(busy, N, day=date(2025, 8, 1), prefix="F")
    for i in range(N):
        busy.repo.open_lost_case(NewLostCase(f"Customer {i}", "Pyay Road", None, Told(), TODAY, None), today=TODAY)
    busy.boss.resize(1920, 1080)

    def collected():
        busy.store.loans_changed.emit()
        busy.store.jobs_changed.emit()
        busy.store.lost_changed.emit()

    assert shown_in(busy, collected, busy.window) < LIMIT
