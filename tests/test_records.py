# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""History's Table view (spec 6.8): every loan and payment, filtered and sorted by the
database and read a page at a time, so it stays quick with millions of rows."""
from datetime import date, datetime, timedelta

import pytest
from openpyxl import load_workbook
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPalette, QTextLayout
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog, QVBoxLayout, QWidget

from helpers import PASSWORD, TODAY, old_proof
from pawnshop import db, export
from pawnshop import records as r
from pawnshop.records import Filters, RecordList, Sort
from pawnshop.repo import ItemType, Loan, NewLoan, NewLostCase, Repo, Status, Told, TxType, transaction_from_row
from pawnshop.ui import records as records_screen
from pawnshop.ui import strings as s
from pawnshop.ui.fast_table import ELLIPSIS, FastTable, Row, Text, cut_points

LOANS, PAYMENTS = RecordList.LOANS, RecordList.PAYMENTS
HISTORY = 4  # the tab
NAMES = ("U Mya", "Daw Hla Hla", "ဒေါ်ခင်မာ", "Ko Zaw Lin", "u mya")


@pytest.fixture
def repo(tmp_path):
    conn = db.connect(tmp_path / "pawnshop.db")
    yield Repo(conn, now=lambda: datetime(2026, 10, 21, 10, 0))
    conn.close()


def fill(repo, n=60):
    """n loans over 12 days, with the same names, dates and amounts again and again (so
    every order has ties). Every third is redeemed, every fourth renewed, two forfeited."""
    repo.conn.execute("PRAGMA synchronous = OFF")  # a test database: no waiting for the disk at each save
    loans = repo.add_loans([
        NewLoan(date(2026, 9, 1) + timedelta(days=i % 12), f"B-{i:03d}", NAMES[i % len(NAMES)],
                f"No. {i % 7}, Pyay Road", (100 + i % 5 * 50) * 1000, "Gold ring")
        for i in range(n)
    ])
    for i, loan in enumerate(loans):
        if i % 3 == 0:
            repo.redeem(loan.id, today=TODAY, expected_total=repo.quote_redeem(loan, TODAY).total)
        elif i % 4 == 0:
            repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=repo.quote_renew(loan, TODAY, 1).total)
    old = repo.add_loans([
        NewLoan(date(2025, 9, 1), "F-1", "U Tun Tun", "Thaketa", 200_000, "Gold chain"),
        NewLoan(date(2025, 9, 2), "F-2", "Daw Mya", "Thaketa", 300_000, "Gold chain"),
    ])
    repo.forfeit_loans([loan.id for loan in old], today=TODAY)
    return loans


def everything(repo, which):
    if which is LOANS:
        return repo.all_loans()
    return [transaction_from_row(row) for row in repo.conn.execute("SELECT * FROM transactions")]


def read_all(repo, which, filters, sort, limit=7):
    """Every row, a page at a time, as the table reads them."""
    found, after = [], None
    for _ in range(10_000):  # a fixed number of pages: broken paging fails, it can't run forever
        rows = r.page(repo, which, filters, sort, after, limit)
        found += [row.record.id for row in rows]
        if len(rows) < limit:
            return found
        after = rows[-1].after
    pytest.fail("paging never reached the end of the list")


# ============================================================== the rules


@pytest.mark.parametrize("which", list(RecordList))
def test_every_order_reads_page_by_page_with_nothing_missed_or_twice(repo, which):
    fill(repo)
    records = everything(repo, which)
    for index, column in enumerate(r.COLUMNS[which]):
        for descending in (False, True):
            expected = sorted(records, key=lambda rec: (*column.value(rec), rec.id), reverse=descending)
            assert read_all(repo, which, Filters(), Sort(index, descending)) == [rec.id for rec in expected], column.key


def test_the_filters_dates_status_type_and_name_or_code(repo):
    fill(repo)
    sept = Filters(date(2026, 9, 3), date(2026, 9, 4))
    assert {loan.pawn_date for loan in map(repo.get_loan, read_all(repo, LOANS, sept, r.NEWEST_FIRST))} == {
        date(2026, 9, 3), date(2026, 9, 4),
    }
    active = read_all(repo, LOANS, Filters(choice=Status.ACTIVE), r.NEWEST_FIRST)
    assert all(repo.get_loan(i).status is Status.ACTIVE for i in active) and len(active) == 40
    assert len(read_all(repo, PAYMENTS, Filters(choice=TxType.REDEEM), r.NEWEST_FIRST)) == 20
    today = Filters(TODAY, TODAY)  # payments by their business day
    assert len(read_all(repo, PAYMENTS, today, r.NEWEST_FIRST)) == 20 + 10 + 2  # redeemed, renewed, forfeited
    # Part of the name or code, whatever the capitals; Burmese too.
    assert len(read_all(repo, LOANS, Filters(text="MYA"), r.NEWEST_FIRST)) == 24 + 1  # U Mya, u mya, Daw Mya
    assert len(read_all(repo, LOANS, Filters(text="ခင်မာ"), r.NEWEST_FIRST)) == 12
    assert len(read_all(repo, LOANS, Filters(text="b-00"), r.NEWEST_FIRST)) == 10
    assert read_all(repo, LOANS, Filters(text="100%"), r.NEWEST_FIRST) == []  # % is a letter, not "anything"


def test_payments_are_found_by_the_name_then_and_now(repo):
    [loan] = repo.add_loans([NewLoan(date(2026, 9, 10), "B-19", "Ko Aung", "Pyay Road", 455_000, "Gold ring")])
    repo.update_loan(loan.id, {"customer_name": "Ko Win"}, "Spelling")  # corrected in Admin later
    by_then = read_all(repo, PAYMENTS, Filters(text="Aung"), r.NEWEST_FIRST)
    by_now = read_all(repo, PAYMENTS, Filters(text="Win"), r.NEWEST_FIRST)
    assert by_then == by_now != []
    assert r.page(repo, PAYMENTS, Filters(), r.NEWEST_FIRST)[0].record.snapshot.customer_name == "Ko Aung"


def test_counts_for_each_status_and_type_with_the_other_filters(repo):
    fill(repo)
    assert r.counts(repo, LOANS, Filters()).by_choice() == {Status.ACTIVE: 40, Status.DONE: 20, Status.FORFEITED: 2}
    payments = r.counts(repo, PAYMENTS, Filters(choice=TxType.RENEW))  # the type chosen does not matter
    assert payments.by_choice() == {
        TxType.PAWN: 62, TxType.RENEW: 10, TxType.PARTIAL: 0, TxType.REDEEM: 20, TxType.FORFEIT: 2,
        TxType.ADD_MONEY: 0,
    }
    assert payments.total() == 94 and payments.total(TxType.RENEW) == 10
    assert r.counts(repo, LOANS, Filters(text="F-")).by_choice()[Status.FORFEITED] == 2


def plan(repo, sql, params):
    return [row[3] for row in repo.conn.execute(f"EXPLAIN QUERY PLAN {sql}", params)]


def whole_table_read(steps, which):
    """A step that reads the whole table itself, rather than an index of it."""
    tables = ("loans",) if which is LOANS else ("transactions", "t", "s")
    return [step for step in steps if step.startswith("SCAN ") and step.split()[1] in tables and "INDEX" not in step]


@pytest.mark.parametrize("which", list(RecordList))
def test_every_order_and_filter_reads_an_index_never_the_whole_table(repo, which):
    """What keeps a page quick with millions of rows. Read in order, no order sorts the
    rows: they come from the column's index. Found first, the matches come from an
    index too (a search from the name index). Every count reads one index alone."""
    fill(repo)
    choice = Status.ACTIVE if which is LOANS else TxType.REDEEM
    month = (date(2026, 9, 1), date(2026, 9, 30))
    small = ItemType.SMALL_BOX
    filters = [Filters(), Filters(*month), Filters(choice=choice), Filters(text="mya"),
               Filters(*month, choice=choice, text="mya"), Filters(item_type=small),
               Filters(*month, item_type=small), Filters(choice=choice, item_type=small),
               Filters(*month, choice=choice, text="mya", item_type=small)]
    for column in range(len(r.COLUMNS[which])):
        for descending in (False, True):
            sort = Sort(column, descending)
            for f in filters:
                for ordered in (True, False) if f != Filters() else (True,):  # everything: always in order
                    first = r.page(repo, which, f, sort, limit=2, ordered=ordered)
                    for after in (None, *(row.after for row in first[-1:])):
                        steps = plan(repo, *r.page_query(which, f, sort, after, 200, ordered))
                        assert not whole_table_read(steps, which), (f, sort, ordered, steps)
                        if ordered:
                            assert not any("TEMP B-TREE FOR ORDER BY" in step for step in steps), (f, sort, steps)
    for f in filters:
        steps = plan(repo, *r.counts_query(which, f))
        assert any("COVERING INDEX" in step for step in steps) and not whole_table_read(steps, which), (f, steps)


@pytest.mark.parametrize("which", list(RecordList))
def test_a_search_reads_one_index_alone_whatever_else_is_chosen(repo, which):
    """Left to itself, SQLite takes the index of the status or item type and fetches each
    of those rows to test the name: 30 s with 4 million payments instead of a few."""
    fill(repo)
    choice = Status.ACTIVE if which is LOANS else TxType.REDEEM
    names = "idx_loans_name" if which is LOANS else "idx_transactions_name"
    days = "idx_loans_day_item_type" if which is LOANS else "idx_transactions_day_item_type"
    month = (date(2026, 9, 1), date(2026, 9, 30))
    small = ItemType.SMALL_BOX
    for extra in ({}, {"choice": choice}, {"item_type": small}, {"choice": choice, "item_type": small}):
        for dates, index in (((), names), (month, days)):
            f = Filters(*dates, text="mya", **extra)
            read_first = " ".join(plan(repo, *r.page_query(which, f, r.NEWEST_FIRST, None, 200, False)))
            counted = " ".join(plan(repo, *r.counts_query(which, f)))
            assert f"COVERING INDEX {index}" in read_first, (f, read_first)
            assert f"COVERING INDEX {index}" in counted, (f, counted)
            # What the search finds doesn't depend on the way it is read.
            found = {row.record.id for row in r.page(repo, which, f, r.NEWEST_FIRST, ordered=False)}
            assert found == {row.record.id for row in r.page(repo, which, f, r.NEWEST_FIRST, ordered=True)}


# ------------------------------------------------- item codes (spec 6.8)


def numbered_loans(repo):
    """Item numbers across three years, whose letters aren't in alphabetical order, and
    codes not in that form. Added out of order, so the ids don't give the answer away."""
    def add(code, day):
        repo.add_loans([NewLoan(day, code, f"Customer {code}", "Road", 100_000, "Ring")])

    add("W-1", date(2026, 3, 1))
    add("W-2", date(2026, 1, 15))
    repo.set_next_item_number(2026, 10, "From the paper book")
    add("W-10", date(2026, 1, 2))
    repo.set_next_item_number(2026, 100, "From the paper book")
    add("W-100", date(2026, 1, 1))
    add("W-12A", date(2026, 2, 1))
    add("BOX 3", date(2026, 2, 2))
    repo.set_next_item_number(2025, 3, "From the paper book")
    add("B-3", date(2025, 5, 1))
    repo.set_next_item_number(2025, 20, "From the paper book")
    add("B-20", date(2025, 2, 1))
    repo.set_next_item_number(2024, 7, "From the paper book")
    add("Z-7", date(2024, 12, 31))
    add("OLD-5", date(2024, 1, 1))


CODES_IN_ORDER = ["Z-7", "B-3", "B-20", "W-1", "W-2", "W-10", "W-100", "BOX 3", "OLD-5", "W-12A"]
CODE_COLUMN = {LOANS: 1, RecordList.PAYMENTS: 3}


def codes_of(rows):
    return [row.record.item_code if isinstance(row.record, Loan) else row.record.snapshot.item_code for row in rows]


@pytest.mark.parametrize("which", list(RecordList))
@pytest.mark.parametrize("ordered", [True, False])
def test_item_codes_sort_by_pawn_year_then_number_never_the_letter(repo, which, ordered):
    numbered_loans(repo)
    rows = r.page(repo, which, Filters(), Sort(CODE_COLUMN[which], False), ordered=ordered)
    assert codes_of(rows) == CODES_IN_ORDER
    # A second click turns all of it round.
    rows = r.page(repo, which, Filters(), Sort(CODE_COLUMN[which], True), ordered=ordered)
    assert codes_of(rows) == CODES_IN_ORDER[::-1]


@pytest.mark.parametrize("which", list(RecordList))
@pytest.mark.parametrize("descending", [False, True])
def test_paging_through_item_codes_loses_and_repeats_nothing(repo, which, descending):
    numbered_loans(repo)
    # The same year and number under another letter, and with leading zeros: ties.
    repo.add_loans([
        NewLoan(date(2026, 4, 1), "B-10", "Same number", "Road", 100_000, "Ring"),
        NewLoan(date(2026, 4, 2), "C-010", "Same number", "Road", 100_000, "Ring"),
    ])
    sort = Sort(CODE_COLUMN[which], descending)
    everything = r.page(repo, which, Filters(), sort)
    for limit in (1, 2, 3):
        pages, after = [], None
        for _ in range(len(everything) + 1):  # a fixed number of pages: broken paging fails, it can't run forever
            rows = r.page(repo, which, Filters(), sort, after, limit=limit)
            pages += rows
            if len(rows) < limit:
                break
            after = rows[-1].after
        else:
            pytest.fail("paging never reached the end of the list")
        assert [row.record.id for row in pages] == [row.record.id for row in everything]
    assert len(everything) == 12


def test_a_payment_sorts_by_the_pawn_year_of_its_loan_not_its_own_day(repo):
    """B-3, pawned in December 2025, renewed in 2026: still with 2025's numbers, before W-1."""
    repo.set_next_item_number(2025, 3, "From the paper book")
    [old] = repo.add_loans([NewLoan(date(2025, 12, 20), "B-3", "U Mya", "Road", 100_000, "Ring")])
    repo.add_loans([NewLoan(date(2026, 1, 2), "W-1", "U Hla", "Road", 100_000, "Ring")])
    later = date(2026, 3, 1)
    repo.renew(old.id, today=later, months_paid=1, expected_total=repo.quote_renew(old, later, 1).total)
    rows = r.page(repo, PAYMENTS, Filters(), Sort(CODE_COLUMN[PAYMENTS], False))
    assert [(t.record.snapshot.item_code, t.record.type) for t in rows] == [
        ("B-3", TxType.PAWN), ("B-3", TxType.RENEW), ("W-1", TxType.PAWN),
    ]


def test_item_codes_sort_within_a_filter_too(repo):
    numbered_loans(repo)
    rows = r.page(repo, LOANS, Filters(date(2026, 1, 1), date(2026, 12, 31)), Sort(1, False))
    assert codes_of(rows) == ["W-1", "W-2", "W-10", "W-100", "BOX 3", "W-12A"]
    rows = r.page(repo, LOANS, Filters(text="W-1"), Sort(1, False), ordered=False)
    assert codes_of(rows) == ["W-1", "W-10", "W-100", "W-12A"]


def test_the_item_code_order_is_the_same_in_python_and_in_the_database(repo):
    """The next page starts from the Python value: if they differed, rows would be lost."""
    day = date(2026, 10, 21)
    sql = db.item_code_order_sql("code", "day")
    codes = [
        "W-1", "W-10", "W-007", "W-0", "W-", "w-5", "WW-5", "W-5A", "W-1-2", " W-1", "-5", "5", "W-١٢", "ဒေါ်-1", "",
        "A-" + "9" * 30, "Z-" + "0" * 30 + "5",
    ]
    for code in codes:
        [(value,)] = repo.conn.execute(f"SELECT {sql} FROM (SELECT ? AS code, ? AS day)", (code, day.isoformat()))
        assert value == db.item_code_order(code, day), code


def test_new_form_means_one_capital_a_dash_and_only_digits():
    day = date(2026, 10, 21)
    for code in ("W-1", "B-0014", "Z-999999"):
        assert db.item_code_order(code, day).startswith("02026"), code
    for code in ("W-12A", "WW-5", "w-5", "W-", "BOX 3", "W-1-2", "ဒေါ်-1"):
        assert db.item_code_order(code, day) == f"1{code}", code
    # Leading zeros don't change the number.
    assert db.item_code_order("W-007", day) == db.item_code_order("B-7", day)


@pytest.mark.parametrize("which", list(RecordList))
def test_sorting_by_item_code_reads_its_own_index(repo, which):
    numbered_loans(repo)
    index = "idx_loans_code_order" if which is LOANS else "idx_transactions_code_order"
    first = r.page(repo, which, Filters(), Sort(CODE_COLUMN[which], False), limit=2)
    for after in (None, first[-1].after):
        steps = plan(repo, *r.page_query(which, Filters(), Sort(CODE_COLUMN[which], False), after, 200, True))
        assert any(index in step for step in steps), steps
        assert not any("TEMP B-TREE" in step for step in steps), steps


def test_the_table_on_screen_sorts_item_codes_by_number(shop):
    numbered_loans(shop.repo)
    view = open_table(shop)
    view.sort_by(1)
    shop.settle()
    assert [row[1].split(" · ")[0] for row in view.model.cells] == CODES_IN_ORDER
    assert view.summary.text() == "10 loans · sorted by Item code, lowest year and number first"  # not "A to Z"
    view.sort_by(1)
    shop.settle()
    assert view.summary.text() == "10 loans · sorted by Item code, highest year and number first"


def test_finding_a_code_still_has_its_plain_index(repo):
    steps = plan(repo, "SELECT id FROM loans WHERE item_code = ?", ("W-1",))
    assert any("idx_loans_code " in f"{step} " for step in steps), steps


def test_how_a_list_is_read_depends_on_how_many_rows_match(repo):
    fill(repo, 1000)  # about 1,000 loans and 1,700 payments
    newest = r.NEWEST_FIRST
    assert r.in_order(repo, LOANS, Filters(), newest, 1002)  # everything: in its order
    assert not r.in_order(repo, LOANS, Filters(choice=Status.FORFEITED), Sort(2, False), 2)  # two: found first
    assert r.in_order(repo, LOANS, Filters(choice=Status.FORFEITED), Sort(7, False), 2)  # sorted by status: together
    assert r.in_order(repo, LOANS, Filters(date(2026, 9, 1), date(2026, 9, 1)), newest, 84)  # sorted by the date
    assert not r.in_order(repo, LOANS, Filters(text="ခင်မာ"), newest, 200)  # a search finding few: the name index
    assert not r.in_order(repo, LOANS, Filters(text="a"), newest, 1000)  # so in a list this short, every search
    assert r.in_order(repo, LOANS, Filters(text="a"), newest, 1500)  # but not once matches² > WALK_SEARCH × rows


def test_the_database_keeps_the_authorship_and_the_table_indexes(repo):
    assert repo.authorship() == {"author": "Thant Thu Aung (Teddy)", "created_year": "2026"}
    indexes = {row[0] for row in repo.conn.execute("SELECT name FROM sqlite_master WHERE type = 'index'")}
    assert {"idx_loans_name", "idx_transactions_name", "idx_transactions_lent"} <= indexes
    for key in ("author", "created_year"):
        with pytest.raises(Exception):
            repo.set_setting(key, "Someone else")


# ============================================================== on screen


def open_table(shop):
    history = shop.open_tab(HISTORY)
    history.view_switch.buttons[True].click()
    shop.settle()
    return history.records


def test_history_has_a_diary_and_a_table_and_never_changes_a_record(shop):
    fill(shop.repo, 30)
    history = shop.open_tab(HISTORY)
    assert [b.text() for b in history.view_switch.buttons.values()] == ["Diary", "Table"]
    before = shop.repo.conn.total_changes
    view = open_table(shop)
    assert history.pages.currentWidget() is view and view.view_switch.current() is True
    assert view.lists.current() is LOANS
    assert view.model.headerData(0, Qt.Orientation.Horizontal) == "Pawn date  ↓"  # newest first
    assert view.summary.text() == "32 loans · sorted by Pawn date, newest first"
    assert [b.text() for b in view.choices.buttons.values()] == ["All (32)", "Active (20)", "Done (10)", "အပေါင်ဆုံး (2)"]
    view.lists.buttons[PAYMENTS].click()
    assert view.summary.text() == "49 payments · sorted by Date, newest first"
    assert view.model.data(view.model.index(0, 1)) in (s.REDEEM_WORD, s.RENEW_WORD, "Forfeit")
    view.view_switch.buttons[False].click()  # back to the diary
    assert history.pages.currentIndex() == 0 and history.view_switch.current() is False
    assert shop.repo.conn.total_changes == before


def test_the_table_reads_a_page_at_a_time_never_all_at_once(shop):
    fill(shop.repo, 450)
    shop.window.history.show_table(True)  # straight to the table: this day's diary would be long
    view = shop.open_tab(HISTORY).records
    model = view.model
    assert view.total() == 452
    assert model.rowCount() == r.PAGE and model.canFetchMore()  # only the first 200 read
    model.fetchMore()
    assert model.rowCount() == 2 * r.PAGE
    model.fetchMore()
    assert model.rowCount() == 452 and not model.canFetchMore()
    ids = [row.record.id for row in model.rows]
    assert len(set(ids)) == 452  # none twice
    view.table.scrollToBottom()  # scrolling down is what asks for more
    shop.settle()


def test_a_heading_click_sorts_and_a_second_click_turns_it_round(shop):
    fill(shop.repo, 30)
    view = open_table(shop)
    view.table.horizontalHeader().sectionClicked.emit(2)  # Customer
    assert view.sort == Sort(2, False)
    assert view.summary.text() == "32 loans · sorted by Customer, A to Z"
    names = [row.record.customer_name for row in view.model.rows]
    assert names == sorted(names)
    view.table.horizontalHeader().sectionClicked.emit(2)
    assert view.sort == Sort(2, True) and view.model.headerData(2, Qt.Orientation.Horizontal) == "Customer  ↓"
    view.table.horizontalHeader().sectionClicked.emit(5)  # Original: the largest first
    assert view.sort == Sort(5, True) and view.summary.text().endswith("Original, largest first")


def test_the_filters_on_screen(shop):
    fill(shop.repo, 30)
    view = open_table(shop)
    view.choices.buttons[Status.FORFEITED].click()
    assert view.total() == 2 and {row.record.item_code for row in view.model.rows} == {"F-1", "F-2"}
    view.choices.buttons[None].click()
    view.start_input.set_value(date(2026, 9, 1))
    view.end_input.set_value(date(2026, 9, 2))
    view.end_input.picked.emit()
    assert view.total() == 6
    view.search_input.setText("ခင်မာ")
    assert view.search_timer.isActive()  # waits until typing pauses
    view.search_timer.timeout.emit()
    assert view.total() == 1 and view.model.rows[0].record.customer_name == "ဒေါ်ခင်မာ"
    view.search_input.setText("zzz")
    view.search_timer.timeout.emit()
    assert view.total() == 0 and view.empty.isVisible() and view.empty.text() == "No loans match."
    view.search_input.setText("ခင်မာ")
    view.search_timer.timeout.emit()
    view.clear_dates_button.click()
    assert view.total() == 6 and view.table.isVisible()  # every ဒေါ်ခင်မာ
    view.start_input.set_value(date(2026, 10, 1))
    view.end_input.set_value(date(2026, 9, 1))
    view.refresh()
    assert view.summary.text() == "The From date is after the To date."


def test_double_click_opens_the_loans_history_and_back_returns_to_the_table(shop):
    fill(shop.repo, 30)
    history = shop.open_tab(HISTORY)
    view = open_table(shop)
    view.lists.buttons[PAYMENTS].click()
    first = view.model.rows[0].record
    view.table.doubleClicked.emit(view.model.index(0, 2))
    assert history.pages.currentIndex() == 1 and history.loan_id == first.loan_id
    assert history.back_button.text() == "Back to the table"
    history.back_button.click()
    assert history.pages.currentWidget() is view and view.lists.current() is PAYMENTS


def test_back_from_a_loan_returns_to_the_table_as_it_was(shop):
    """Opened with a real double-click (which also sends "activated", as Enter does) or with
    Enter: Back goes to the table, with its list, filters, order, scroll and chosen row."""
    fill(shop.repo, 120)
    history = shop.open_tab(HISTORY)
    view = open_table(shop)
    view.lists.buttons[PAYMENTS].click()
    view.choices.buttons[TxType.PAWN].click()
    view.start_input.set_value(date(2026, 9, 1))
    view.end_input.set_value(date(2026, 9, 30))
    view.end_input.picked.emit()
    view.search_input.setText("u")
    view.search_timer.timeout.emit()
    view.table.horizontalHeader().sectionClicked.emit(2)  # Customer, A to Z
    table, bar = view.table, view.table.verticalScrollBar()
    shop.settle()
    bar.setValue(bar.maximum() // 2)
    shop.settle()

    def as_it_is():
        return view.lists.current(), view.choices.current(), view.filters(), view.sort, view.total(), bar.value()

    before = as_it_is()
    assert bar.value() > 0 and before[4] > 20
    row = table.rowAt(table.viewport().height() // 2)
    opened = view.model.rows[row].record
    signals = []
    table.doubleClicked.connect(lambda _: signals.append("double-clicked"))
    table.activated.connect(lambda _: signals.append("activated"))
    middle = table.visualRect(view.model.index(row, 2)).center()
    QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton, pos=middle)  # a double-click: a click, then ...
    QTest.mouseDClick(table.viewport(), Qt.MouseButton.LeftButton, pos=middle)
    shop.settle()
    assert signals == ["double-clicked", "activated"]  # ... both arrive, one after the other
    assert history.pages.currentIndex() == 1 and history.loan_id == opened.loan_id
    assert history.back_button.text() == "Back to the table"
    history.back_button.click()
    shop.settle()
    assert history.pages.currentWidget() is view and as_it_is() == before
    assert [index.row() for index in table.selectionModel().selectedRows()] == [row]
    assert shop.window.focusWidget() is table

    QTest.keyClick(table, Qt.Key.Key_Down)  # the next row, with the keyboard
    QTest.keyClick(table, Qt.Key.Key_Return)
    shop.settle()
    assert history.loan_id == view.model.rows[row + 1].record.loan_id
    assert history.back_button.text() == "Back to the table"
    QTest.keyClick(history.back_button, Qt.Key.Key_Return)
    shop.settle()
    assert history.pages.currentWidget() is view and as_it_is() == before
    assert [index.row() for index in table.selectionModel().selectedRows()] == [row + 1]


# ------------------------------------------------------------ Burmese, as in the Diary


def ink(image, threshold=150):
    """The box around the dark pixels (the text) in an image."""
    rows = [y for y in range(image.height()) if any(image.pixelColor(x, y).lightness() < threshold for x in range(image.width()))]
    columns = [x for x in range(image.width()) if any(image.pixelColor(x, y).lightness() < threshold for y in rows)]
    return QRect(columns[0], rows[0], columns[-1] - columns[0] + 1, rows[-1] - rows[0] + 1)


def darkness(image):
    """How much ink, against the picture's own background: bold letters have more than regular
    ones of the same size."""
    box, background = ink(image), image.pixelColor(1, 1).lightness()
    return sum(
        max(0, background - image.pixelColor(x, y).lightness())
        for y in range(box.top(), box.bottom() + 1) for x in range(box.left(), box.right() + 1)
    )


def cell_picture(view, row, column):
    """The cell as the table draws it."""
    table = view.table
    return table.viewport().grab(table.visualRect(view.model.index(row, column))).toImage()


def diary_picture(text, role, width, qapp):
    """The same text as the Diary's table draws it, on white as in its card."""
    page = QWidget()
    page.setAutoFillBackground(True)
    palette = page.palette()
    palette.setColor(QPalette.ColorRole.Window, QColor("#FFFFFF"))
    page.setPalette(palette)
    QVBoxLayout(page).addWidget(diary := FastTable([("", width, 0)]))
    diary.set_rows([Row([Text(text, role)])])
    page.resize(width + 60, 200)
    page.show()
    qapp.processEvents()
    row = diary.row_rect(0)
    image = page.grab(QRect(diary.mapTo(page, row.topLeft()), row.size()).adjusted(2, 2, -2, -2)).toImage()
    page.close()
    return image


BURMESE = [
    NewLoan(date(2026, 9, 10), "W-1", "ဦးအောင်ကျော်", "အမှတ် ၁၂၊ ဗိုလ်ချုပ်လမ်း၊ စမ်းချောင်း၊ ရန်ကုန်", 455_000, "Gold necklace"),
    NewLoan(date(2026, 9, 11), "W-2", "ဒေါ်ညှို့ညှို့ကြည်", "အမှတ် ၅၊ မဟာဗန္ဓုလလမ်း၊ ကျောက်တံတား", 300_000, "Gold ring"),
]


def test_the_table_draws_burmese_names_as_the_diary_does(system_fonts, shop, qapp):
    shop.repo.add_loans(BURMESE)
    view = open_table(shop)
    app_font = QApplication.font().families()
    assert QApplication.font("QHeaderView").families() == ["Courier New"]  # what the system gives tables ...
    assert view.table.horizontalHeader().font().families() == app_font  # ... but the headings have the app's
    for row, loan in enumerate(sorted(BURMESE, key=lambda loan: loan.pawn_date, reverse=True)):
        assert view.model.cells[row][2] == loan.customer_name
        drawn, diary = cell_picture(view, row, 2), diary_picture(loan.customer_name, "cellName", 300, qapp)
        assert abs(ink(drawn).width() - ink(diary).width()) <= 1, loan.customer_name  # the same font ...
        assert abs(darkness(drawn) / darkness(diary) - 1) < 0.1, loan.customer_name  # ... as bold (bold is 40% darker)


def test_burmese_marks_above_and_below_fit_in_the_row(system_fonts, shop):
    shop.repo.add_loans(BURMESE)
    view = open_table(shop)
    font = view.delegate.cell_font(view.model.index(0, 2))
    layout = QTextLayout("ဦးကြို့", font)
    layout.beginLayout()
    line = layout.createLine()
    layout.endLayout()
    assert view.row_height >= line.height() + 2 * records_screen.ROW_PAD_Y
    for row in range(2):
        picture = cell_picture(view, row, 2)
        drawn = ink(picture, threshold=200)
        assert drawn.top() >= 2 and drawn.bottom() <= picture.height() - 3  # nothing reaches the row's edges


def test_a_long_burmese_address_is_cut_after_a_whole_syllable(shop):
    shop.repo.add_loans(BURMESE)
    view = open_table(shop)
    for row in range(2):
        index = view.model.index(row, 3)
        address = index.data()
        width = view.table.columnWidth(3) - 2 * records_screen.CELL_PAD_X
        shown = view.delegate.text_in(index, width)
        assert shown.endswith(ELLIPSIS) and len(shown) < len(address)  # too long for its column
        head = shown[:-1]
        assert address.startswith(head) and any(address[:end].rstrip() == head for end in cut_points(address))


def test_excel_has_burmese_in_a_unicode_font_the_shop_laptop_has(repo, tmp_path):
    """An Excel file can't bring a font with it: each cell with Burmese names one (28 Nov 2026)."""
    path = tmp_path / "loans.xlsx"
    export.write_records(path, LOANS, repo.add_loans(BURMESE), filters="Every date", sample=False,
                         now=datetime(2026, 10, 21, 21, 0))
    cells = [cell for row in load_workbook(path).active.iter_rows() for cell in row if isinstance(cell.value, str)]
    burmese = [cell for cell in cells if any("က" <= letter <= "႟" for letter in cell.value)]
    assert len(burmese) == 4  # two names, two addresses
    assert {cell.font.name for cell in burmese} == {export.EXCEL_BURMESE_FONT}
    assert export.EXCEL_BURMESE_FONT not in {cell.font.name for cell in cells if cell not in burmese}
    heading = export.font_for("ဦး", export.BOLD)
    assert (heading.name, heading.b) == (export.EXCEL_BURMESE_FONT, True)  # bold stays bold


def proved_case(repo):
    [loan] = repo.add_loans([NewLoan(date(2026, 9, 10), "B-19", "U Mya", "Pyay Road", 455_000, "Gold ring")])
    case = repo.open_lost_case(NewLostCase("U Mya", "Pyay Road", None, Told(), TODAY + timedelta(days=7), loan.id),
                               today=TODAY)
    old_proof(repo, case.id)  # a case from before: its ID number must never reach Excel
    repo.redeem_without_receipt(case.id, today=TODAY, expected_total=repo.quote_redeem(loan, TODAY).total,
                                proof_checked=True)


def save_as(monkeypatch, path, asked):
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName",
        staticmethod(lambda parent, title, suggested, kind: asked.append(suggested) or (str(path), "")),
    )


def rows_of(path):
    return [[cell.value for cell in row] for row in load_workbook(path).active.iter_rows()]


def test_export_writes_what_the_filters_show_in_that_order_without_id_numbers(shop, tmp_path, monkeypatch):
    fill(shop.repo, 30)
    proved_case(shop.repo)
    view = open_table(shop)
    view.lists.buttons[PAYMENTS].click()
    view.choices.buttons[TxType.REDEEM].click()
    view.table.horizontalHeader().sectionClicked.emit(6)  # Collected, largest first
    path, asked = tmp_path / "redeems.xlsx", []
    save_as(monkeypatch, path, asked)
    view.export_button.click()
    assert asked[0].endswith("pawnshop_payments_2026-10-21.xlsx")
    assert view.notice.title.text() == "Exported to Excel"
    rows = rows_of(path)
    assert rows[0][0] == "Pawn shop payments" and rows[2][0] == "Every date · Redeem"
    heading = rows.index(list(s.XL_PAYMENT_TABLE_COLUMNS))
    body = rows[heading + 1:-2]
    assert [row[2] for row in body] == ["Redeem"] * 11
    collected = [row[14] for row in body]
    assert collected == sorted(collected, reverse=True) == [row.record.total_paid for row in view.model.rows]
    assert rows[-1][0] == s.XL_CREDIT
    assert not any("123456" in str(cell) or "KaMaYa" in str(cell) for row in rows for cell in row)
    book = load_workbook(path)
    assert book.active.freeze_panes == f"A{heading + 2}"
    assert book.active.auto_filter.ref == f"A{heading + 1}:S{heading + 1 + 11}"


def test_more_rows_than_excel_holds_asks_for_a_shorter_date_range(shop, monkeypatch, tmp_path):
    fill(shop.repo, 30)
    view = open_table(shop)
    monkeypatch.setattr(r, "EXPORT_LIMIT", 31)
    asked = []
    save_as(monkeypatch, tmp_path / "exported.xlsx", asked)
    view.export_button.click()
    assert asked == []  # no file asked for
    assert view.notice.title.text() == "Too many rows for Excel"
    assert "32 loans" in view.notice.body.text() and "shorter date range" in view.notice.body.text()
    view.start_input.set_value(date(2026, 9, 5))
    view.end_input.set_value(date(2026, 9, 6))
    view.refresh()
    view.export_button.click()
    assert len(asked) == 1


def test_a_cancelled_export_leaves_no_file(repo, tmp_path):
    fill(repo, 10)
    loan = repo.all_loans()[0]
    path = tmp_path / "loans.xlsx"
    with pytest.raises(export.ExportCancelled):
        export.write_records(path, LOANS, [loan] * 4500, filters="Every date", sample=False,
                             now=datetime(2026, 10, 21, 21, 0), progress=lambda n: n < 4000)
    assert list(tmp_path.iterdir()) == [tmp_path / "pawnshop.db"]
    written = export.write_records(path, LOANS, [loan] * 4500, filters="Every date", sample=True,
                                   now=datetime(2026, 10, 21, 21, 0))
    rows = rows_of(path)
    assert written == 4500 and rows[1][0] == s.XL_SAMPLE and rows[-1][0] == s.XL_CREDIT
