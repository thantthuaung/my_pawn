# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The go-live date (spec 10.6): the shop starts fresh. Only new loans go into the
app; the loans already in the paper book stay there until they finish."""
from datetime import date, datetime

import pytest
from openpyxl import load_workbook

from helpers import TODAY, visible_texts
from test_night_entry import change_date
from pawnshop import db, export
from pawnshop.history import Change, EventKind, day_events
from pawnshop.reports import day_report
from pawnshop.repo import BeforeGoLive, InvalidInput, NewLoan, Repo
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells

GO_LIVE = date(2026, 10, 1)
NIGHT, REPORTS, ADMIN = 1, 2, 3


@pytest.fixture
def repo(tmp_path):
    conn = db.connect(tmp_path / "pawnshop.db")
    yield Repo(conn, now=lambda: datetime(2026, 10, 21, 10, 0))
    conn.close()


def new_loan(day, code="B-16"):
    return NewLoan(day, code, "Daw Su Su", "89 Anawrahta Road", 500_000, "Gold chain")


# ------------------------------------------------------------ the setting


def test_the_go_live_date_is_set_once_and_logged(repo):
    assert repo.go_live_date() is None
    assert repo.set_go_live_date(GO_LIVE, today=TODAY, reason="First day") is True
    assert repo.go_live_date() == GO_LIVE
    [entry] = repo.audit_entries()
    assert (entry.what, entry.old_value, entry.new_value, entry.reason) == (
        "go_live_date", None, "2026-10-01", "First day"
    )
    assert [cell.text for cell in log_cells(entry)][2:] == ["Go-live date", "– → 1 Oct 2026", "First day"]
    assert repo.set_go_live_date(GO_LIVE, today=TODAY, reason="Again") is False  # no change, no log row
    assert len(repo.audit_entries()) == 1


def test_the_go_live_date_is_not_after_today_or_after_a_loan_in_the_app(repo):
    with pytest.raises(InvalidInput, match="after today"):
        repo.set_go_live_date(date(2026, 10, 22), today=TODAY, reason="Typo")
    repo.add_loans([new_loan(date(2026, 10, 5))])
    with pytest.raises(InvalidInput, match="already has a loan from 2026-10-05"):
        repo.set_go_live_date(date(2026, 10, 6), today=TODAY, reason="Too late")
    assert repo.set_go_live_date(date(2026, 10, 5), today=TODAY, reason="The first loan's day")


def test_only_admin_sets_it(repo):
    with pytest.raises(InvalidInput):
        repo.set_setting("go_live_date", "2026-10-01", "Not through Admin")


def test_loans_from_before_it_are_refused_and_nothing_is_saved(repo):
    repo.set_go_live_date(GO_LIVE, today=TODAY, reason="First day")
    with pytest.raises(BeforeGoLive) as refused:
        repo.add_loans([new_loan(GO_LIVE, "B-16"), new_loan(date(2026, 9, 30), "B-17")])
    assert (refused.value.item_code, refused.value.go_live) == ("B-17", GO_LIVE)
    assert repo.all_loans() == []
    [loan] = repo.add_loans([new_loan(GO_LIVE)])  # the go-live day itself is in the app
    with pytest.raises(BeforeGoLive):
        repo.update_loan(loan.id, {"pawn_date": date(2026, 9, 30)}, "Typo")
    assert repo.get_loan(loan.id).pawn_date == GO_LIVE


# ------------------------------------------------------------ the screens


def set_go_live(shop, day=GO_LIVE):
    shop.repo.set_go_live_date(day, today=TODAY, reason=s.GO_LIVE_REASON)
    shop.store.loans_changed.emit()


def test_admin_sets_the_go_live_date(shop):
    admin = shop.open_tab(ADMIN)
    assert list(admin.menu)[3] == "golive"
    admin.show_section("golive")
    section = admin.go_live
    assert section.now.text() == "Not set yet. Set it on the first day the shop uses the app."
    assert section.date_input.value() == TODAY
    section.date_input.set_value(date(2026, 10, 22))
    section.save_button.click()
    assert section.error.text() == "The go-live date can't be after today, 21 Oct 2026."
    section.date_input.set_value(GO_LIVE)
    section.save_button.click()
    assert section.saved.text() == "Saved. It is in the change log."
    assert section.now.text() == "The app started on 1 Oct 2026."
    assert shop.repo.go_live_date() == GO_LIVE
    assert shop.repo.audit_entries()[0].reason == "Set in Admin"


def test_admin_will_not_set_it_after_a_loan_in_the_app(shop):
    shop.add_loan(date(2026, 9, 10), 455_000)
    admin = shop.open_tab(ADMIN)
    admin.show_section("golive")
    admin.go_live.save_button.click()  # today
    assert admin.go_live.error.text() == (
        "The app already has a loan from 10 Sep 2026, so the go-live date can't be later than that."
    )
    assert shop.repo.go_live_date() is None


def test_the_counter_sends_old_receipts_to_the_paper_book(shop):
    set_go_live(shop)
    c = shop.counter
    c.date_input.set_value(date(2026, 9, 10))
    c.amount_input.set_value(455_000)
    c.search_button.click()
    assert c.no_match.isVisible()
    assert c.no_match.title.text() == "This receipt is from before the app started on 1 Oct 2026. Use the paper book."
    c.date_input.set_value(date(2026, 10, 5))  # after it: the usual message
    c.search_button.click()
    assert c.no_match.title.text() == "No loan found for 5 Oct 2026 and 455,000."


def test_night_entry_blocks_receipts_from_before_it(shop):
    """The boss's date for late receipts can't be before it (spec 6.4, 10.6)."""
    set_go_live(shop)
    night = shop.open_tab(NIGHT)
    change_date(night, date(2026, 9, 30))
    assert night.late_error.text() == "This receipt is from before the app started. Keep it in the paper book."
    assert night.date_box.text() == "21 Oct 2026" and not night.late
    night.late_date_input.set_value(GO_LIVE)  # the first day is fine
    night.late_use_button.click()
    type_entry(night)
    assert [entry.pawn_date for entry in night.entries] == [GO_LIVE]


def test_night_entry_after_midnight_on_the_go_live_day_is_still_the_paper_book(shop):
    """Between midnight and 6:00 AM the date is yesterday's: before a go-live date of today."""
    shop.repo.set_go_live_date(TODAY, today=TODAY, reason="Started using the app")
    shop.repo.now = lambda: datetime(2026, 10, 21, 2, 0)
    night = shop.open_tab(NIGHT)
    assert night.date_box.text() == "20 Oct 2026"
    assert night.date_warning.isVisible()
    assert night.date_warning.text() == "This receipt is from before the app started. Keep it in the paper book."
    type_entry(night)
    assert night.form_error.text() == "This receipt is from before the app started. Keep it in the paper book."
    assert night.entries == []


def type_entry(night):
    night.name_input.setText("Daw Su Su")
    night.address_input.setText("89 Anawrahta Road")
    night.amount_input.set_value(500_000)
    night.description_input.setText("Gold chain")
    night.add_button.click()


def test_night_entry_will_not_save_an_old_receipt_left_in_the_list(shop):
    night = shop.open_tab(NIGHT)
    night.entries = [new_loan(date(2026, 9, 30))]  # typed in before the go-live date was set
    set_go_live(shop)
    night.save()
    assert night.list_error.text() == (
        "B-16 is from before the app started on 1 Oct 2026. Remove it from the list and keep it in the paper book."
    )
    assert shop.repo.all_loans() == [] and len(night.entries) == 1
    night.entries.clear()


def test_admin_edit_will_not_move_a_receipt_before_it(shop):
    loan = shop.add_loan(date(2026, 10, 5), 455_000, code="C-07")
    set_go_live(shop)
    admin = shop.open_tab(ADMIN)
    edit = admin.edit
    edit.search.input.setText("C-07")
    edit.search.search()
    edit.pawn_date_input.set_value(date(2026, 9, 30))
    edit.reason_input.setPlainText("Typo")
    edit.save_button.click()
    assert edit.error.text() == "This receipt is from before the app started. Keep it in the paper book."
    assert shop.repo.get_loan(loan.id).pawn_date == date(2026, 10, 5)


def test_reports_say_the_totals_are_the_apps_only(shop, tmp_path):
    reports = shop.open_tab(REPORTS)
    assert reports.app_only_note.text() == (
        "Totals only include loans in the app. Loans still in the paper book are not counted."
    )
    set_go_live(shop)
    reports.refresh()
    note = "Totals only include loans in the app, which started on 1 Oct 2026. Loans still in the paper book are not counted."
    assert reports.app_only_note.text() == note
    assert note in visible_texts(reports)
    path = tmp_path / "report.xlsx"
    export.write_report(path, day_report(shop.repo, TODAY, TODAY), [], sample=False, now=datetime(2026, 10, 21, 21, 0))
    book = load_workbook(path)
    assert book["Counter report"]["A3"].value == note
    assert book["Entry report"]["A3"].value == note


def test_history_shows_the_go_live_change(shop):
    set_go_live(shop)
    [event] = [e for e in day_events(shop.repo, TODAY) if e.kind is EventKind.ADMIN and e.changes[0].what == "go_live_date"]
    assert event.changes == (Change("go_live_date", None, "2026-10-01"),)
    assert s.change_text("go_live_date", None, "2026-10-01") == "Go-live date: – → 1 Oct 2026"
