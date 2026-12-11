# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Item numbers and item types (spec 3.11): the yearly letters, the running numbers that
never skip or repeat, Admin's settings, the new-year message, and the type shown with
the code everywhere. (Night entry's own screen: test_night_entry.py.)"""
import sqlite3
from datetime import date, datetime

import pytest
from openpyxl import load_workbook
from PySide6.QtWidgets import QMessageBox

from helpers import PASSWORD, TODAY, Shop, visible_texts
from pawnshop import app as app_module
from pawnshop import backup, db, export, security
from pawnshop import records as r
from pawnshop.history import day_events, loan_events
from pawnshop.records import Filters, RecordList
from pawnshop.reports import day_report
from pawnshop.repo import (
    InvalidInput,
    ItemCodeInUse,
    ItemNumberNotGiven,
    ItemNumberOutOfOrder,
    ItemSeries,
    ItemType,
    LetterInUse,
    LetterTaken,
    NewLoan,
    NextNumberUsed,
    NoYearLetter,
    Repo,
)
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells
from pawnshop.ui.night_entry import remind_year_letter

ADMIN, NIGHT = 3, 1


@pytest.fixture
def repo(tmp_path):
    conn = db.connect(tmp_path / "pawnshop.db")
    yield Repo(conn, now=lambda: datetime(2026, 10, 21, 10, 0))
    conn.close()


def line(code, day=TODAY, name="Daw Su Su", amount=500_000, item_type=ItemType.NORMAL):
    return NewLoan(day, code, name, "89 Anawrahta Road", amount, "Gold chain", item_type)


# ------------------------------------------------------------ the series


def test_a_new_database_has_the_three_letters(repo):
    assert repo.item_series() == [ItemSeries(2026, "W", 1), ItemSeries(2025, "B", 1), ItemSeries(2024, "Z", 1)]
    assert repo.year_letter(2026) == "W" and repo.year_letter(2027) is None
    assert repo.next_item_code(2026) == "W-1"
    with pytest.raises(NoYearLetter):
        repo.next_item_code(2027)


def test_upgrading_keeps_existing_codes_and_counts_them_as_used(tmp_path):
    """A database from before item numbers: its codes stay, and a code in a letter's series is used."""
    path = tmp_path / "old.db"
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    for step in db.MIGRATIONS[:5]:
        step(conn)
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('schema_version', '5')")
    for code, day in (("B-14", "2026-09-10"), ("W-12", "2026-09-11"), ("W-3", "2026-09-12"), ("W-12A", "2026-09-13")):
        cur = conn.execute(
            "INSERT INTO loans (item_code, pawn_date, original_amount, customer_name, address, description,"
            " current_amount, current_rate, current_start_date, forfeit_from_date, status, created_at, updated_at)"
            " VALUES (?, ?, 100000, 'U Mya', 'Pyay Road', 'Ring', 100000, '3', ?, ?, 'active', ?, ?)",
            (code, day, day, day, day, day),
        )
        conn.execute(
            "INSERT INTO transactions (loan_id, type, business_date, created_at, snap_customer_name, snap_address,"
            " snap_item_code, snap_first_line_date, snap_first_line_amount)"
            " VALUES (?, 'pawn', ?, ?, 'U Mya', 'Pyay Road', ?, ?, 100000)",
            (cur.lastrowid, day, day, code, day),
        )
    conn.close()

    conn = db.connect(path)
    repo = Repo(conn)
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    loans = repo.all_loans()
    assert [loan.item_code for loan in loans] == ["B-14", "W-12", "W-3", "W-12A"]  # unchanged
    assert {loan.item_type for loan in loans} == {ItemType.NORMAL}
    assert repo.transactions_for_loan(loans[0].id)[0].snapshot.item_type is ItemType.NORMAL
    assert repo.next_item_code(2026) == "W-13" and repo.next_item_code(2025) == "B-15"
    assert repo.next_item_code(2024) == "Z-1"
    conn.close()


def test_numbers_must_be_saved_in_order(repo):
    repo.add_loans([line("W-1"), line("W-2")])
    assert repo.next_item_code(2026) == "W-3"
    with pytest.raises(ItemNumberOutOfOrder) as error:
        repo.add_loans([line("W-5")])
    assert (error.value.item_code, error.value.expected) == ("W-5", "W-3")
    with pytest.raises(ItemNumberOutOfOrder):
        repo.add_loans([line("W-3"), line("W-5")])  # all or nothing
    assert repo.next_item_code(2026) == "W-3" and len(repo.all_loans()) == 2


def test_each_year_has_its_own_numbers_from_the_pawn_date(repo):
    repo.add_loans([line("W-1"), line("B-1", day=date(2025, 12, 31)), line("W-2")])
    assert repo.next_item_code(2026) == "W-3" and repo.next_item_code(2025) == "B-2"


def test_a_saved_number_is_never_used_again(repo):
    [loan] = repo.add_loans([line("W-1")])
    repo.redeem(loan.id, today=TODAY, expected_total=repo.quote_redeem(loan, TODAY).total)
    with pytest.raises(ItemCodeInUse):
        repo.add_loans([line("W-1")])
    assert repo.next_item_code(2026) == "W-2"


def test_a_saved_number_stays_used_even_if_its_loan_gets_another_code(repo):
    [loan] = repo.add_loans([line("W-1")])
    repo.update_loan(loan.id, {"item_code": "K-1"}, "Wrong code")
    with pytest.raises(ItemCodeInUse):
        repo.add_loans([line("W-1")])
    assert repo.next_item_code(2026) == "W-2"
    with pytest.raises(NextNumberUsed):
        repo.set_next_item_number(2026, 1, "Oops")
    # ... and another loan can't take it either, though the same loan may go back to it.
    [other] = repo.add_loans([line("W-2", name="U Hla")])
    with pytest.raises(ItemCodeInUse):
        repo.update_loan(other.id, {"item_code": "W-1"}, "Oops")
    assert repo.update_loan(loan.id, {"item_code": "W-1"}, "Put back") == 1


def test_codes_kept_from_before_are_allowed_once(repo):
    """Not numbers of their year, so they don't move the series (a list from before this version)."""
    repo.add_loans([line("C-16")])
    assert repo.next_item_code(2026) == "W-1"
    with pytest.raises(ItemCodeInUse):
        repo.add_loans([line("C-16")])


def test_admin_cant_edit_a_code_to_a_number_not_given_yet(repo):
    [loan] = repo.add_loans([line("W-1")])
    with pytest.raises(ItemNumberNotGiven) as error:
        repo.update_loan(loan.id, {"item_code": "W-900"}, "Oops")
    assert (error.value.item_code, error.value.next_code) == ("W-900", "W-2")
    assert repo.get_loan(loan.id).item_code == "W-1"


# ------------------------------------------------------------ Admin's settings, in the repo


def test_set_a_years_letter_is_logged(repo):
    assert repo.set_year_letter(2027, "x", "Set in Admin") is True
    assert repo.year_letter(2027) == "X" and repo.next_item_code(2027) == "X-1"
    assert repo.set_year_letter(2027, "X", "Set in Admin") is False  # no change, no log
    [entry] = repo.audit_entries()
    assert (entry.what, entry.old_value, entry.new_value, entry.reason, entry.loan_id) == (
        "year_letter", None, "2027: X", "Set in Admin", None,
    )
    assert repo.set_year_letter(2027, "Y", "Typed wrong") is True  # nothing saved with it yet
    assert repo.audit_entries()[0].old_value == "2027: X"
    assert repo.year_letter(2027) == "Y"


@pytest.mark.parametrize("letter", ["", "AB", "1", "-", "ကြ", "é"])
def test_a_years_letter_is_one_letter(repo, letter):
    with pytest.raises(InvalidInput):
        repo.set_year_letter(2027, letter, "Oops")


def test_a_letter_belongs_to_one_year(repo):
    with pytest.raises(LetterTaken) as error:
        repo.set_year_letter(2027, "W", "Oops")
    assert (error.value.letter, error.value.year) == ("W", 2026)


def test_a_used_letter_cant_change(repo):
    repo.add_loans([line("W-1")])
    with pytest.raises(LetterInUse):
        repo.set_year_letter(2026, "Q", "Oops")
    assert repo.year_letter(2026) == "W"


def test_a_new_letter_starts_after_any_codes_it_already_has(repo):
    repo.add_loans([line("Q-7")])  # kept from before
    repo.set_year_letter(2027, "Q", "Set in Admin")
    assert repo.next_item_code(2027) == "Q-8"


def test_set_the_next_number_to_carry_on_from_the_paper_book(repo):
    assert repo.set_next_item_number(2026, 3457, "Set in Admin") is True
    assert repo.next_item_code(2026) == "W-3457"
    assert repo.set_next_item_number(2026, 3457, "Set in Admin") is False
    [entry] = repo.audit_entries()
    assert (entry.what, entry.old_value, entry.new_value, entry.reason) == (
        "next_item_number", "W-1", "W-3457", "Set in Admin",
    )
    repo.add_loans([line("W-3457")])
    assert repo.next_item_code(2026) == "W-3458"


def test_the_next_number_cant_be_one_already_used(repo):
    repo.set_next_item_number(2026, 3457, "Book")
    repo.add_loans([line("W-3457"), line("W-3458")])
    for number in (1, 3457, 3458):
        with pytest.raises(NextNumberUsed) as error:
            repo.set_next_item_number(2026, number, "Oops")
        assert error.value.lowest == "W-3459"
    assert repo.set_next_item_number(2026, 3459, "Same as now") is False
    assert repo.set_next_item_number(2026, 4000, "Fine") is True


def test_the_next_number_can_be_corrected_before_any_is_used(repo):
    repo.set_next_item_number(2026, 34570, "Typed one too many")
    assert repo.set_next_item_number(2026, 3457, "Fixed") is True
    assert repo.next_item_code(2026) == "W-3457"


@pytest.mark.parametrize("number", [0, -1, True, "5"])
def test_the_next_number_is_a_whole_number(repo, number):
    with pytest.raises(InvalidInput):
        repo.set_next_item_number(2026, number, "Oops")


def test_no_letter_no_next_number(repo):
    with pytest.raises(NoYearLetter):
        repo.set_next_item_number(2027, 5, "Oops")


# ------------------------------------------------------------ restore


def test_a_restore_never_takes_the_numbers_backwards(shop, tmp_path):
    """Items numbered since the backup still have their numbers on them."""
    store, repo = shop.store, shop.repo
    repo.add_loans([line("W-1")])
    copy = tmp_path / "older.db"
    backup.copy_database(repo.conn, copy)
    repo.add_loans([line("W-2"), line("W-3")])
    repo.set_year_letter(2027, "X", "New year")
    store.restore(copy, "Testing")
    assert [loan.item_code for loan in repo.all_loans()] == ["W-1"]
    assert repo.next_item_code(2026) == "W-4"  # not W-2
    assert repo.year_letter(2027) == "X"


def test_restoring_a_backup_from_before_item_numbers_keeps_them_too(shop, tmp_path):
    old = tmp_path / "from_v5.db"
    conn = sqlite3.connect(old, isolation_level=None)
    for step in db.MIGRATIONS[:5]:
        step(conn)
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('schema_version', '5')")
    conn.close()
    shop.repo.set_next_item_number(2026, 3457, "Book")
    shop.store.restore(old, "Testing")
    assert shop.repo.next_item_code(2026) == "W-3457"
    assert db.schema_version(shop.repo.conn) == db.SCHEMA_VERSION


# ------------------------------------------------------------ item types


def test_the_boss_changes_a_type_with_a_reason_and_it_is_logged(repo):
    [loan] = repo.add_loans([line("W-1")])
    assert loan.item_type is ItemType.NORMAL
    with pytest.raises(InvalidInput):
        repo.update_loan(loan.id, {"item_type": ItemType.PACKAGE}, "")
    with pytest.raises(InvalidInput):
        repo.update_loan(loan.id, {"item_type": "shoebox"}, "Oops")
    assert repo.update_loan(loan.id, {"item_type": ItemType.PACKAGE}, "It's in a package") == 1
    assert repo.get_loan(loan.id).item_type is ItemType.PACKAGE
    [entry] = repo.audit_entries()
    assert (entry.what, entry.old_value, entry.new_value, entry.reason) == (
        "item_type", "normal", "package", "It's in a package",
    )
    assert log_cells(entry)[1].text == "W-1 · Package · Daw Su Su"
    assert [c.text for c in log_cells(entry)][2:4] == ["Item type", "Normal → Package"]


def test_history_keeps_the_type_as_it_was_then(repo):
    [loan] = repo.add_loans([line("W-1", item_type=ItemType.SMALL_BOX)])
    repo.now = lambda: datetime(2026, 10, 21, 11, 0)
    repo.update_loan(loan.id, {"item_type": ItemType.PACKAGE}, "Moved")
    events = loan_events(repo, loan.id)
    assert events[0].snapshot.item_type is ItemType.SMALL_BOX  # the pawn
    assert events[1].snapshot.item_type is ItemType.PACKAGE  # after the change


def test_search_finds_the_new_codes(repo):
    repo.add_loans([line("W-1"), line("W-2", name="U Hla")])
    repo.set_next_item_number(2026, 1234, "Book")
    repo.add_loans([line("W-1234", name="Ko Aye", item_type=ItemType.SMALL_BOX)])
    assert [loan.customer_name for loan in repo.search_loans("w-1234")] == ["Ko Aye"]
    assert [loan.item_code for loan in repo.search_loans("W-1")] == ["W-1234", "W-1"]
    found = r.page(repo, RecordList.LOANS, Filters(text="w-12"), r.NEWEST_FIRST)
    assert [row.record.item_code for row in found] == ["W-1234"]
    found = r.page(repo, RecordList.PAYMENTS, Filters(text="W-1234"), r.NEWEST_FIRST)
    assert [row.record.snapshot.item_code for row in found] == ["W-1234"]
    assert [e.kind for e in day_events(repo, TODAY)]  # the diary is fine with them


# ------------------------------------------------------------ the Table view's filter


@pytest.fixture
def typed(repo):
    numbers = iter(range(1, 100))
    kinds = [ItemType.NORMAL] * 5 + [ItemType.SMALL_BOX] * 3 + [ItemType.PACKAGE] * 2
    loans = repo.add_loans([line(f"W-{next(numbers)}", item_type=kind, name=f"Customer {i}") for i, kind in enumerate(kinds)])
    repo.redeem(loans[0].id, today=TODAY, expected_total=repo.quote_redeem(loans[0], TODAY).total)
    repo.redeem(loans[5].id, today=TODAY, expected_total=repo.quote_redeem(loans[5], TODAY).total)
    return repo


def test_the_table_counts_and_filters_by_item_type(typed):
    found = r.counts(typed, RecordList.LOANS, Filters())
    assert found.by_item_type() == {ItemType.NORMAL: 5, ItemType.SMALL_BOX: 3, ItemType.PACKAGE: 2}
    assert found.by_item_type(r.Status.DONE) == {ItemType.NORMAL: 1, ItemType.SMALL_BOX: 1, ItemType.PACKAGE: 0}
    assert found.by_choice(ItemType.SMALL_BOX)[r.Status.ACTIVE] == 2
    assert found.total() == 10 and found.total(r.Status.DONE, ItemType.SMALL_BOX) == 1
    rows = r.page(typed, RecordList.LOANS, Filters(item_type=ItemType.PACKAGE), r.NEWEST_FIRST)
    assert {row.record.item_type for row in rows} == {ItemType.PACKAGE} and len(rows) == 2
    rows = r.page(typed, RecordList.LOANS, Filters(item_type=ItemType.SMALL_BOX, choice=r.Status.DONE), r.NEWEST_FIRST)
    assert [row.record.item_code for row in rows] == ["W-6"]


def test_the_payments_list_filters_by_the_type_it_was_then(typed):
    loan = typed.search_loans("W-9")[0]
    typed.update_loan(loan.id, {"item_type": ItemType.NORMAL}, "Moved")
    found = r.counts(typed, RecordList.PAYMENTS, Filters())
    assert found.by_item_type() == {ItemType.NORMAL: 6, ItemType.SMALL_BOX: 4, ItemType.PACKAGE: 2}
    rows = r.page(typed, RecordList.PAYMENTS, Filters(item_type=ItemType.PACKAGE), r.NEWEST_FIRST)
    assert {row.record.snapshot.item_code for row in rows} == {"W-9", "W-10"}


def test_the_filter_works_both_ways_of_reading(typed):
    for which in RecordList:
        for ordered in (True, False):
            rows = r.page(typed, which, Filters(item_type=ItemType.SMALL_BOX), r.NEWEST_FIRST, ordered=ordered)
            assert len(rows) == (3 if which is RecordList.LOANS else 4)
            search = Filters(item_type=ItemType.SMALL_BOX, text="Customer 6")
            rows = r.page(typed, which, search, r.NEWEST_FIRST, ordered=ordered)
            assert len(rows) == 1


def test_the_counts_read_one_index_alone(typed):
    def plan(which, filters):
        sql, params = r.counts_query(which, filters)
        return " ".join(row[3] for row in typed.conn.execute(f"EXPLAIN QUERY PLAN {sql}", params))

    for which in RecordList:
        for filters in (Filters(), Filters(TODAY, TODAY)):
            assert "COVERING INDEX" in plan(which, filters), (which, filters)
    # With a search, the name index holds the item type as well.
    assert "COVERING INDEX idx_loans_name" in plan(RecordList.LOANS, Filters(text="mya"))


def test_a_rare_type_is_found_first_rather_than_walking_the_list(typed):
    filters = Filters(item_type=ItemType.PACKAGE)
    assert not r.in_order(typed, RecordList.LOANS, filters, r.NEWEST_FIRST, 2)  # two of many: found first
    assert r.in_order(typed, RecordList.LOANS, filters, r.NEWEST_FIRST, 1000)  # matches² > WALK_ITEM_TYPE × rows


def test_the_table_view_shows_the_type_with_the_code_but_has_no_type_filter(shop):
    """Removed 14 Nov 2026: the Table needs no Item type buttons; each row still shows its type."""
    shop.repo.add_loans([line("W-1"), line("W-2", name="U Hla", item_type=ItemType.SMALL_BOX)])
    history = shop.open_tab(4)
    history.view_switch.buttons[True].click()
    view = history.records
    shop.settle()
    assert s.ITEM_TYPE not in visible_texts(view) and not hasattr(view, "item_types")
    assert not any(text.startswith(("ပုံမှန် (", "ဘူး (", "ထုပ် (")) for text in visible_texts(view))
    assert [view.model.cells[row][1] for row in range(2)] == ["W-2 · ဘူး", "W-1 · ပုံမှန်"]  # on screen: Burmese
    assert view.total() == 2 and view.filters().item_type is None
    assert [b.text() for b in view.choices.buttons.values()][:2] == ["All (2)", "Active (2)"]
    view.lists.buttons[RecordList.PAYMENTS].click()
    assert {view.model.cells[row][3] for row in range(2)} == {"W-2 · ဘူး", "W-1 · ပုံမှန်"}


# ------------------------------------------------------------ everywhere the code appears


def test_the_counter_shows_the_type_with_the_big_code(shop):
    loan = shop.repo.add_loans([line("W-1", day=date(2026, 9, 10), amount=455_000, item_type=ItemType.SMALL_BOX)])[0]
    shop.find(loan)
    shop.collect()
    assert shop.counter.result_big.text() == "W-1 · ဘူး"


def test_the_boss_screen_and_the_counter_strip_show_the_type(shop):
    [loan] = shop.repo.add_loans([line("W-1", day=date(2026, 9, 10), amount=455_000, item_type=ItemType.PACKAGE)])
    shop.store.renew(loan.id, months_paid=1, expected_total=shop.repo.quote_renew(loan, TODAY, 1).total)
    shop.settle()
    assert "W-1 · ထုပ်" in visible_texts(shop.boss)
    strip = shop.counter.strip
    strip.expand()
    shop.settle()
    assert "Daw Su Su" in visible_texts(strip) and "W-1 · ထုပ်" in visible_texts(strip)  # on two lines (11 Dec 2026)


def test_the_diary_shows_the_type(shop):
    shop.repo.add_loans([line("W-1", item_type=ItemType.SMALL_BOX)])
    history = shop.open_tab(4)
    shop.settle()
    assert any("W-1 · ဘူး" in text for text in visible_texts(history.table))


def test_reports_and_excel_show_the_type(shop, tmp_path):
    [loan] = shop.repo.add_loans([line("W-1", day=date(2026, 9, 10), amount=455_000, item_type=ItemType.SMALL_BOX)])
    shop.store.redeem(loan.id, expected_total=shop.repo.quote_redeem(loan, TODAY).total)
    reports = shop.open_tab(2)
    reports.interest_tile.eye.click()  # the payments are hidden until the boss shows them (spec 6.5)
    reports.ask_password_box.setText(PASSWORD)
    reports.ask_yes_button.click()
    shop.settle()
    assert "W-1 · ဘူး" in visible_texts(reports.table)  # Excel: English, below
    path = tmp_path / "report.xlsx"
    export.write_report(path, day_report(shop.repo, TODAY, TODAY), shop.repo.all_loans(), sample=False, now=datetime(2026, 10, 21, 21, 0))
    book = load_workbook(path)
    counter = [cell.value for row in book["Counter report"].iter_rows() for cell in row]
    assert "W-1 · Small box" in counter
    assert book["All loans"]["A2"].value == "W-1 · Small box"
    diary = tmp_path / "history.xlsx"
    export.write_history(diary, TODAY, day_events(shop.repo, TODAY), sample=False, now=datetime(2026, 10, 21, 21, 0))
    assert "W-1 · Small box" in [cell.value for row in load_workbook(diary).worksheets[0].iter_rows() for cell in row]
    table = tmp_path / "table.xlsx"
    export.write_records(
        table, RecordList.PAYMENTS, r.every_row(shop.repo, RecordList.PAYMENTS, Filters(), r.NEWEST_FIRST),
        filters="Every date", sample=False, now=datetime(2026, 10, 21, 21, 0),
    )
    assert "W-1 · Small box" in [cell.value for row in load_workbook(table).worksheets[0].iter_rows() for cell in row]


def test_admin_shows_and_changes_the_type(shop):
    [loan] = shop.repo.add_loans([line("W-1")])
    admin = shop.open_tab(ADMIN)
    edit = admin.edit
    edit.search.input.setText("w-1")
    edit.search.search()
    shop.settle()
    assert edit.type_row.current() is ItemType.NORMAL
    edit.type_row.buttons[ItemType.SMALL_BOX].click()
    assert edit.changes() == {"item_type": ItemType.SMALL_BOX}
    edit.save_button.click()
    assert edit.error.text() == "Type the reason for this change."
    edit.reason_input.setPlainText("It is a small box")
    edit.save_button.click()
    assert edit.saved.isVisible()
    assert shop.repo.get_loan(loan.id).item_type is ItemType.SMALL_BOX
    assert shop.repo.audit_entries()[0].reason == "It is a small box"
    edit.code_input.setText("W-900")
    edit.reason_input.setPlainText("Oops")
    edit.save_button.click()
    assert edit.error.text() == "W-900 hasn't been given yet. The next number is W-2."


# ------------------------------------------------------------ Admin's Item numbers section


def open_numbers(shop):
    admin = shop.open_tab(ADMIN)
    admin.show_section("numbers")
    shop.settle()
    return admin.numbers


def test_admin_lists_the_letters_and_sets_a_new_one(shop):
    numbers = open_numbers(shop)
    assert [numbers.table.texts(i) for i in range(3)] == [
        ["2026", "W", "W-1"], ["2025", "B", "B-1"], ["2024", "Z", "Z-1"],
    ]
    assert numbers.year_input.text() == "2027"  # the year that needs one next
    numbers.letter_input.setText("x")
    numbers.letter_button.click()
    assert numbers.letter_saved.text() == "Saved. It is in the change log."
    assert shop.repo.year_letter(2027) == "X"
    assert numbers.table.texts(0) == ["2027", "X", "X-1"]
    entry = shop.repo.audit_entries()[0]
    assert [c.text for c in log_cells(entry)][2:] == ["Yearly letter", "– → 2027: X", "Set in Admin"]


@pytest.mark.parametrize(
    "year, letter, text",
    [
        ("2027", "", "Type one letter, A to Z."),
        ("2027", "1", "Type one letter, A to Z."),
        ("", "X", "Type the year, e.g. 2027."),
        ("27", "X", "Type the year, e.g. 2027."),
        ("2027", "W", "W is already the letter for 2026. Each year needs its own."),
    ],
)
def test_admin_says_whats_wrong_with_a_letter(shop, year, letter, text):
    numbers = open_numbers(shop)
    numbers.year_input.setText(year)
    numbers.letter_input.setText(letter)
    numbers.letter_button.click()
    assert numbers.letter_error.text() == text
    assert shop.repo.year_letter(2027) is None


def test_admin_wont_change_a_used_letter(shop):
    shop.repo.add_loans([line("W-1")])
    numbers = open_numbers(shop)
    numbers.year_input.setText("2026")
    numbers.letter_input.setText("Q")
    numbers.letter_button.click()
    assert numbers.letter_error.text() == "W has been used for 2026, so it can't change."


def test_admin_sets_the_next_number_from_the_paper_book(shop):
    numbers = open_numbers(shop)
    assert numbers.next_card.title.text() == "Next number for 2026"
    assert numbers.next_note.text() == "The next item number is W-1."
    numbers.next_input.setText("3457")
    numbers.next_button.click()
    assert numbers.next_saved.text() == "Saved. It is in the change log."
    assert numbers.next_note.text() == "The next item number is W-3457."
    night = shop.open_tab(NIGHT)
    assert night.code_input.text() == "W-3457"  # Night entry follows
    entry = shop.repo.audit_entries()[0]
    assert [c.text for c in log_cells(entry)][2:] == ["Next item number", "W-1 → W-3457", "Set in Admin"]


def test_admin_says_a_number_is_already_used(shop):
    shop.repo.add_loans([line("W-1"), line("W-2", name="U Hla")])
    numbers = open_numbers(shop)
    assert numbers.next_note.text() == "The next item number is W-3. The last one saved is W-2."
    numbers.next_input.setText("2")
    numbers.next_button.click()
    assert numbers.next_error.text() == "W-2 is already used. The next number must be W-3 or higher."
    numbers.next_input.setText("0")
    numbers.next_button.click()
    assert numbers.next_error.text() == "Type the number, e.g. 3457."
    assert shop.repo.next_item_code(2026) == "W-3"


def test_admin_waits_while_tonights_list_has_those_numbers(shop):
    """They may already be written on the items."""
    night = shop.open_tab(NIGHT)
    night.name_input.setText("Daw Su Su")
    night.address_input.setText("Pyay Road")
    night.amount_input.set_value(500_000)
    night.description_input.setText("Ring")
    night.add()
    numbers = open_numbers(shop)
    numbers.next_input.setText("3457")
    numbers.next_button.click()
    text = "Tonight's list has unsaved W numbers, which may already be on the items. Save the list in Night entry first."
    assert numbers.next_error.text() == text
    numbers.year_input.setText("2026")
    numbers.letter_input.setText("Q")
    numbers.letter_button.click()
    assert numbers.letter_error.text() == text
    assert shop.repo.next_item_code(2026) == "W-1" and shop.repo.year_letter(2026) == "W"
    numbers.year_input.setText("2027")  # another year is fine
    numbers.letter_input.setText("X")
    numbers.letter_button.click()
    assert shop.repo.year_letter(2027) == "X"


def test_a_year_with_no_letter_asks_for_it_first(shop):
    shop.set_today(date(2027, 1, 1))
    numbers = open_numbers(shop)
    assert numbers.next_card.title.text() == "Next number for 2027"
    assert numbers.next_note.text() == "Set the letter for 2027 first."
    assert not numbers.next_form.isVisible()
    assert numbers.year_input.text() == "2027"
    numbers.letter_input.setText("X")
    numbers.letter_button.click()
    assert numbers.next_form.isVisible()
    assert numbers.next_note.text() == "The next item number is X-1."


# ------------------------------------------------------------ the new year's message


def boxes(widget):
    return [box for box in widget.findChildren(QMessageBox) if box.isVisible()]


def close_boxes(widget):
    for box in boxes(widget):
        box.close()


def test_remind_only_when_the_year_has_no_letter(shop):
    assert remind_year_letter(shop.window, shop.store) is False
    assert boxes(shop.window) == []
    shop.set_today(date(2027, 1, 1))
    assert remind_year_letter(shop.window, shop.store) is True
    [box] = boxes(shop.window)
    assert box.text() == "Set the letter for 2027 in Admin"
    assert box.standardButtons() == QMessageBox.StandardButton.Ok
    close_boxes(shop.window)
    shop.repo.set_year_letter(2027, "X", "Set in Admin")
    assert remind_year_letter(shop.window, shop.store) is False


def test_opening_night_entry_in_a_new_year_shows_the_message(shop):
    shop.set_today(date(2027, 1, 1))
    night = shop.open_tab(NIGHT)
    shop.settle()
    [box] = boxes(night)
    assert box.text() == "Set the letter for 2027 in Admin"
    close_boxes(night)


def test_opening_night_entry_with_a_letter_shows_nothing(shop):
    night = shop.open_tab(NIGHT)
    shop.settle()
    assert boxes(night) == []


class _Clock:
    now = 100.0

    def __call__(self):
        return self.now


def test_the_app_shows_the_message_after_the_intro(qapp, tmp_path, monkeypatch):
    path = tmp_path / "pawnshop.db"
    conn = db.connect(path)
    repo = Repo(conn)
    repo.set_password(*security.hash_password(PASSWORD), "Set for the test")
    conn.execute("DELETE FROM item_series WHERE year = ?", (date.today().year,))  # this year has no letter
    conn.close()
    startup = app_module.Startup(path, sample=False, clock=_Clock())
    try:
        end = datetime.now().timestamp() + 10
        while startup.window is None:
            assert datetime.now().timestamp() < end, "timed out"
            qapp.processEvents()
        window = startup.window
        assert boxes(window) == []  # not over the intro
        startup.intro.skip()
        qapp.processEvents()
        [box] = boxes(window)
        assert box.text() == f"Set the letter for {date.today().year} in Admin"
        close_boxes(window)
    finally:
        startup.intro.finish()
        if startup.window:
            startup.window.close()
            startup.boss.close()
        if startup.conn:
            startup.conn.close()
        qapp.processEvents()


# ------------------------------------------------------------ the sample


def test_the_sample_uses_the_new_numbers(tmp_path):
    from scripts import seed_sample_data as seed_script

    conn = db.connect(tmp_path / "sample.db")
    repo = Repo(conn)
    repo.mark_as_sample()
    seed_script.seed(repo, TODAY)
    loans = repo.all_loans()
    this_year = sorted(int(loan.item_code[2:]) for loan in loans if loan.item_code.startswith("W-"))
    assert this_year == list(range(1, len(this_year) + 1))  # no gaps, no repeats
    last_year = sorted(int(loan.item_code[2:]) for loan in loans if loan.item_code.startswith("B-"))
    assert last_year == list(range(1, len(last_year) + 1))
    assert len(this_year) + len(last_year) == len(loans)
    assert {loan.item_type for loan in loans} == set(ItemType)
    assert repo.next_item_code(2026) == f"W-{len(this_year) + 1}"
    conn.close()


def test_a_sample_made_in_a_later_year_still_works(tmp_path):
    from scripts import seed_sample_data as seed_script

    conn = db.connect(tmp_path / "sample.db")
    repo = Repo(conn)
    repo.mark_as_sample()
    seed_script.seed(repo, date(2028, 2, 10))
    assert repo.year_letter(2028) and repo.year_letter(2027)
    assert len(repo.all_loans()) > 20
    conn.close()


def test_the_numbers_carry_on_when_the_app_opens_again(tmp_path, qapp):
    shop = Shop(tmp_path, qapp)
    shop.repo.add_loans([line("W-1")])
    shop.close()
    again = Shop(tmp_path, qapp)
    try:
        assert again.night.code_input.text() == "W-2"
    finally:
        again.close()
