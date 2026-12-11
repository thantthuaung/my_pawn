# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Every list works on a busy day: 300 events, receipts, loans or changes.

Tables are drawn as one widget (fast_table.py); lists of cards make their cards a
batch at a time, the next batch as they are scrolled (widgets.Batches). How fast
each list is, is not tested here (a slow PC must never stop a build):
scripts/time_lists.py prints each list's time."""
from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from helpers import TODAY
from pawnshop.history import EventKind
from pawnshop.repo import NewLoan
from pawnshop.ui.lost_receipts import MATCH_BATCH
from pawnshop.ui.widgets import Batches
from scripts.time_lists import LISTS, Clock, busy_day, lost_cases, old_loans, renewed_today, time_lists

N = 300


@pytest.fixture
def busy(shop):
    """The test shop with a clock that moves on, and no waiting for the disk at each save."""
    shop.repo.conn.execute("PRAGMA synchronous = OFF")
    shop.clock = Clock()
    shop.repo.now = shop.clock
    return shop


def test_a_day_with_300_events_in_the_diary(busy):
    busy_day(busy.repo, busy.clock)  # 299, and the test shop's password, set this morning
    history = busy.open_tab(4)
    assert len(history.shown) == N
    kinds = [row.data.kind for row in history.table.rows]
    assert kinds.count(EventKind.NIGHT_ENTRY) == 40 and kinds.count(EventKind.REDEEM) == 100  # one row each
    history.search_input.setText("customer A1")
    history.filters.buttons[EventKind.RENEW].click()
    assert {row.data.kind for row in history.table.rows} == {EventKind.RENEW}
    history.search_input.clear()
    history.filters.buttons[None].click()
    table = history.table
    table.set_current(len(table.rows) - 1)  # the page scrolls down to the last row
    busy.settle()
    assert table.visibleRegion().boundingRect().intersects(table.row_rect(len(table.rows) - 1))


def test_the_counter_with_300_receipts_for_the_boss_and_300_loans_on_one_first_line(busy):
    renewed_today(busy.repo, busy.clock, N)
    busy.store.jobs_changed.emit()
    busy.window.resize(1366, 1000)  # tall enough for the full strip
    strip = busy.counter.strip
    strip.expand()
    busy.settle()
    assert len(strip.cards) == Batches.BATCH and strip.batches.left() == N - Batches.BATCH
    assert strip.more.text() == f"+{strip.hidden_cards()} more →" and strip.hidden_cards() > N - Batches.BATCH
    strip.scroll.horizontalScrollBar().setValue(strip.scroll.horizontalScrollBar().maximum())  # scrolled to the end
    busy.settle()
    assert len(strip.cards) == 2 * Batches.BATCH  # the next batch

    old_loans(busy.repo, busy.clock, N, day=date(2026, 8, 1), amount=500_000, prefix="S")
    c = busy.counter
    c.date_input.set_value(date(2026, 8, 1))
    c.amount_input.set_value(500_000)
    c.search_button.click()
    assert c.match_count.text().startswith("300 loans") and len(c.result_cards) == Batches.BATCH


def test_the_boss_screen_with_300_receipts(busy):
    renewed_today(busy.repo, busy.clock, N)
    busy.store.jobs_changed.emit()
    assert busy.boss.pill.text() == "300 waiting" and len(busy.boss.cards) == Batches.BATCH


def test_night_entry_with_300_entries(busy):
    night = busy.open_tab(1)
    night.entries = [NewLoan(TODAY, f"N-{i}", f"Customer {i}", "Bogyoke Road", 300_000, "Gold chain") for i in range(N)]
    night._refresh_list()
    assert len(night.table.rows) == N
    night.table.setFocus()
    busy.settle()
    night.table.set_current(0)
    QTest.keyClick(night.table, Qt.Key.Key_Delete)  # only the last line can go
    assert len(night.entries) == N
    QTest.keyClick(night.table, Qt.Key.Key_End)
    QTest.keyClick(night.table, Qt.Key.Key_Delete)  # the keyboard's way to the row's ×
    assert len(night.entries) == N - 1 and night.entries[-1].item_code == f"N-{N - 2}"


def test_reports_with_300_payments_and_300_loans_past_their_1_year_date(busy):
    for loan in old_loans(busy.repo, busy.clock, N):
        busy.clock.tick()
        busy.repo.redeem(loan.id, today=TODAY, expected_total=busy.repo.quote_redeem(loan, TODAY).total)
    old_loans(busy.repo, busy.clock, N, day=date(2025, 8, 1), prefix="F")
    reports = busy.open_tab(2)
    assert len(reports.table.rows) == N + 1  # and the totals
    assert reports.past_batches.widgets == []  # hidden until the boss shows them (11 Dec 2026): not even made
    reports.show_figures()
    busy.settle()
    assert len(reports.past_batches.widgets) == Batches.BATCH and reports.past_batches.left() == N - Batches.BATCH


def test_admin_with_300_items_to_forfeit_and_300_changes(busy):
    loans = old_loans(busy.repo, busy.clock, N, day=date(2025, 8, 1))
    admin = busy.open_tab(3)
    admin.show_section("forfeit")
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
    while log.more_button.isVisible():
        log.show_more()
    assert len(log.table.rows) >= N


def test_lost_receipts_with_300_open_cases(busy):
    lost_cases(busy.repo, N)
    lost = busy.open_tab(5)
    lost.cases_button.click()
    lost.list_tabs.buttons["open"].click()
    busy.settle()
    assert len(lost.cards) == Batches.BATCH
    bar = lost.list_scroll.verticalScrollBar()
    bar.setValue(bar.maximum())  # scrolled down: the next batch
    busy.settle()
    assert len(lost.cards) == 2 * Batches.BATCH
    lost.case_batches.everything()
    assert len(lost.cards) == N and lost.list_tabs.buttons["open"].text() == "Open (300)"


def test_lost_receipts_with_300_loans_matching_the_search(busy):
    old_loans(busy.repo, busy.clock, N)  # every one a "Gold ring"
    lost = busy.open_tab(5)
    lost.find_form.item_input.setText("gold ring")
    lost.search_timer.timeout.emit()
    busy.settle()
    assert lost.match_count.text() == "300 loans match"
    assert len(lost.find_matches.cards) == MATCH_BATCH < Batches.BATCH  # tall cards: fewer at once (30 took 0.5 s)
    bar = lost.find_scroll.verticalScrollBar()
    bar.setValue(bar.maximum())  # scrolled down: the next batch
    busy.settle()
    assert len(lost.find_matches.cards) == 2 * MATCH_BATCH
    lost.find_matches.batches.everything()
    assert len(lost.find_matches.cards) == N


def test_the_timing_command_times_every_list(qapp):
    """scripts/time_lists.py, with a few items so it is quick: every list, a time each."""
    results = time_lists(n=12)
    assert [name for name, _ in results] == [name for name, _ in LISTS]
    assert all(seconds > 0 for _, seconds in results)
