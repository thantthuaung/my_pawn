# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Reports (spec 6.5) and Excel export: the figures, the screen, and the file.

The sample day is the one in design/mockup/reports.html, so the numbers can be
checked against the mockup."""
from datetime import date, datetime, timedelta
from decimal import Decimal

import pytest
from openpyxl import load_workbook
from PySide6.QtWidgets import QApplication, QFileDialog

from helpers import TODAY, Shop, visible_texts
from pawnshop import export
from pawnshop.reports import day_report, totals
from pawnshop.repo import TxType
from pawnshop.ui import strings as s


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
    shop.add_loan(TODAY, 150_000, code="A-31", name="Daw Su Su")
    shop.add_loan(TODAY, 800_000, code="B-15", name="U Thein Naing")
    shop.add_loan(TODAY, 2_400_000, code="C-08", name="ဒေါ်နီနီဝင်း")
    shop.add_loan(date(2025, 11, 2), 250_000, code="A-05", name="Daw Khin Mar")
    shop.add_loan(date(2025, 11, 15), 700_000, code="C-11", name="U Soe Win")
    shop.add_loan(date(2025, 10, 3), 120_000, code="B-07", name="Ko Min Thu")
    shop.add_loan(date(2025, 10, 19), 90_000, code="A-14", name="Daw Aye Aye")


def open_reports(shop):
    return shop.open_tab(2)


def table_rows(reports):
    """Each row of the payments table as its texts (chips included)."""
    QApplication.processEvents()  # rows added to a shown table appear on the next event loop pass
    rows = []
    for index in range(reports.table.rows.count()):
        row = reports.table.rows.itemAt(index).widget()
        if row.isVisible():
            rows.append(visible_texts(row))
    return rows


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
    assert [loan.item_code for loan in report.forfeit_soon] == ["A-05", "C-11"]
    assert [loan.item_code for loan in report.past_forfeit] == ["B-07", "A-14"]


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
    assert reports.date_text.text() == "Wednesday, 21 October 2026"
    assert reports.interest_tile.text() == "60,500 Ks · From 4 payments · rounding −130 Ks"
    assert reports.loan_tile.text() == "1,005,000 Ks · 2 redeemed, 1 partial payment"
    assert reports.total_tile.text() == "1,065,500 Ks · Interest + loan money"
    assert reports.new_loans_tile.text() == "3,350,000 Ks · 3 loans from night entry"
    assert reports.payments_title.text() == "Payments today"
    assert [b.text() for b in reports.filters.buttons.values()] == [
        "All (4)", "Redeem (2)", "Renew (1)", "Partial (1)"
    ]
    assert table_rows(reports) == [
        ["Redeem", "U Kyaw Min", "B-14", "27,500", "+200", "455,000", "482,500"],
        ["Renew", "Daw Myint Myint", "A-09", "6,000", "−150", "–", "6,000"],
        ["Partial payment", "U Aung Ko", "C-03", "22,500", "−180", "400,000", "422,500"],
        ["Redeem", "Ma Thida", "B-02", "4,500", "–", "150,000", "154,500"],
        ["4 payments", "", "", "60,500", "−130", "1,005,000", "1,065,500"],
    ]
    soon = visible_texts(reports.soon_card)
    # Forfeited only from the day after the 1-year date (spec 10.5): 2 Nov 2026 -> 3 Nov, in 13 days.
    assert "Daw Khin Mar · A-05" in soon and "In 13 days" in soon and "In 26 days" in soon
    assert "250,000 Ks · 1-year date 2 Nov 2026 · can be forfeited from 3 Nov 2026" in soon
    past = visible_texts(reports.past_card)
    assert "Ko Min Thu · B-07" in past and "18 days past" in past and "2 days past" in past
    assert "120,000 Ks · 1-year date was 3 Oct 2026" in past
    assert not reports.forfeit_note.isVisible()


def test_a_loan_due_today_can_be_forfeited_tomorrow(shop):
    shop.add_loan(date(2025, 10, 21), 300_000, code="D-01", name="U Hla")  # 1-year date: today
    reports = open_reports(shop)
    assert [loan.item_code for loan in reports.report.forfeit_soon] == ["D-01"]
    assert reports.report.past_forfeit == []
    soon = visible_texts(reports.soon_card)
    assert "Tomorrow" in soon
    assert "300,000 Ks · 1-year date 21 Oct 2026 · can be forfeited from 22 Oct 2026" in soon


def test_filter_buttons_show_one_type_with_its_own_totals(shop):
    mockup_day(shop)
    reports = open_reports(shop)
    reports.filters.buttons[TxType.REDEEM].click()
    rows = table_rows(reports)
    assert [row[2] for row in rows[:-1]] == ["B-14", "B-02"]
    assert rows[-1] == ["2 payments", "", "", "32,000", "+200", "605,000", "637,000"]
    reports.filters.buttons[None].click()
    assert len(table_rows(reports)) == 5


def test_a_day_without_payments(shop):
    reports = open_reports(shop)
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
    assert table_rows(reports)[0][:3] == ["Redeem", "Ma Thida", "B-02"]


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
    reports.export_button.click()
    assert asked[0].endswith("pawnshop_report_2026-10-21.xlsx")
    saved = tmp_path / "day.xlsx"
    assert saved.exists()
    assert reports.notice.isVisible()
    assert reports.notice.title.text() == "Exported to Excel"
    assert str(saved) in reports.notice.body.text() and "Open it" in reports.notice.body.text()
    assert load_workbook(saved).sheetnames == ["Day report", "All loans"]


def test_the_export_folder_is_remembered_after_the_app_closes(shop, tmp_path, monkeypatch):
    folder = tmp_path / "usb"
    folder.mkdir()
    reports = open_reports(shop)
    choose_file(monkeypatch, folder / "report.xlsx")
    reports.export_button.click()
    assert shop.repo.get_setting("export_folder") == str(folder)
    assert [e.what for e in shop.repo.audit_entries()] == ["password"]  # the folder is not an Admin change
    again = Shop(tmp_path, shop.qapp)  # the app opened again
    try:
        asked = choose_file(monkeypatch, None)
        again.window.reports.export_button.click()
        assert asked == [str(folder / "pawnshop_report_2026-10-21.xlsx")]
    finally:
        again.close()


def test_a_missing_export_folder_falls_back_to_documents(shop, tmp_path, monkeypatch):
    shop.repo.remember("export_folder", str(tmp_path / "unplugged"))
    reports = open_reports(shop)
    asked = choose_file(monkeypatch, None)
    reports.export_button.click()
    assert not asked[0].startswith(str(tmp_path / "unplugged"))


def test_cancelling_the_export_saves_nothing(shop, tmp_path, monkeypatch):
    reports = open_reports(shop)
    choose_file(monkeypatch, None)
    reports.export_button.click()
    assert not reports.notice.isVisible()
    assert list(tmp_path.glob("*.xlsx")) == []


def test_a_failed_export_says_so(shop, tmp_path, monkeypatch):
    reports = open_reports(shop)
    choose_file(monkeypatch, tmp_path / "report.xlsx")

    def locked(*args, **kwargs):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(export, "write_report", locked)
    reports.export_button.click()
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


def test_excel_day_report(shop, tmp_path):
    mockup_day(shop)
    book, path = write(shop, tmp_path)
    sheet = book["Day report"]
    assert sheet["A1"].value == "Pawn shop report · Wednesday, 21 October 2026"
    assert sheet["A2"].value == "Exported 21 Oct 2026 21:30"
    interest = find_row(sheet, "Interest collected")
    assert interest[1].value == 60_500 and interest[1].number_format == "#,##0"
    assert find_row(sheet, "Net rounding")[1].value == -130
    assert find_row(sheet, "Total collected")[1].value == 1_065_500
    assert find_row(sheet, "New loans entered")[1].value == 3_350_000

    redeem = find_row(sheet, "Redeem")  # U Kyaw Min, the first payment
    assert [c.value for c in redeem[:8]] == ["Redeem", "U Kyaw Min", "B-14", 27_300, 27_500, 200, 455_000, 482_500]
    assert redeem[5].number_format == '+#,##0;"−"#,##0;"–"'  # shows +200
    assert redeem[9].value == pytest.approx(0.03) and redeem[9].number_format == "0%"
    renew = find_row(sheet, "Renew")
    assert renew[11].value == datetime(2026, 10, 21) and renew[11].number_format == "d mmm yyyy"
    total = find_row(sheet, "Total · 4 payments")
    assert [c.value for c in total[4:8]] == [60_500, -130, 1_005_000, 1_065_500]

    names = [row[1] for row in rows_of(sheet)]
    assert "ဒေါ်နီနီဝင်း" in names  # Burmese, as typed
    khin_mar = find_row(sheet, "Daw Khin Mar")
    assert khin_mar[4].value == datetime(2026, 11, 2)  # the 1-year date
    assert (khin_mar[5].value, khin_mar[6].value) == (datetime(2026, 11, 3), 13)  # can be forfeited from, days left
    assert find_row(sheet, "Ko Min Thu")[5].value == 18  # days past
    assert sheet.page_setup.orientation == "landscape"
    assert not list(tmp_path.glob("*.part"))  # nothing half written left behind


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
    kyaw = find_row(sheet, "B-14")
    assert kyaw[10].value == "Done" and kyaw[11].value == datetime(2026, 10, 21)
    assert kyaw[9].value is None  # a done loan has no 1-year date
    aung = find_row(sheet, "C-03")
    assert (aung[5].value, aung[6].value, aung[12].value) == (756_000, 356_000, "Yes")  # with the boss
    big = find_row(sheet, "C-08")
    assert big[7].value == pytest.approx(0.025) and big[7].number_format == "0.0%"


def test_excel_from_the_sample_database_says_so(shop, tmp_path):
    book, _ = write(shop, tmp_path, sample=True)
    sheet = book["Day report"]
    assert sheet["A2"].value == "SAMPLE DATA, not the shop's real loans"
    assert find_row(sheet, "No payments on this day.") is not None
