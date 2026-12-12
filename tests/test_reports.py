# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Reports (spec 6.5) and Excel export: the figures, the screen, and the file.

The sample day is the one in design/mockup/reports.html, so the numbers can be
checked against the mockup."""
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QFileDialog

from helpers import PASSWORD, TODAY, Shop, cut_off, fully_visible, visible_texts
from pawnshop import db, export
from pawnshop.reports import day_report, totals
from pawnshop.repo import ItemType, NewLoan, Repo, TxType
from pawnshop.ui import strings as s
from pawnshop.ui.main_window import MIN_HEIGHT


def mockup_day(shop):
    """Four payments today, three new loans, two loans forfeiting soon and two past."""
    repo = shop.repo
    kyaw = shop.add_loan(date(2026, 8, 21), 455_000, code="B-14", name="U Kyaw Min")  # 2 months: 27,300
    myint = shop.add_loan(date(2026, 9, 21), 205_000, code="A-09", name="Daw Myint Myint")  # 6,150
    aung = shop.add_loan(date(2026, 9, 21), 756_000, code="C-03", name="U Aung Ko")  # 22,680
    thida = shop.add_loan(date(2026, 9, 21), 150_000, code="B-02", name="Ma Thida")  # 4,500
    repo.redeem(kyaw.id, today=TODAY, expected_total=482_500)
    repo.renew(myint.id, today=TODAY, months_paid=1, expected_total=6_000)
    repo.partial_payment(aung.id, today=TODAY, principal_paid=400_000, expected_total=422_500)
    repo.redeem(thida.id, today=TODAY, expected_total=154_500)
    repo.add_loans([
        NewLoan(TODAY, "A-31", "Daw Su Su", "No. 12, Bogyoke Road", 150_000, "Gold ring", ItemType.SMALL_BOX),
        NewLoan(TODAY, "B-15", "U Thein Naing", "No. 12, Bogyoke Road", 800_000, "Gold chain", ItemType.NORMAL, True),
        NewLoan(TODAY, "C-08", "ဒေါ်နီနီဝင်း", "No. 12, Bogyoke Road", 2_400_000, "Gold bangles"),
    ])
    shop.add_loan(date(2025, 11, 2), 250_000, code="A-05", name="Daw Khin Mar")
    shop.add_loan(date(2025, 11, 15), 700_000, code="C-11", name="U Soe Win")
    shop.add_loan(date(2025, 10, 3), 120_000, code="K-07", name="Ko Min Thu")
    shop.add_loan(date(2025, 10, 19), 90_000, code="A-14", name="Daw Aye Aye")


def open_reports(shop):
    return shop.open_tab(2)


def show_figures(shop, reports, eye=None, password=PASSWORD):
    """The boss presses an eye and types the password: every hidden figure shows."""
    (eye or reports.interest_tile.eye).click()
    reports.ask_password_box.setText(password)
    reports.ask_yes_button.click()
    shop.settle()


def export_with_password(reports, password=PASSWORD):
    """Export to Excel, and the boss's password when it is asked for."""
    reports.export_button.click()
    if reports.asking is not None:
        reports.ask_password_box.setText(password)
        reports.ask_yes_button.click()


def table_rows(reports):
    """Each row of the payments table as its texts (chips included)."""
    return [reports.table.texts(index) for index in range(len(reports.table.rows))]


# ------------------------------------------------------------ the figures


def test_the_days_figures(shop):
    mockup_day(shop)
    report = day_report(shop.repo, TODAY, TODAY)
    assert report.totals == totals(report.payments)
    assert report.totals.count == 4
    assert report.totals.interest == 60_500
    assert report.totals.rounding == Decimal("-130")  # +200 −150 −180 0
    assert report.totals.loan_paid == 1_005_000
    assert report.totals.total == 1_065_500
    assert (report.count(TxType.REDEEM), report.count(TxType.RENEW), report.count(TxType.PARTIAL)) == (2, 1, 1)
    assert [p.item_code for p in report.of_type(TxType.REDEEM)] == ["B-14", "B-02"]
    assert report.new_loans_total == 3_350_000 and len(report.new_loans) == 3
    assert report.money_lent == 3_350_000  # the Entry report's Money lent
    # The Entry report: by number (8, 15, 31), not by the letter.
    assert [e.loan.item_code for e in report.new_loans] == ["C-08", "B-15", "A-31"]
    assert [report.count_of_type(t) for t in ItemType] == [2, 1, 0]
    assert report.special_count == 1
    assert [e.loan.item_code for e in report.entries(ItemType.SMALL_BOX)] == ["A-31"]
    assert [loan.item_code for loan in report.forfeit_soon] == ["A-05", "C-11"]
    assert [loan.item_code for loan in report.past_forfeit] == ["K-07", "A-14"]


def test_another_day_has_its_own_payments_but_the_same_forfeit_lists(shop):
    mockup_day(shop)
    report = day_report(shop.repo, TODAY - timedelta(days=1), TODAY)
    assert report.payments == [] and report.new_loans == []
    assert report.totals.total == 0 and report.totals.rounding == 0
    assert [loan.item_code for loan in report.forfeit_soon] == ["A-05", "C-11"]


def test_report_words():
    assert s.signed_ks(Decimal(200)) == "+200"
    assert s.signed_ks(Decimal(-150)) == "−150"
    assert s.signed_ks(Decimal("-0.03")) == "−0.03"
    assert s.signed_ks(Decimal(0)) == "–"
    assert s.loan_detail(2, 1) == "2 redeemed, 1 partial payment"
    assert s.loan_detail(0, 3) == "3 partial payments"
    assert s.loan_detail(0, 0) == "No loan money paid back"
    assert s.interest_detail(1, Decimal(200)) == "From 1 payment · rounding +200 Ks"
    assert s.days_until(1) == "Tomorrow" and s.days_until(12) == "In 12 days"
    assert s.days_past(1) == "1 day past" and s.days_past(18) == "18 days past"
    assert s.forfeit_soon_detail(250_000, date(2026, 11, 2), date(2026, 11, 3)) == (
        "250,000 Ks · 1-year date 2 Nov 2026 · can be forfeited from 3 Nov 2026"
    )
    assert s.long_date(TODAY) == "Wednesday, 21 October 2026"
    assert s.export_file_name(TODAY, sample=False) == "pawnshop_report_2026-10-21.xlsx"
    assert s.export_file_name(TODAY, sample=True) == "pawnshop_SAMPLE_report_2026-10-21.xlsx"


# ------------------------------------------------------------ the screen


def test_reports_shows_todays_figures_like_the_mockup(shop):
    mockup_day(shop)
    reports = open_reports(shop)
    show_figures(shop, reports)
    assert reports.date_text.text() == "Wednesday, 21 October 2026"
    assert reports.interest_tile.text() == "60,500 Ks · From 4 payments · rounding −130 Ks"
    assert reports.loan_tile.text() == "1,005,000 Ks · 2 redeemed, 1 partial payment"
    assert reports.total_tile.text() == "1,065,500 Ks · Interest + loan money"
    assert not hasattr(reports, "new_loans_tile")  # the Entry report has the new loans now
    assert reports.payments_title.text() == "Payments today"
    assert [b.text() for b in reports.filters.buttons.values()] == [
        "All (4)", "ရွေး (2)", "တိုးရှင်း (1)", "ရင်းသွင်း (1)", "ထပ်ယူ (0)"
    ]
    assert table_rows(reports) == [
        ["ရွေး", "U Kyaw Min", "B-14 · ပုံမှန်", "27,500", "+200", "455,000", "–", "482,500"],
        ["တိုးရှင်း", "Daw Myint Myint", "A-09 · ပုံမှန်", "6,000", "−150", "–", "–", "6,000"],
        ["ရင်းသွင်း", "U Aung Ko", "C-03 · ပုံမှန်", "22,500", "−180", "400,000", "–", "422,500"],
        ["ရွေး", "Ma Thida", "B-02 · ပုံမှန်", "4,500", "–", "150,000", "–", "154,500"],
        ["4 payments", "", "", "60,500", "−130", "1,005,000", "0", "1,065,500"],
    ]
    soon = visible_texts(reports.soon_card)
    # Forfeited only from the day after the 1-year date (spec 10.5): 2 Nov 2026 -> 3 Nov, in 13 days.
    assert "Daw Khin Mar · A-05 · ပုံမှန်" in soon and "In 13 days" in soon and "In 26 days" in soon
    assert "250,000 Ks · 1-year date 2 Nov 2026 · can be forfeited from 3 Nov 2026" in soon
    past = visible_texts(reports.past_card)
    assert "Ko Min Thu · K-07 · ပုံမှန်" in past and "18 days past" in past and "2 days past" in past
    assert "120,000 Ks · 1-year date was 3 Oct 2026" in past
    assert not reports.forfeit_note.isVisible()


def test_the_screen_has_no_day_summary(shop):
    """Removed 15 Nov 2026 (and from the Excel file on 16 Nov)."""
    mockup_day(shop)
    reports = open_reports(shop)
    show_figures(shop, reports)
    shown = visible_texts(reports)
    assert "Day summary" not in shown and "Net for the day" not in shown and "Money in" not in shown
    assert not hasattr(reports, "net_tile") and not hasattr(reports, "money_in_tile")


def test_the_page_goes_counter_entry_forfeits(shop):
    mockup_day(shop)
    reports = open_reports(shop)
    content = reports.scroll.widget()
    titles = [w for w in content.findChildren(type(reports.date_text)) if w.property("role") == "sectionTitle"]
    titles.sort(key=lambda w: w.mapTo(content, w.rect().topLeft()).y())
    assert [w.text() for w in titles] == ["Counter report", "Entry report", "Forfeits"]

    def top(widget):
        return widget.mapTo(content, widget.rect().topLeft()).y()

    assert top(reports.total_tile) < top(reports.table) < top(reports.special_tile)
    assert top(reports.entry_table) < top(reports.soon_card)


def test_the_counter_report_has_three_tiles(shop):
    mockup_day(shop)
    reports = open_reports(shop)
    tiles = [reports.interest_tile, reports.loan_tile, reports.total_tile]
    assert {tile.parentWidget() for tile in tiles} == {reports.interest_tile.parentWidget()}
    assert len({tile.y() for tile in tiles}) == 1  # one row
    assert "New loans entered" not in visible_texts(reports)


def entry_rows(reports):
    return [reports.entry_table.texts(index) for index in range(len(reports.entry_table.rows))]


def test_the_entry_report(shop):
    mockup_day(shop)
    reports = open_reports(shop)
    assert reports.entry_count_tile.text() == "3 · With this pawn date"
    assert reports.lent_tile.text() == "3,350,000 Ks · 3 new loans"
    assert reports.types_tile.text() == "ပုံမှန် 2 · ဘူး 1 · ထုပ် 0"
    assert reports.special_tile.text() == "1 · Of the new loans"
    assert reports.entries_title.text() == "Loans pawned today"
    assert entry_rows(reports) == [
        ["C-08 · ပုံမှန်", "ဒေါ်နီနီဝင်း", "2,400,000", "2.5%", "Gold bangles"],
        ["B-15 · ပုံမှန်", "U Thein Naing", "800,000", "Special 2.5%", "Gold chain"],
        ["A-31 · ဘူး", "Daw Su Su", "150,000", "3%", "Gold ring"],
        ["3 loans", "", "3,350,000", "", ""],
    ]
    assert [b.text() for b in reports.entry_filters.buttons.values()] == [
        "All (3)", "ပုံမှန် (2)", "ဘူး (1)", "ထုပ် (0)",
    ]


def test_the_entry_filters_show_one_type_with_its_own_totals(shop):
    mockup_day(shop)
    reports = open_reports(shop)
    reports.entry_filters.buttons[ItemType.NORMAL].click()
    shop.settle()
    assert entry_rows(reports)[-1] == ["2 loans", "", "3,200,000", "", ""]
    reports.entry_filters.buttons[ItemType.PACKAGE].click()
    shop.settle()
    assert not reports.entry_table.isVisible()
    assert reports.entries_empty.isVisible() and reports.entries_empty.text() == "No package loans with this pawn date."
    reports.entry_filters.buttons[None].click()
    shop.settle()
    assert len(entry_rows(reports)) == 4


def test_the_entry_report_goes_by_the_loans_pawn_date(shop):
    """A pawn date corrected in Admin moves the loan to the day it was really pawned."""
    mockup_day(shop)
    [loan] = [loan for loan in shop.repo.all_loans() if loan.item_code == "A-31"]
    shop.repo.update_loan(loan.id, {"pawn_date": TODAY - timedelta(days=1)}, "Typed the wrong day")
    assert [e.loan.item_code for e in day_report(shop.repo, TODAY, TODAY).new_loans] == ["C-08", "B-15"]
    assert [e.loan.item_code for e in day_report(shop.repo, TODAY - timedelta(days=1), TODAY).new_loans] == ["A-31"]


def change_the_rates_later(shop):
    """After mockup_day: C-08 drops below 2,000,000 (3% now), B-15's special rate is
    switched off (3% now), A-31's on (2.5% now), and the rate settings change."""
    repo = shop.repo
    loans = {loan.item_code: loan for loan in repo.all_loans()}
    later = TODAY + timedelta(days=30)
    c08 = loans["C-08"]
    repo.partial_payment(
        c08.id, today=later, principal_paid=1_000_000,
        expected_total=repo.quote_partial(c08, later, 1_000_000).total,
    )
    repo.set_special_rate(loans["B-15"].id, False)
    repo.set_special_rate(loans["A-31"].id, True)
    repo.set_rates(Decimal("4"), Decimal("3.5"), 3_000_000, "New rates")
    now = {loan.item_code: (loan.current_rate, loan.special_rate) for loan in repo.all_loans()}
    assert [now[code] for code in ("C-08", "B-15", "A-31")] == [
        (Decimal(3), False), (Decimal(3), False), (Decimal("2.5"), True),
    ]


def test_the_entry_report_keeps_the_rates_of_the_pawn_day(shop, tmp_path):
    """A past day's report never changes: a later partial payment, special rate switch
    or rate setting doesn't change the rates it shows (spec 6.5)."""
    mockup_day(shop)
    change_the_rates_later(shop)
    report = day_report(shop.repo, TODAY, TODAY)
    assert [(e.loan.item_code, e.rate, e.special_rate) for e in report.new_loans] == [
        ("C-08", Decimal("2.5"), False), ("B-15", Decimal("2.5"), True), ("A-31", Decimal(3), False),
    ]
    assert report.special_count == 1
    reports = open_reports(shop)
    assert [row[3] for row in entry_rows(reports)] == ["2.5%", "Special 2.5%", "3%", ""]
    assert reports.special_tile.text() == "1 · Of the new loans"
    book, _ = write(shop, tmp_path)
    sheet = book["Entry report"]
    assert [find_row(sheet, code)[4].value for code in ("C-08 · Normal", "B-15 · Normal", "A-31 · Small box")] == [
        pytest.approx(0.025), pytest.approx(0.025), pytest.approx(0.03),
    ]
    assert [find_row(sheet, code)[5].value for code in ("C-08 · Normal", "B-15 · Normal", "A-31 · Small box")] == [
        None, "Yes", None,
    ]
    assert find_row(sheet, "Special rate")[1].value == 1


def test_a_database_from_before_gets_the_special_rate_of_each_day(tmp_path):
    """Schema 9 adds the special rate to each payment's snapshot. Rows already saved get it
    from the change log: the value before the first switch after them, else the loan's."""
    path = tmp_path / "pawnshop.db"
    clock = [datetime(2026, 10, 1, 20, 0)]
    conn = db.connect(path)
    repo = Repo(conn, now=lambda: clock[0])
    _, switched_on, switched_off, _ = repo.add_loans([
        NewLoan(date(2026, 10, 1), "B-1", "Daw Su Su", "Yangon", 800_000, "Gold chain", ItemType.NORMAL, True),
        NewLoan(date(2026, 10, 1), "B-2", "U Thein Naing", "Yangon", 300_000, "Gold ring"),
        NewLoan(date(2026, 10, 1), "B-3", "Ma Thida", "Yangon", 400_000, "Gold ring", ItemType.NORMAL, True),
        NewLoan(date(2026, 10, 1), "B-4", "U Aung Ko", "Yangon", 500_000, "Gold ring"),
    ])
    clock[0] = datetime(2026, 10, 5, 10, 0)
    repo.set_special_rate(switched_on.id, True)
    repo.set_special_rate(switched_off.id, False)
    db.drop_copy_triggers(conn)  # the phones' copy (migration 18) goes with its table
    for statement in (
        "ALTER TABLE transactions DROP COLUMN snap_special_rate", "ALTER TABLE lost_cases DROP COLUMN item_note",
        "DROP INDEX uq_transactions_past_year_ok", "ALTER TABLE transactions DROP COLUMN past_year_ok",
        "DROP INDEX idx_transactions_lent", "ALTER TABLE transactions DROP COLUMN money_given",
        "ALTER TABLE transactions DROP COLUMN new_rate", "ALTER TABLE transactions DROP COLUMN undo",
        "DROP TABLE cancelled_receipt_numbers", "DROP TABLE fetch_items",
        "DROP TABLE closing_summary_phones", "DROP TABLE closing_summaries", "DROP TABLE copy_changes", "DROP TABLE copy_phones",
        "ALTER TABLE transactions DROP COLUMN paper_entered_at", "ALTER TABLE transactions DROP COLUMN paper_ok",
        "ALTER TABLE transactions DROP COLUMN paper_ok_by",
        "ALTER TABLE transactions DROP COLUMN cancelled_at", "ALTER TABLE transactions DROP COLUMN cancel_reason",
        "DROP INDEX uq_count_jobs_past_year_ok", "ALTER TABLE count_jobs DROP COLUMN past_year_ok",
        "UPDATE settings SET value = '8' WHERE key = 'schema_version'",
    ):
        conn.execute(statement)
    conn.close()

    conn = db.connect(path)
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    repo = Repo(conn)
    report = day_report(repo, date(2026, 10, 1), date(2026, 10, 5))
    assert [(e.loan.item_code, e.special_rate) for e in report.new_loans] == [
        ("B-1", True), ("B-2", False), ("B-3", True), ("B-4", False),  # on the pawn day
    ]
    assert [loan.special_rate for loan in repo.all_loans()] == [True, True, False, False]  # now
    conn.close()


@pytest.mark.parametrize("shown", [False, True], ids=["hidden", "shown"])
@pytest.mark.parametrize("size", [(1366, 728), (1366, MIN_HEIGHT), (1376, 697)], ids=lambda size: f"{size[0]}x{size[1]}")
def test_it_fits_well_at_1366x768_and_on_the_laptop(shop, size, shown):
    """Nothing scrolls sideways, is cut off or squashed, with the figures hidden or shown.
    Up and down, the page scrolls."""
    mockup_day(shop)
    shop.window.resize(*size)
    reports = open_reports(shop)
    if shown:
        show_figures(shop, reports)
    shop.settle()
    content, viewport = reports.scroll.widget(), reports.scroll.viewport()
    assert content.width() <= viewport.width()
    tiles = [
        reports.interest_tile, reports.loan_tile, reports.total_tile, reports.entry_count_tile, reports.lent_tile,
        reports.types_tile, reports.special_tile,
    ]
    for tile in tiles:
        assert tile.width() >= tile.minimumSizeHint().width(), tile.text()
        assert tile.mapTo(content, tile.rect().topRight()).x() <= content.width()
    for row in (reports.filters, reports.entry_filters):
        for widget in row.buttons.values():
            assert widget.width() >= widget.sizeHint().width(), widget.text()
    for table in (reports.table, reports.entry_table):
        assert table.mapTo(content, table.rect().topRight()).x() <= content.width()
    assert fully_visible(shop.window, reports.total_tile)  # the day's total, without scrolling
    assert fully_visible(shop.window, reports.export_button)
    assert cut_off(shop.window) == []


def test_a_loan_due_today_can_be_forfeited_tomorrow(shop):
    shop.add_loan(date(2025, 10, 21), 300_000, code="D-01", name="U Hla")  # 1-year date: today
    reports = open_reports(shop)
    assert [loan.item_code for loan in reports.report.forfeit_soon] == ["D-01"]
    assert reports.report.past_forfeit == []
    show_figures(shop, reports, reports.soon_card.eye)  # the lists show after the boss's OK (11 Dec 2026)
    soon = visible_texts(reports.soon_card)
    assert "Tomorrow" in soon
    assert "300,000 Ks · 1-year date 21 Oct 2026 · can be forfeited from 22 Oct 2026" in soon


def test_filter_buttons_show_one_type_with_its_own_totals(shop):
    mockup_day(shop)
    reports = open_reports(shop)
    show_figures(shop, reports)
    reports.filters.buttons[TxType.REDEEM].click()
    rows = table_rows(reports)
    assert [row[2] for row in rows[:-1]] == ["B-14 · ပုံမှန်", "B-02 · ပုံမှန်"]
    assert rows[-1] == ["2 payments", "", "", "32,000", "+200", "605,000", "0", "637,000"]
    reports.filters.buttons[None].click()
    assert len(table_rows(reports)) == 5


def test_a_day_without_payments(shop):
    reports = open_reports(shop)
    show_figures(shop, reports)
    assert not reports.table.isVisible()
    assert reports.payments_empty.isVisible() and reports.payments_empty.text() == "No payments on this day."
    assert reports.interest_tile.text() == "0 Ks · No payments on this day"
    assert s.NO_FORFEIT_SOON in visible_texts(reports.soon_card)
    assert s.NO_PAST_FORFEIT in visible_texts(reports.past_card)
    reports.filters.buttons[TxType.RENEW].click()
    assert reports.payments_empty.text() == "No renew payments on this day."


def test_change_date_shows_another_day(shop):
    mockup_day(shop)
    reports = open_reports(shop)
    show_figures(shop, reports)
    reports.change_button.click()
    assert reports.calendar.isVisible()
    reports.calendar.choose(date(2026, 10, 20))
    assert reports.date_text.text() == "Tuesday, 20 October 2026"
    assert reports.payments_title.text() == "Payments on 20 Oct 2026"
    assert reports.payments_empty.isVisible()
    assert reports.forfeit_note.isVisible()
    assert reports.forfeit_note.text().startswith("The two forfeit lists are counted from today, 21 Oct 2026")
    shop.set_today(TODAY + timedelta(days=1))  # midnight: a picked day stays
    assert reports.day == date(2026, 10, 20)


def test_today_moves_on_at_midnight(shop):
    reports = open_reports(shop)
    shop.set_today(TODAY + timedelta(days=1))
    assert reports.day == TODAY + timedelta(days=1)
    assert reports.date_text.text() == "Thursday, 22 October 2026"


def test_new_payments_show_straight_away(shop):
    reports = open_reports(shop)
    loan = shop.add_loan(date(2026, 9, 21), 150_000, code="B-02", name="Ma Thida")
    shop.window.tab_bar.setCurrentIndex(0)
    shop.find(loan)
    shop.collect()  # redeem at the Counter
    reports = open_reports(shop)
    assert reports.total_tile.text().startswith("154,500 Ks")
    assert table_rows(reports)[0][:3] == ["ရွေး", "Ma Thida", "B-02 · ပုံမှန်"]


def test_mark_them_in_admin_opens_admin(shop):
    reports = open_reports(shop)
    reports.past_card.subtitle.linkActivated.emit("admin")
    assert shop.window.tab_bar.currentIndex() == 3


def choose_file(monkeypatch, path):
    asked = []

    def ask(parent, title, suggested, file_type):
        asked.append(suggested)
        return (str(path) if path else "", "")

    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(ask))
    return asked


def test_export_to_excel(shop, tmp_path, monkeypatch):
    mockup_day(shop)
    reports = open_reports(shop)
    asked = choose_file(monkeypatch, tmp_path / "day")  # .xlsx is added
    export_with_password(reports)
    assert asked[0].endswith("pawnshop_report_2026-10-21.xlsx")
    saved = tmp_path / "day.xlsx"
    assert saved.exists()
    assert reports.notice.isVisible()
    assert reports.notice.title.text() == "Exported to Excel"
    assert str(saved) in reports.notice.body.text() and "Open it" in reports.notice.body.text()
    assert load_workbook(saved).sheetnames == ["Counter report", "Entry report", "Forfeits", "All loans"]


def test_a_real_save_box_in_a_test_is_answered_cancel_and_named_never_waited_for(shop, tmp_path, no_real_dialogs):
    """tests/conftest.no_real_dialogs: a box nobody stood in for answers Cancel at once (here,
    Export saves nothing) and the test fails naming it; this test empties the list first."""
    reports = open_reports(shop)
    export_with_password(reports)
    assert no_real_dialogs == [f"QFileDialog.getSaveFileName '{s.EXPORT_TITLE}'"]
    assert shop.repo.get_setting("export_folder") is None and not reports.notice.isVisible()
    no_real_dialogs.clear()


def test_the_export_folder_is_remembered_after_the_app_closes(shop, tmp_path, monkeypatch):
    folder = tmp_path / "usb"
    folder.mkdir()
    reports = open_reports(shop)
    choose_file(monkeypatch, folder / "report.xlsx")
    export_with_password(reports)
    assert shop.repo.get_setting("export_folder") == str(folder)
    assert [e.what for e in shop.repo.audit_entries()] == ["password"]  # the folder is not an Admin change
    again = Shop(tmp_path, shop.qapp)  # the app opened again
    try:
        asked = choose_file(monkeypatch, None)
        export_with_password(again.window.reports)
        assert asked == [str(folder / "pawnshop_report_2026-10-21.xlsx")]
    finally:
        again.close()


def test_a_missing_export_folder_falls_back_to_documents(shop, tmp_path, monkeypatch):
    shop.repo.remember("export_folder", str(tmp_path / "unplugged"))
    reports = open_reports(shop)
    asked = choose_file(monkeypatch, None)
    export_with_password(reports)
    assert not asked[0].startswith(str(tmp_path / "unplugged"))


def test_cancelling_the_export_saves_nothing(shop, tmp_path, monkeypatch):
    reports = open_reports(shop)
    choose_file(monkeypatch, None)
    export_with_password(reports)
    assert not reports.notice.isVisible()
    assert list(tmp_path.glob("*.xlsx")) == []


def test_a_failed_export_says_so(shop, tmp_path, monkeypatch):
    reports = open_reports(shop)
    choose_file(monkeypatch, tmp_path / "report.xlsx")

    def locked(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(export, "write_report", locked)
    export_with_password(reports)
    assert reports.notice.title.text() == "The Excel file was not saved"
    assert reports.notice.body.text() == "If the file is open in Excel, close it and try again. (Permission denied)"


# ------------------------------------------------------------ the Excel file


def write(shop, tmp_path, sample=False):
    path = tmp_path / "report.xlsx"
    report = day_report(shop.repo, TODAY, TODAY)
    export.write_report(path, report, shop.repo.all_loans(), sample=sample, now=datetime(2026, 10, 21, 21, 30))
    return load_workbook(path), path


def rows_of(sheet):
    return [[cell.value for cell in row] for row in sheet.iter_rows()]


def find_row(sheet, first):
    return next(row for row in sheet.iter_rows() if row[0].value == first)


def no_day_summary(sheet):
    """Removed 16 Nov 2026, as on screen: no Day summary, Money in or Net for the day."""
    firsts = {row[0] for row in rows_of(sheet)}
    return not firsts & {"Day summary", "Money in", "Net for the day"}


def test_excel_counter_report(shop, tmp_path):
    mockup_day(shop)
    book, path = write(shop, tmp_path)
    sheet = book["Counter report"]
    assert sheet["A1"].value == "Counter report · Wednesday, 21 October 2026"
    assert sheet["A2"].value == "Exported 21 Oct 2026 21:30"
    assert no_day_summary(sheet)
    assert [row[0] for row in rows_of(sheet)][3:6] == [None, "Summary", "Interest collected"]  # the figures first
    interest = find_row(sheet, "Interest collected")
    assert interest[1].value == 60_500 and interest[1].number_format == "#,##0"
    assert find_row(sheet, "Net rounding")[1].value == -130
    assert find_row(sheet, "Total collected")[1].value == 1_065_500
    assert not [row for row in sheet.iter_rows() if row[0].value == "New loans entered"]

    redeem = find_row(sheet, "Redeem")  # U Kyaw Min, the first payment
    assert [c.value for c in redeem[:9]] == [
        "Redeem", "U Kyaw Min", "B-14 · Normal", 27_300, 27_500, 200, 455_000, None, 482_500
    ]  # nothing given out (Add money's column)
    assert redeem[5].number_format == '+#,##0;"−"#,##0;"–"'  # shows +200
    assert redeem[10].value == pytest.approx(0.03) and redeem[10].number_format == "0%"
    renew = find_row(sheet, "Renew")
    assert renew[12].value == datetime(2026, 10, 21) and renew[12].number_format == "d mmm yyyy"
    total = find_row(sheet, "Total · 4 payments")
    assert [c.value for c in total[4:9]] == [60_500, -130, 1_005_000, 0, 1_065_500]
    assert find_row(sheet, "Money given out")[1].value == 0 and find_row(sheet, "Net cash")[1].value == 1_065_500

    assert sheet.page_setup.orientation == "landscape"
    assert not list(tmp_path.glob("*.part"))  # nothing half written left behind


def test_excel_entry_report(shop, tmp_path):
    mockup_day(shop)
    book, _ = write(shop, tmp_path)
    sheet = book["Entry report"]
    assert sheet["A1"].value == "Entry report · Wednesday, 21 October 2026"
    assert no_day_summary(sheet) and no_day_summary(book["Forfeits"])
    assert find_row(sheet, "Money lent")[1].value == 3_350_000  # the Entry report's own figure stays
    assert find_row(sheet, "New loans")[1].value == 3
    assert [find_row(sheet, name)[1].value for name in ("Normal", "Small box", "Package", "Special rate")] == [2, 1, 0, 1]
    rows = rows_of(sheet)
    heading = next(index for index, row in enumerate(rows) if row[0] == "Item number")
    assert rows[heading][:len(s.XL_ENTRY_COLUMNS)] == list(s.XL_ENTRY_COLUMNS)
    loans = rows[heading + 1:heading + 4]
    assert [row[0] for row in loans] == ["C-08 · Normal", "B-15 · Normal", "A-31 · Small box"]  # by number
    assert loans[0][1] == "ဒေါ်နီနီဝင်း"  # Burmese, as typed
    # in a Unicode Burmese font the shop laptop has, not the one Excel would pick there (28 Nov 2026)
    assert find_row(sheet, "C-08 · Normal")[1].font.name == export.EXCEL_BURMESE_FONT == "Pyidaungsu"
    assert find_row(sheet, "B-15 · Normal")[1].font.name != export.EXCEL_BURMESE_FONT  # a name in English
    assert [row[3] for row in loans] == [2_400_000, 800_000, 150_000]
    assert [row[5] for row in loans] == [None, "Yes", None]  # the special rate
    special = find_row(sheet, "B-15 · Normal")
    assert special[4].value == pytest.approx(0.025) and special[4].number_format == "0.0%"
    total = find_row(sheet, "Total · 3 loans")
    assert total[3].value == 3_350_000
    assert rows_of(sheet)[-1][0] == s.XL_CREDIT


def test_excel_forfeits(shop, tmp_path):
    mockup_day(shop)
    book, _ = write(shop, tmp_path)
    sheet = book["Forfeits"]
    assert sheet["A1"].value == "Forfeits · Wednesday, 21 October 2026"
    khin_mar = find_row(sheet, "Daw Khin Mar")
    assert khin_mar[4].value == datetime(2026, 11, 2)  # the 1-year date
    assert (khin_mar[5].value, khin_mar[6].value) == (datetime(2026, 11, 3), 13)  # can be forfeited from, days left
    assert find_row(sheet, "Ko Min Thu")[5].value == 18  # days past
    assert sheet.page_setup.orientation == "landscape"


def test_excel_all_loans(shop, tmp_path):
    mockup_day(shop)
    book, _ = write(shop, tmp_path)
    sheet = book["All loans"]
    rows = rows_of(sheet)
    assert rows[0][:2] == ["Item code", "Name"]
    assert rows[-1][0] == s.XL_CREDIT and rows[-2][0] is None  # the credit, under a gap
    rows = rows[:-2]
    assert len(rows) == 1 + len(shop.repo.all_loans()) == 12
    assert [row[4] for row in rows[1:]] == sorted(row[4] for row in rows[1:])  # by pawn date
    assert sheet.freeze_panes == "A2" and sheet.auto_filter.ref == "A1:N12"  # the loans, not the credit
    kyaw = find_row(sheet, "B-14 · Normal")
    assert kyaw[10].value == "Done" and kyaw[11].value == datetime(2026, 10, 21)
    assert kyaw[9].value is None  # a done loan has no 1-year date
    aung = find_row(sheet, "C-03 · Normal")
    assert (aung[5].value, aung[6].value, aung[12].value) == (756_000, 356_000, "Yes")  # with the boss
    big = find_row(sheet, "C-08 · Normal")
    assert big[7].value == pytest.approx(0.025) and big[7].number_format == "0.0%"


def test_excel_from_the_sample_database_says_so(shop, tmp_path):
    book, _ = write(shop, tmp_path, sample=True)
    for name in ("Counter report", "Entry report", "Forfeits"):
        assert book[name]["A2"].value == "SAMPLE DATA, not the shop's real loans"
    assert find_row(book["Counter report"], "No payments on this day.") is not None
    assert find_row(book["Entry report"], "No loans with this pawn date.") is not None


# ------------------------------------------------------------ hidden until the boss shows them (15 Nov 2026)


def test_reports_hides_some_figures_until_the_boss_shows_them(shop):
    mockup_day(shop)
    reports = open_reports(shop)
    shown = visible_texts(reports)
    # Counter report: only Total collected.
    assert reports.total_tile.value.text().startswith("1,065,500") and not reports.total_tile.eye
    for tile in (reports.interest_tile, reports.loan_tile):
        assert tile.isVisible() and tile.eye.isVisible()  # its title stays, with an eye ...
        assert s.HIDDEN_FIGURE in tile.value.text() and tile.detail.text() == "Hidden"  # ... and dots
    assert "Interest collected" in shown and "Loan money returned" in shown
    assert reports.payments_eye.isVisible()  # the payments table's eye, beside its filter buttons
    # Entry report: Money lent and the table, with its type buttons and totals row.
    assert reports.lent_tile.value.text().startswith("3,350,000") and not reports.lent_tile.eye
    assert reports.entry_table.isVisible() and reports.entry_filters.isVisible()
    assert entry_rows(reports)[-1] == ["3 loans", "", "3,350,000", "", ""]
    for tile in (reports.entry_count_tile, reports.special_tile):
        assert tile.eye.isVisible() and s.HIDDEN_FIGURE in tile.value.text()
    assert reports.types_tile.eye.isVisible()
    assert [count.text() for count in reports.types_tile.counts.values()] == [s.HIDDEN_COUNT] * 3
    # The numbers are nowhere on screen.
    assert not any(figure in text for text in shown for figure in ("60,500", "1,005,000", "27,500", "−130", "+200"))
    assert reports.entry_filters.buttons[ItemType.NORMAL].text() == "ပုံမှန် (2)"  # its type buttons stay
    # The forfeit lists too (11 Dec 2026): their titles stay, an eye each, no names or amounts.
    for card in (reports.soon_card, reports.past_card):
        assert visible_texts(card)[0] in (s.FORFEIT_SOON_TITLE, s.PAST_FORFEIT_TITLE)
        assert card.eye.isVisible() and s.FORFEITS_HIDDEN in visible_texts(card)
    assert not [text for text in visible_texts(reports) if any(name in text for name in ("Daw Khin Mar", "Ko Min Thu", "U Soe Win", "Daw Aye Aye"))]
    assert not [text for text in visible_texts(reports) if "250,000 Ks" in text or "days past" in text]


def test_an_eye_asks_for_the_password_then_every_hidden_figure_shows(shop):
    mockup_day(shop)
    reports = open_reports(shop)
    bar = reports.scroll.verticalScrollBar()
    bar.setValue(bar.maximum())  # down at the Entry report
    shop.settle()
    where = bar.value()
    reports.types_tile.eye.click()
    shop.settle()
    assert reports.ask.isVisible() and shop.window.focusWidget() is reports.ask_password_box
    assert reports.ask_title.text() == "Show the hidden figures: the boss types the password."
    assert reports.ask_yes_button.text() == "Show"
    assert fully_visible(shop.window, reports.ask_password_box)  # at the top of the page, in view
    reports.ask_yes_button.click()
    assert reports.ask_error.text() == "Type the password to show the figures."
    reports.ask_password_box.setText("1234")
    reports.ask_yes_button.click()
    assert reports.ask_error.text() == "That is not the password. Try again." and not reports.figures_shown
    reports.ask_password_box.setText(PASSWORD)
    QTest.keyClick(reports.ask_password_box, Qt.Key.Key_Return)
    shop.settle()
    shop.settle()
    assert reports.figures_shown and not reports.ask.isVisible()
    assert bar.value() == where  # back where it was
    assert reports.interest_tile.value.text().startswith("60,500") and not reports.interest_tile.eye.isVisible()
    assert reports.types_tile.text() == "ပုံမှန် 2 · ဘူး 1 · ထုပ် 0"
    assert [count.text() for count in reports.types_tile.counts.values()] == ["2", "1", "0"]
    assert table_rows(reports)[0] == ["ရွေး", "U Kyaw Min", "B-14 · ပုံမှန်", "27,500", "+200", "455,000", "–", "482,500"]
    assert table_rows(reports)[-1] == ["4 payments", "", "", "60,500", "−130", "1,005,000", "0", "1,065,500"]
    assert not reports.payments_eye.isVisible()
    assert reports.shown_note.isVisible() and reports.shown_note.text() == s.FIGURES_SHOWN
    assert shop.window.lock_button.isVisible()  # Lock hides them again


def test_the_figures_hide_again_when_reports_is_left_lock_is_pressed_or_after_5_minutes(shop):
    mockup_day(shop)
    reports = open_reports(shop)
    show_figures(shop, reports)
    shop.window.tab_bar.setCurrentIndex(0)  # left
    reports = open_reports(shop)
    assert not reports.figures_shown and reports.interest_tile.eye.isVisible() and table_rows(reports)[0][3] == "••••"
    assert not shop.window.lock_button.isVisible()
    show_figures(shop, reports, eye=reports.payments_eye)
    assert table_rows(reports)[0][3] == "27,500"
    shop.window.lock_button.click()  # Lock
    shop.settle()
    assert not reports.figures_shown and reports.payments_eye.isVisible() and not shop.window.lock_button.isVisible()
    assert table_rows(reports)[0][3:6] == ["••••"] * 3
    assert shop.window.reports.isVisible()  # Reports itself stays open
    show_figures(shop, reports)
    assert reports.hide_timer.isActive() and reports.hide_timer.interval() == 5 * 60 * 1000
    reports.hide_timer.timeout.emit()  # 5 minutes later
    shop.settle()
    assert not reports.figures_shown and table_rows(reports)[-1][3] == "••••" and not reports.shown_note.isVisible()
    assert not shop.window.lock_button.isVisible()


def test_export_to_excel_asks_for_the_password(shop, tmp_path, monkeypatch):
    mockup_day(shop)
    reports = open_reports(shop)
    asked = choose_file(monkeypatch, tmp_path / "day.xlsx")
    reports.export_button.click()
    assert reports.ask.isVisible() and asked == []  # not yet: the file has every figure
    assert reports.ask_title.text() == "Export to Excel: the file has every figure, so the boss types the password."
    reports.ask_cancel_button.click()
    assert not reports.ask.isVisible() and asked == [] and not (tmp_path / "day.xlsx").exists()
    reports.export_button.click()
    reports.ask_password_box.setText("1234")
    reports.ask_yes_button.click()
    assert reports.ask_error.text() == "That is not the password. Try again." and asked == []
    reports.ask_password_box.setText(PASSWORD)
    reports.ask_yes_button.click()
    assert len(asked) == 1 and (tmp_path / "day.xlsx").exists()
    assert not reports.figures_shown  # it exported; the screen keeps its figures hidden
    show_figures(shop, reports)
    reports.export_button.click()  # while the figures show, the boss has just typed it
    assert not reports.ask.isVisible() and len(asked) == 2


def test_excel_entry_report_marks_late_receipts_as_on_screen(shop, tmp_path):
    shop.repo.add_loans([
        NewLoan(TODAY, "W-1", "Daw Su Su", "Road", 300_000, "Gold ring", late_entry_day=TODAY + timedelta(days=2)),
        NewLoan(TODAY, "W-2", "U Mya", "Road", 500_000, "Gold chain"),
    ], late_reason="Date changed by the boss at Night entry")
    _, path = write(shop, tmp_path)
    sheet = load_workbook(path)["Entry report"]
    late, ordinary = find_row(sheet, "W-1 · Normal\nLate"), find_row(sheet, "W-2 · Normal")
    assert late[0].alignment.wrap_text and sheet.row_dimensions[late[0].row].height == 30  # "Late" under it
    assert not ordinary[0].alignment.wrap_text
    rich = load_workbook(path, rich_text=True)["Entry report"].cell(late[0].row, 1).value
    *_, block = rich
    assert str(block) == "Late" and block.font.b and block.font.color.rgb.endswith("7A3A05")  # bold, orange
    reports = open_reports(shop)
    assert entry_rows(reports)[0][:2] == ["W-1 · ပုံမှန်", "Late"]  # on screen in Burmese (Excel: English)


def test_everyone_sees_each_payment_without_its_interest(shop):
    """Changed 16 Nov 2026: the payments table shows for everyone. Interest, Rounding and Loan
    paid are dots, in each row and in the totals row; the Total column, and its total, show."""
    mockup_day(shop)
    reports = open_reports(shop)
    assert reports.payments_title.text() == "Payments today"
    assert reports.table.isVisible() and not reports.payments_empty.isVisible()
    headings = [heading for heading, _, _ in reports.table.columns]
    assert headings == ["Type", "Customer", "Item code", "Interest", "Rounding", "Loan paid", "Given out", "Total"]
    assert table_rows(reports) == [
        ["ရွေး", "U Kyaw Min", "B-14 · ပုံမှန်", "••••", "••••", "••••", "–", "482,500"],
        ["တိုးရှင်း", "Daw Myint Myint", "A-09 · ပုံမှန်", "••••", "••••", "••••", "–", "6,000"],
        ["ရင်းသွင်း", "U Aung Ko", "C-03 · ပုံမှန်", "••••", "••••", "••••", "–", "422,500"],
        ["ရွေး", "Ma Thida", "B-02 · ပုံမှန်", "••••", "••••", "••••", "–", "154,500"],
        ["4 payments", "", "", "••••", "••••", "••••", "0", "1,065,500"],
    ]
    # The filter buttons, with their counts, work for everyone.
    assert reports.filters.isVisible()
    assert [b.text() for b in reports.filters.buttons.values()] == [
        "All (4)", "ရွေး (2)", "တိုးရှင်း (1)", "ရင်းသွင်း (1)", "ထပ်ယူ (0)"
    ]
    reports.filters.buttons[TxType.REDEEM].click()
    assert table_rows(reports)[-1] == ["2 payments", "", "", "••••", "••••", "••••", "0", "637,000"]
    assert reports.payments_eye.isVisible() and not reports.figures_shown
    show_figures(shop, reports, eye=reports.payments_eye)  # the same as the tiles' eyes: everything shows
    assert table_rows(reports)[-1] == ["2 payments", "", "", "32,000", "+200", "605,000", "0", "637,000"]
    assert reports.interest_tile.value.text().startswith("60,500")


def test_the_forfeit_lists_show_only_after_the_boss_s_ok_and_hide_again_with_the_rest(shop):
    """11 Dec 2026: staff shouldn't see which items now belong to the shop. The lists are hidden
    like Reports' other hidden parts: the eye asks for the boss's OK, then they show with the rest
    until Reports is left, Lock is pressed or 5 minutes pass."""
    mockup_day(shop)
    reports = open_reports(shop)
    assert reports.soon_list.count() == 0 and reports.past_list.count() == 0  # not even made
    show_figures(shop, reports, reports.past_card.eye)
    assert "Daw Khin Mar · A-05 · ပုံမှန်" in visible_texts(reports.soon_card)
    assert any("Ko Min Thu" in text for text in visible_texts(reports.past_card))
    assert reports.interest_tile.value.text().startswith("60,500")  # with the rest
    assert not reports.soon_card.hidden_row.isVisible() and not reports.soon_card.eye.isVisible()
    shop.window.lock_button.click()  # Lock
    shop.settle()
    assert reports.soon_list.count() == 0 and reports.soon_card.hidden_row.isVisible()
    show_figures(shop, reports, reports.soon_card.eye)
    shop.open_tab(0)  # Reports is left
    reports = open_reports(shop)
    assert reports.past_list.count() == 0
    show_figures(shop, reports, reports.soon_card.eye)
    reports.hide_timer.timeout.emit()  # the 5 minutes are up
    shop.settle()
    assert reports.soon_list.count() == 0 and reports.past_card.hidden_row.isVisible()
