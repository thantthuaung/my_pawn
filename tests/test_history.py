# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The History tab: a day-by-day diary of everything that happened, one loan's
whole story, search, filters and Excel. It only reads, and it shows names and
item codes as they were at the time, whatever Admin changes later."""
from datetime import date, datetime, time
from decimal import Decimal as D

import pytest
from openpyxl import load_workbook
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog, QLineEdit, QPlainTextEdit

from helpers import PASSWORD, TODAY
from pawnshop import backup, db, export
from pawnshop.history import Change, EventKind, Receipt, day_events, filter_events, loan_events, search_all_days
from pawnshop.repo import NewLoan, Repo, Snapshot
from pawnshop.ui import history as history_screen
from pawnshop.ui import strings as s

YESTERDAY = date(2026, 10, 20)
HISTORY = 4  # the tab


class Clock:
    """The repo's clock, moved to each moment something happens."""

    def __init__(self):
        self.now = datetime(2026, 10, 21, 10, 0)

    def at(self, day, hour, minute=0):
        self.now = datetime.combine(day, time(hour, minute))

    def __call__(self):
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def repo(tmp_path, clock):
    conn = db.connect(tmp_path / "pawnshop.db")
    yield Repo(conn, now=clock)
    conn.close()


def loan(day, code, name, address="No. 12, 34th Street", amount=455_000):
    return NewLoan(day, code, name, address, amount, "Gold bangle")


def busy_day(repo, clock):
    """One of everything on TODAY, at these times:
    9:05 given back (yesterday's receipt), 10:00 renew, 11:00 redeem, 14:00 partial,
    15:30 given back, 17:00 forfeit, 18:00 Admin edit, 18:30 rate change, 20:00 Night entry."""
    clock.at(date(2026, 9, 10), 20)
    kyaw, hnin, zaw = repo.add_loans(
        [
            loan(date(2026, 9, 10), "B-14", "U Kyaw Min"),
            loan(date(2026, 9, 10), "C-07", "Daw Hnin Wai", "56 Bogyoke Road"),
            loan(date(2026, 9, 10), "A-22", "Ko Zaw Lin", "7 Mahabandoola Road"),
        ]
    )
    clock.at(date(2025, 10, 1), 20)
    [old] = repo.add_loans([loan(date(2025, 10, 1), "D-01", "U Hla Maung", amount=700_000)])
    clock.at(YESTERDAY, 15)
    yesterdays = repo.renew(zaw.id, today=YESTERDAY, months_paid=1, expected_total=13_500).write_job

    clock.at(TODAY, 9, 5)
    repo.give_back(yesterdays.id)
    clock.at(TODAY, 10)
    renew = repo.renew(kyaw.id, today=TODAY, months_paid=1, expected_total=13_500)
    clock.at(TODAY, 11)
    repo.redeem(zaw.id, today=TODAY, expected_total=repo.quote_redeem(repo.get_loan(zaw.id), TODAY).total)
    clock.at(TODAY, 14)
    quote = repo.quote_partial(repo.get_loan(hnin.id), TODAY, 200_000)
    repo.partial_payment(hnin.id, today=TODAY, principal_paid=200_000, expected_total=quote.total)
    clock.at(TODAY, 15, 30)
    repo.give_back(renew.write_job.id)
    clock.at(TODAY, 17)
    repo.forfeit_loans([old.id], today=TODAY)
    clock.at(TODAY, 18)
    repo.update_loan(kyaw.id, {"address": "No. 14, 34th Street", "description": "Gold bangle, 4 pe"}, "Typed short")
    clock.at(TODAY, 18, 30)
    repo.set_rates(D("3"), D("2.5"), 2_500_000, "New rates from the boss")
    clock.at(TODAY, 20)
    repo.add_loans([loan(TODAY, "B-16", "Ma Phyu Phyu", amount=120_000), loan(TODAY, "B-17", "ဦးအောင်ကျော်", amount=300_000)])
    return kyaw, hnin, zaw, old


# ------------------------------------------------------------ a day


def test_a_day_has_every_kind_of_event_in_time_order(repo, clock):
    kyaw, hnin, zaw, old = busy_day(repo, clock)
    events = day_events(repo, TODAY)
    assert [(e.at.strftime("%H:%M"), e.kind) for e in events] == [
        ("09:05", EventKind.GIVEN_BACK),
        ("10:00", EventKind.RENEW),
        ("11:00", EventKind.REDEEM),
        ("14:00", EventKind.PARTIAL),
        ("15:30", EventKind.GIVEN_BACK),
        ("17:00", EventKind.FORFEIT),
        ("18:00", EventKind.ADMIN),
        ("18:30", EventKind.ADMIN),
        ("20:00", EventKind.NIGHT_ENTRY),
    ]
    back_yesterdays, renew, redeem, partial, back_today, forfeit, edit, rates, night = events

    # Renew: who, the first line, months, exact and rounded interest, the new date, the receipt.
    assert renew.snapshot == Snapshot("U Kyaw Min", "No. 12, 34th Street", "B-14", date(2026, 9, 10), 455_000)
    t = renew.transaction
    assert (t.months_paid, t.interest_exact, t.interest_collected, t.rounding_diff, t.total_paid) == (
        D(1), D("13650"), 13_500, D("-150"), 13_500
    )
    assert t.new_start_date == date(2026, 10, 10)
    assert renew.receipt == Receipt(TODAY, 1)

    assert partial.snapshot.customer_name == "Daw Hnin Wai"
    assert (partial.transaction.principal_paid, partial.transaction.new_amount) == (200_000, 255_000)
    assert partial.receipt == Receipt(TODAY, 2)
    assert redeem.loan_id == zaw.id and redeem.receipt is None
    assert redeem.transaction.principal_paid == 455_000

    # Given back: yesterday's No. 1 this morning, today's No. 1 in the afternoon.
    assert (back_yesterdays.receipt, back_yesterdays.snapshot.item_code) == (Receipt(YESTERDAY, 1), "A-22")
    assert (back_today.receipt, back_today.loan_id) == (Receipt(TODAY, 1), kyaw.id)

    # A forfeit is one event (not also an Admin change), with its reason.
    assert (forfeit.loan_id, forfeit.reason, forfeit.snapshot.item_code) == (old.id, "Past the 1-year date", "D-01")

    # Admin: the fields saved together are one event, with the reason.
    assert edit.changes == (
        Change("address", "No. 12, 34th Street", "No. 14, 34th Street"),
        Change("description", "Gold bangle", "Gold bangle, 4 pe"),
    )
    assert edit.reason == "Typed short"
    assert (rates.snapshot, rates.changes) == (None, (Change("rate_threshold", "2000000", "2500000"),))

    # Night entry: one save, its loans, the count and the total lent.
    assert [p.snapshot.item_code for p in night.loans] == ["B-16", "B-17"]
    assert night.lent == 420_000


def test_payments_count_on_their_day_and_the_rest_on_the_day_they_were_done(repo, clock):
    busy_day(repo, clock)
    yesterday = day_events(repo, YESTERDAY)
    assert [e.kind for e in yesterday] == [EventKind.RENEW]
    pawned_long_ago = day_events(repo, date(2026, 9, 10))
    assert [len(e.loans) for e in pawned_long_ago] == [3]  # one Night entry save of three loans
    assert day_events(repo, date(2026, 10, 22)) == []


def test_separate_saves_are_separate_events(repo, clock):
    clock.at(TODAY, 20)
    repo.add_loans([loan(TODAY, "B-16", "Ma Phyu Phyu")])
    clock.at(TODAY, 21, 15)
    repo.add_loans([loan(TODAY, "B-17", "Daw Su Su"), loan(TODAY, "B-18", "Ko Ko")])
    assert [len(e.loans) for e in day_events(repo, TODAY)] == [1, 2]


def test_a_receipt_closed_by_a_redeem_was_not_given_back(repo, clock):
    [kyaw] = repo.add_loans([loan(date(2026, 9, 10), "B-14", "U Kyaw Min")])
    repo.renew(kyaw.id, today=TODAY, months_paid=1, expected_total=13_500)
    clock.at(TODAY, 11)
    repo.redeem(kyaw.id, today=TODAY, expected_total=repo.quote_redeem(repo.get_loan(kyaw.id), TODAY).total)
    assert EventKind.GIVEN_BACK not in [e.kind for e in day_events(repo, TODAY)]


# ------------------------------------------------- as it was at the time


def test_later_admin_edits_do_not_change_the_past(repo, clock):
    kyaw, *_ = busy_day(repo, clock)
    clock.at(TODAY, 21)
    repo.update_loan(kyaw.id, {"customer_name": "U Kyaw Min Oo", "item_code": "K-99"}, "Wrong name and box")
    events = day_events(repo, TODAY)
    renew = next(e for e in events if e.kind is EventKind.RENEW)
    assert (renew.snapshot.customer_name, renew.snapshot.item_code) == ("U Kyaw Min", "B-14")
    assert renew.snapshot.address == "No. 12, 34th Street"  # from before the 18:00 edit
    edit_at_six = next(e for e in events if e.kind is EventKind.ADMIN and e.reason == "Typed short")
    assert (edit_at_six.snapshot.customer_name, edit_at_six.snapshot.address) == ("U Kyaw Min", "No. 14, 34th Street")
    edit_at_nine = events[-1]
    assert edit_at_nine.snapshot.customer_name == "U Kyaw Min Oo"
    assert [e.what for e in edit_at_nine.changes] == ["customer_name", "item_code"]


def test_a_loans_whole_history_across_days(repo, clock):
    kyaw, *_ = busy_day(repo, clock)
    events = loan_events(repo, kyaw.id)
    assert [(e.at.date(), e.kind) for e in events] == [
        (date(2026, 9, 10), EventKind.PAWN),
        (TODAY, EventKind.RENEW),
        (TODAY, EventKind.GIVEN_BACK),
        (TODAY, EventKind.ADMIN),
    ]
    assert events[0].lent == 455_000
    assert all(e.loan_id == kyaw.id for e in events)


# ---------------------------------------------------- search and filter


def test_search_by_name_or_item_code_and_filter_by_type(repo, clock):
    busy_day(repo, clock)
    events = day_events(repo, TODAY)
    assert [e.kind for e in filter_events(events, EventKind.GIVEN_BACK, "")] == [EventKind.GIVEN_BACK] * 2
    assert [e.kind for e in filter_events(events, None, "kyaw min")] == [
        EventKind.RENEW, EventKind.GIVEN_BACK, EventKind.ADMIN,
    ]
    assert [e.kind for e in filter_events(events, None, "c-07")] == [EventKind.PARTIAL]
    assert [e.kind for e in filter_events(events, None, "b-16")] == [EventKind.NIGHT_ENTRY]  # one of its loans
    assert [e.kind for e in filter_events(events, None, "ဦးအောင်ကျော်")] == [EventKind.NIGHT_ENTRY]
    assert filter_events(events, EventKind.REDEEM, "kyaw") == []
    assert len(filter_events(events, None, "  ")) == len(events)


# ------------------------------------------------------------ All days


def at(event):
    return event.at.strftime("%Y-%m-%d %H:%M")


def test_all_days_finds_a_name_or_code_on_every_day_newest_first(repo, clock):
    busy_day(repo, clock)
    events, more = search_all_days(repo, "kyaw min")
    assert not more
    assert [(at(e), e.kind) for e in events] == [
        ("2026-10-21 18:00", EventKind.ADMIN),
        ("2026-10-21 15:30", EventKind.GIVEN_BACK),
        ("2026-10-21 10:00", EventKind.RENEW),
        ("2026-09-10 20:00", EventKind.NIGHT_ENTRY),  # the save it was in, with its other loans
    ]
    assert [(at(e), e.kind) for e in search_all_days(repo, "a-22")[0]] == [
        ("2026-10-21 11:00", EventKind.REDEEM),
        ("2026-10-21 09:05", EventKind.GIVEN_BACK),
        ("2026-10-20 15:00", EventKind.RENEW),
        ("2026-09-10 20:00", EventKind.NIGHT_ENTRY),
    ]
    assert search_all_days(repo, "  ") == ([], False)
    assert search_all_days(repo, "nobody") == ([], False)


def test_all_days_finds_names_and_codes_as_they_were_then(repo, clock):
    kyaw, *_ = busy_day(repo, clock)
    clock.at(TODAY, 21)
    repo.update_loan(kyaw.id, {"customer_name": "U Kyaw Min Oo", "item_code": "K-99"}, "Wrong name and box")
    assert [(at(e), e.kind) for e in search_all_days(repo, "K-99")[0]] == [("2026-10-21 21:00", EventKind.ADMIN)]
    assert [e.kind for e in search_all_days(repo, "B-14")[0]] == [
        EventKind.ADMIN, EventKind.GIVEN_BACK, EventKind.RENEW, EventKind.NIGHT_ENTRY,
    ]


def test_all_days_keeps_the_newest_when_there_are_too_many(repo, clock):
    busy_day(repo, clock)
    events, more = search_all_days(repo, "a", limit=3)
    assert more and len(events) == 3
    assert events == search_all_days(repo, "a")[0][:3]


# ------------------------------------------------------------ Excel


def test_excel_has_the_whole_day(repo, clock, tmp_path):
    busy_day(repo, clock)
    path = tmp_path / "history.xlsx"
    export.write_history(path, TODAY, day_events(repo, TODAY), sample=True, now=datetime(2026, 10, 21, 21, 30))
    sheet = load_workbook(path)["History"]
    rows = [[cell.value for cell in row] for row in sheet.iter_rows()]
    assert rows[0][0] == "Pawn shop history · Wednesday, 21 October 2026"
    assert rows[1][0] == s.XL_SAMPLE
    heading = rows.index(list(s.XL_HISTORY_COLUMNS))
    body = rows[heading + 1:-2]
    assert rows[-2:] == [[None] * len(rows[-1]), [s.XL_CREDIT] + [None] * (len(rows[-1]) - 1)]  # the credit, last
    assert [row[1] for row in body] == [
        "Given back", "Renew", "Redeem", "Partial payment", "Given back", "Forfeit", "Admin change",
        "Admin change", "Night entry", "  Pawned", "  Pawned",
    ]
    renew = dict(zip(s.XL_HISTORY_COLUMNS, body[1]))
    assert renew["Time"] == datetime(2026, 10, 21, 10, 0)
    assert (renew["Customer"], renew["Item code"], renew["First line amount"]) == ("U Kyaw Min", "B-14 · Normal", 455_000)
    assert renew["First line date"] == datetime(2026, 9, 10)
    assert (renew["Months"], renew["Exact interest"], renew["Interest"], renew["Rounding"]) == (1, 13650, 13500, -150)
    assert (renew["Total collected"], renew["New date on the receipt"], renew["Receipt No."]) == (
        13500, datetime(2026, 10, 10), 1
    )
    night = dict(zip(s.XL_HISTORY_COLUMNS, body[8]))
    assert (night["Customer"], night["Lent"]) == ("2 loans", 420_000)
    assert [row[2] for row in body[9:]] == ["Ma Phyu Phyu", "ဦးအောင်ကျော်"]
    cells = list(sheet.iter_rows())[heading + 1 + 9:heading + 1 + 11]
    english, burmese = (row[2].font.name for row in cells)
    assert english != burmese == export.EXCEL_BURMESE_FONT  # Burmese in a Unicode font the shop laptop has
    edit = dict(zip(s.XL_HISTORY_COLUMNS, body[6]))
    assert edit["Details"] == (
        "Address: No. 12, 34th Street → No. 14, 34th Street; "
        "Description and weight: Gold bangle → Gold bangle, 4 pe · Reason: Typed short"
    )
    assert body[7][2] == "Settings"


# ------------------------------------------------------------ the screen


def table_rows(table):
    """The rows of a History table (each row's event is its data)."""
    return table.rows


def click_row(table, index):
    QTest.mouseClick(table, Qt.MouseButton.LeftButton, pos=table.row_rect(index).center())


def open_history(shop):
    return shop.open_tab(HISTORY)


def shop_day(shop):
    """A renewal and a redeem today, and a Night entry save tonight. (Setting the
    test shop's password at 10:00 is an Admin change today too.)"""
    clock = Clock()
    shop.repo.now = clock
    clock.at(date(2026, 9, 10), 20)
    kyaw, zaw = shop.repo.add_loans([loan(date(2026, 9, 10), "B-14", "U Kyaw Min"), loan(date(2026, 9, 10), "A-22", "Ko Zaw Lin")])
    clock.at(TODAY, 10, 30)
    shop.repo.renew(kyaw.id, today=TODAY, months_paid=1, expected_total=13_500)
    clock.at(TODAY, 11)
    shop.repo.redeem(zaw.id, today=TODAY, expected_total=shop.repo.quote_redeem(zaw, TODAY).total)
    clock.at(TODAY, 20)
    shop.repo.add_loans([loan(TODAY, "B-16", "Ma Phyu Phyu", amount=120_000)])
    shop.store.loans_changed.emit()
    return kyaw, zaw, clock


def test_history_is_a_tab_behind_the_password(shop):
    assert shop.window.tab_bar.tabText(HISTORY) == "History"
    shop.window.tab_bar.setCurrentIndex(HISTORY)
    shop.settle()
    gate = shop.window.history_gate
    assert not gate.is_unlocked() and gate.lock_page.isVisible()
    assert open_history(shop) is shop.window.history
    assert gate.is_unlocked()
    shop.window.tab_bar.setCurrentIndex(0)  # leaving locks it again
    assert not gate.is_unlocked()


def test_ctrl_5_opens_history(shop):
    shop.window.activateWindow()
    shop.settle()
    QTest.keyClick(shop.window, Qt.Key.Key_5, Qt.KeyboardModifier.ControlModifier)
    assert shop.window.tab_bar.currentIndex() == HISTORY


def test_the_day_shows_every_event_and_a_row_opens_the_loans_history(shop):
    kyaw, zaw, _ = shop_day(shop)
    history = open_history(shop)
    rows = table_rows(history.table)
    assert [row.data.kind for row in rows] == [EventKind.ADMIN, EventKind.RENEW, EventKind.REDEEM, EventKind.NIGHT_ENTRY]
    assert history.day_title.text() == "Everything today"
    assert history.filters.buttons[None].text() == "All (4)"
    assert "Password changed\nReason: Set for the test" in history.table.texts(0)
    assert not rows[0].clickable  # not about a loan
    renew_texts = history.table.texts(1)
    assert "10:30 AM" in renew_texts and "U Kyaw Min" in renew_texts and "တိုးရှင်း" in renew_texts
    assert "B-14 · ပုံမှန် · first line 10 Sep 2026 · 455,000" in renew_texts
    assert "1 month · interest 13,650 → 13,500 (rounding −150)\nNew date 10 Oct 2026 · receipt No. 1 to the boss" in renew_texts
    assert "13,500" in renew_texts

    click_row(history.table, 1)
    shop.settle()
    assert history.pages.currentIndex() == 1
    assert history.loan_title.text() == "U Kyaw Min · B-14 · ပုံမှန်"
    assert [row.data.kind for row in table_rows(history.loan_table)] == [EventKind.PAWN, EventKind.RENEW]
    assert history.back_button.text() == "Back to 21 Oct 2026"
    history.back_button.click()
    assert history.pages.currentIndex() == 0


def test_a_night_entry_save_links_to_each_loan(shop):
    shop_day(shop)
    history = open_history(shop)
    table = history.table
    night = len(table.rows) - 1
    assert not table.rows[night].clickable  # several loans: each has its own link
    what = next(text for text in table.texts(night) if "Saved 1 loan" in text)
    assert "Ma Phyu Phyu · B-16" in what
    [loan_id] = [l.id for l in shop.repo.all_loans() if l.item_code == "B-16"]
    QTest.mouseClick(table, Qt.MouseButton.LeftButton, pos=table.link_rect(night, str(loan_id)).center())
    shop.settle()
    assert history.loan_title.text() == "Ma Phyu Phyu · B-16 · ပုံမှန်"
    assert history.back_button.text() == "Back to 21 Oct 2026"
    history.back_button.click()
    shop.settle()
    assert history.pages.currentIndex() == 0 and table.current() == night  # the save it came from


def test_back_from_a_loan_returns_to_the_diary_as_it_was(shop):
    """A row clicked twice (the second click lands on the loan's page), with a search and a
    filter on: Back goes to the same day, search and filter, with the row chosen."""
    shop_day(shop)
    history = open_history(shop)
    history.filters.buttons[EventKind.RENEW].click()
    QTest.keyClicks(history.search_input, "kyaw")
    table = history.table
    assert [row.data.kind for row in table_rows(table)] == [EventKind.RENEW]
    QTest.mouseDClick(table, Qt.MouseButton.LeftButton, pos=table.row_rect(0).center())
    click_row(table, 0)
    shop.settle()
    assert history.pages.currentIndex() == 1 and history.back_button.text() == "Back to 21 Oct 2026"
    history.back_button.click()
    shop.settle()
    assert history.pages.currentIndex() == 0 and history.day == TODAY and not history.all_days
    assert history.filters.current() is EventKind.RENEW and history.search_input.text() == "kyaw"
    assert shop.window.focusWidget() is table and table.current() == 0
    shop.store.loans_changed.emit()  # saved elsewhere while a loan shows: the diary is read again
    click_row(table, 0)
    shop.store.loans_changed.emit()
    shop.settle()
    history.back_button.click()
    assert shop.window.focusWidget() is history.search_input  # its rows are new: the search box instead


def test_search_and_filter_on_the_screen(shop):
    shop_day(shop)
    history = open_history(shop)
    QTest.keyClicks(history.search_input, "zaw")
    assert [row.data.kind for row in table_rows(history.table)] == [EventKind.REDEEM]
    history.search_input.clear()
    history.filters.buttons[EventKind.RENEW].click()
    assert [row.data.kind for row in table_rows(history.table)] == [EventKind.RENEW]
    QTest.keyClicks(history.search_input, "nobody")
    assert table_rows(history.table) == [] and history.empty.isVisible()
    assert history.empty.text() == "Nothing on this day matches."


def test_another_day_and_new_events_straight_away(shop):
    kyaw, zaw, clock = shop_day(shop)
    history = open_history(shop)
    history.set_day(date(2026, 9, 10))
    assert history.day_title.text() == "Everything on 10 Sep 2026"
    assert [len(row.data.loans) for row in table_rows(history.table)] == [2]
    history.set_day(TODAY)
    clock.at(TODAY, 21)
    shop.store.give_back(shop.repo.open_write_jobs()[0].id)
    assert table_rows(history.table)[-1].data.kind is EventKind.GIVEN_BACK


def test_nothing_on_the_history_screen_can_change_a_record(shop):
    """Read-only: the only box is the search, and using every part writes nothing."""
    kyaw, *_ = shop_day(shop)
    history = open_history(shop)
    boxes = [box for box in history.findChildren(QLineEdit) if box.isVisibleTo(history)]
    assert boxes == [history.search_input]
    assert history.findChildren(QPlainTextEdit) == []
    before = shop.repo.conn.total_changes
    for kind in [*history.filters.buttons, None]:
        history.filters.buttons[kind].click()
    QTest.keyClicks(history.search_input, "kyaw")
    click_row(history.table, 0)
    history.back_button.click()
    history.set_day(YESTERDAY)
    history.refresh()
    assert shop.repo.conn.total_changes == before


def test_export_the_day_to_excel(shop, tmp_path, monkeypatch):
    shop_day(shop)
    history = open_history(shop)
    history.filters.buttons[EventKind.RENEW].click()  # the file has the whole day all the same
    path = tmp_path / "day.xlsx"
    asked = []
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName",
        staticmethod(lambda parent, title, suggested, kind: asked.append(suggested) or (str(path), "")),
    )
    history.export_button.click()
    assert asked[0].endswith("pawnshop_history_2026-10-21.xlsx")
    rows = [[cell.value for cell in row] for row in load_workbook(path)["History"].iter_rows()]
    assert [row[1] for row in rows if row[1] in ("Renew", "Redeem", "Night entry")] == ["Renew", "Redeem", "Night entry"]
    assert history.notice.isVisible() and history.notice.title.text() == "Exported to Excel"
    assert shop.repo.get_setting("export_folder") == str(tmp_path)


def search_every_day(history, text):
    history.scope.buttons[True].click()
    QTest.keyClicks(history.search_input, text)
    assert history.search_timer.isActive()  # waits until typing pauses
    history.search_timer.timeout.emit()


def test_all_days_on_the_screen_has_dates_newest_first(shop):
    kyaw, zaw, clock = shop_day(shop)
    history = open_history(shop)
    history.scope.buttons[True].click()
    assert history.date_text.text() == "Every day" and history.day_title.text() == "Search every day"
    assert history.empty.text() == "Type a name or item code to search every day."
    assert not history.export_button.isEnabled()
    search_every_day(history, "kyaw")
    rows = table_rows(history.search_table)
    assert [row.data.kind for row in rows] == [EventKind.RENEW, EventKind.NIGHT_ENTRY]
    assert "21 Oct 2026 · 10:30 AM" in history.search_table.texts(0)
    assert "10 Sep 2026 · 8:00 PM" in history.search_table.texts(1)
    assert history.search_table.isVisible() and not history.table.isVisible()
    assert history.filters.buttons[None].text() == "All (2)" and history.export_button.isEnabled()

    click_row(history.search_table, 0)  # a row opens the loan, as on one day
    shop.settle()
    assert history.loan_title.text() == "U Kyaw Min · B-14 · ပုံမှန်"
    assert history.back_button.text() == "Back to the search"
    history.back_button.click()
    assert history.all_days and len(table_rows(history.search_table)) == 2
    assert history.search_input.text() == "kyaw"  # the search as it was, with its row chosen
    assert shop.window.focusWidget() is history.search_table and history.search_table.current() == 0

    history.set_day(TODAY)  # Change date: that one day again
    assert not history.all_days and history.scope.current() is False
    assert history.table.isVisible() and not history.search_table.isVisible()


def test_all_days_says_when_it_shows_only_the_newest(shop, monkeypatch):
    shop_day(shop)
    real = history_screen.search_all_days
    monkeypatch.setattr(history_screen, "search_all_days", lambda repo, text: real(repo, text, limit=1))
    history = open_history(shop)
    search_every_day(history, "B-1")
    assert len(table_rows(history.search_table)) == 1
    assert history.more_note.isVisible()
    assert history.more_note.text() == "Showing the newest 200. Type more of the name or item code to find fewer."


def test_all_days_never_changes_a_record_and_exports_what_it_found(shop, tmp_path, monkeypatch):
    shop_day(shop)
    history = open_history(shop)
    before = shop.repo.conn.total_changes
    search_every_day(history, "zaw")
    history.filters.buttons[EventKind.REDEEM].click()
    assert shop.repo.conn.total_changes == before
    path = tmp_path / "found.xlsx"
    asked = []
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName",
        staticmethod(lambda parent, title, suggested, kind: asked.append(suggested) or (str(path), "")),
    )
    history.export_button.click()
    assert asked[0].endswith("pawnshop_history_all_days_2026-10-21.xlsx")
    sheet = load_workbook(path)["History"]
    assert sheet["A1"].value == "Pawn shop history · every day · “zaw”"
    rows = [row for row in sheet.iter_rows() if row[1].value in ("Redeem", "Night entry")]
    assert [row[1].value for row in rows] == ["Redeem", "Night entry"]  # all it found, newest first
    assert rows[0][0].value == datetime(2026, 10, 21, 11, 0) and rows[0][0].number_format == "d mmm yyyy h:mm AM/PM"


def test_keyboard_opens_a_row(shop):
    shop_day(shop)
    shop.window.activateWindow()
    shop.settle()
    QTest.keyClick(shop.window, Qt.Key.Key_5, Qt.KeyboardModifier.ControlModifier)
    shop.settle()
    QTest.keyClicks(shop.window.focusWidget(), PASSWORD)
    QTest.keyClick(shop.window.focusWidget(), Qt.Key.Key_Return)
    shop.settle()
    history = shop.window.history
    table = history.table
    for _ in range(40):  # Tab to the table
        if shop.window.focusWidget() is table:
            break
        QTest.keyClick(shop.window.focusWidget(), Qt.Key.Key_Tab)
        shop.settle()
    assert shop.window.focusWidget() is table
    assert table.current() == 1  # the first row that opens something: the renewal (not the password change)
    QTest.keyClick(table, Qt.Key.Key_Down)  # the redeem
    QTest.keyClick(table, Qt.Key.Key_Down)  # the Night entry save: its link
    QTest.keyClick(table, Qt.Key.Key_Up)
    QTest.keyClick(table, Qt.Key.Key_Up)
    assert table.current() == 1
    QTest.keyClick(table, Qt.Key.Key_Return)
    shop.settle()
    assert history.pages.currentIndex() == 1 and history.loan_title.text() == "U Kyaw Min · B-14 · ပုံမှန်"
    assert shop.window.focusWidget() is history.back_button
    QTest.keyClick(history.back_button, Qt.Key.Key_Return)
    shop.settle()
    assert shop.window.focusWidget() is table and table.current() == 1  # back on the row it came from
    QTest.keyClick(table, Qt.Key.Key_Down)
    QTest.keyClick(table, Qt.Key.Key_Down)  # the Night entry save: Enter opens its loan
    assert table.current() == len(table.rows) - 1
    QTest.keyClick(table, Qt.Key.Key_Return)
    shop.settle()
    assert history.loan_title.text() == "Ma Phyu Phyu · B-16 · ပုံမှန်"


def test_a_restore_without_the_open_loan_goes_back_to_the_day(shop, tmp_path):
    before = tmp_path / "before.db"
    backup.copy_database(shop.repo.conn, before)  # no loans yet
    kyaw, *_ = shop_day(shop)
    history = open_history(shop)
    history.open_loan(kyaw.id)
    shop.store.restore(before, "Back to the morning")
    history.refresh()
    assert history.pages.currentIndex() == 0 and history.loan_id is None
