# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Every notice in the app (the coloured boxes with an icon, a bold line and a line under
it) grows to fit its text, with its lines one under the other, at 1366 × 768 and on the
shop laptop at 93% (spec 6.11). Each is shown in its own place with its longest text."""
from datetime import date, timedelta

import pytest
from PySide6.QtWidgets import QFileDialog

from helpers import PASSWORD, TODAY, Shop, cut_off
from pawnshop import night_draft
from pawnshop import records as r
from pawnshop.repo import NewLoan, TxType
from pawnshop.ui.widgets import Notice
from test_night_entry import change_date

SIZES = [
    (1366, 690),  # 1366 × 768 less Windows 11's taskbar and title bar
    (1366, 728),  # 1366 × 768 less Windows 10's taskbar
    (1376, 697),  # the shop laptop, 1920 × 1080 at 150%, drawn at 93%
]
LOST = 5  # the tab


def problems(window):
    """What is cut off in the window, and any notice whose lines are drawn over each other."""
    found = cut_off(window)
    for notice in window.findChildren(Notice):
        if not notice.isVisible():
            continue
        if notice.body.isVisible() and notice.title.geometry().bottom() >= notice.body.geometry().top():
            found.append(f"notice {notice.text()[:40]!r}: its two lines overlap")
        if notice.height() < notice.heightForWidth(notice.width()) - 1:
            found.append(f"notice {notice.text()[:40]!r}: needs {notice.heightForWidth(notice.width())} high, has {notice.height()}")
    return found


class Looker:
    def __init__(self, shop, size):
        self.shop, self.size, self.found = shop, size, {}

    def check(self, state, shop=None):
        shop = shop or self.shop
        shop.settle()
        shop.settle()
        shown = [n.text() for n in shop.window.findChildren(Notice) if n.isVisible()]
        assert shown, f"{state}: no notice is showing"  # the state is really on screen
        self.found[state] = problems(shop.window)


def other_shop(folder, qapp, size, draft):
    """The app opening again with a Night entry list left from last night (`draft`: the
    entries, or text that is not a list at all)."""
    folder.mkdir()
    path = folder / "pawnshop_night_draft.json"
    if isinstance(draft, str):
        path.write_text(draft, encoding="utf-8")
    else:
        night_draft.save(path, draft, TODAY - timedelta(days=1))
    shop = Shop(folder, qapp)
    shop.window.resize(*size)
    return shop


def save_to(monkeypatch, path):
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args, **kwargs: (str(path), ""))


def counter_notices(look):
    shop = look.shop
    c = shop.counter
    c.search_button.click()
    look.check("Counter, type the date")
    c.date_input.set_value(date(2026, 9, 9))
    c.search_button.click()
    look.check("Counter, no loan from that day")
    c.amount_input.set_value(455_000)
    c.search_button.click()
    look.check("Counter, no loan for that first line")
    shop.store.set_go_live_date(date(2026, 9, 1), "Started using the app")
    c.date_input.set_value(date(2026, 8, 30))
    c.search_button.click()
    look.check("Counter, from before the app started")

    done = shop.add_loan(date(2026, 9, 10), 455_000, code="N-1", name="Daw Done")
    shop.repo.redeem(done.id, today=TODAY, expected_total=shop.repo.quote_redeem(done, TODAY).total)
    shop.find(done)
    look.check("Counter, done: nothing to collect")
    counting = shop.add_loan(date(2026, 9, 11), 455_000, code="N-2", name="Ko Counting")
    shop.store.send_to_count(counting.id, TxType.REDEEM, expected_total=shop.repo.quote_redeem(counting, TODAY).total)
    shop.find(counting)
    look.check("Counter, waiting to be counted")
    with_boss = shop.add_loan(date(2026, 9, 12), 455_000, code="N-3", name="U With Boss")
    shop.store.renew(with_boss.id, months_paid=1, expected_total=shop.repo.quote_renew(with_boss, TODAY, 1).total)
    shop.find(with_boss)
    look.check("Counter, the receipt is with the boss")
    c.mode_control.buttons["renew"].click()
    look.check("Counter, renew: the boss writes")
    large = shop.add_loan(date(2026, 9, 13), 15_000_000, code="N-4", name="ဒေါ်နီနီဝင်း")
    shop.find(large)
    c.mode_control.buttons["add_money"].click()
    c.added_input.set_value(9_000_000)
    c.pay_when.buttons["later"].click()
    look.check("Counter, add money: a very large amount")
    ahead = shop.add_loan(date(2026, 10, 5), 455_000, code="N-5", name="U Paid Ahead")
    total = shop.repo.quote_renew(ahead, TODAY, 1).total
    job = shop.store.renew(ahead.id, months_paid=1, expected_total=total).write_job  # paid until 5 Nov
    shop.store.give_back(job.id)
    shop.find(ahead)
    c.mode_control.buttons["add_money"].click()
    look.check("Counter, add money: paid ahead")
    c.next_customer()


def past_year_notices(look, tmp_path, qapp):
    """A shop with a loan from a year ago (the main one starts on 1 Sep 2026)."""
    folder = tmp_path / "past"
    folder.mkdir()
    shop = Shop(folder, qapp)
    shop.window.resize(*look.size)
    try:
        c = shop.counter
        shop.find(shop.add_loan(date(2025, 9, 10), 455_000, code="K-07", name="ဒေါ်နီနီဝင်း"))
        look.check("Counter, past its 1-year date", shop)
        c.past_year.allow_button.click()
        c.past_year.yes_button.click()  # no password: the red line under it
        look.check("Counter, past its 1-year date: the password", shop)
        c.past_year.password.setText(PASSWORD)
        c.past_year.yes_button.click()
        look.check("Counter, past its 1-year date: allowed", shop)
    finally:
        shop.close()


def export_notices(look, monkeypatch, tmp_path):
    shop = look.shop
    long_folder = tmp_path / "Pawn shop exports for the owner" / "November 2026, every day of the month"
    long_folder.mkdir(parents=True)
    reports = shop.open_tab(2)
    save_to(monkeypatch, long_folder / "reports.xlsx")
    reports.export()  # the boss's password first
    reports.ask_password_box.setText(PASSWORD)
    reports.ask_yes_button.click()
    look.check("Reports, exported")
    reports.interest_tile.eye.click()
    reports.ask_password_box.setText(PASSWORD)
    reports.ask_yes_button.click()
    look.check("Reports, every figure showing")
    history = shop.open_tab(4)
    save_to(monkeypatch, long_folder / "history.xlsx")
    history.export()
    look.check("History, exported")
    history.show_table(True)
    view = history.records
    save_to(monkeypatch, long_folder / "loans.xlsx")
    view.export()
    look.check("History table, exported")
    monkeypatch.setattr(r, "EXPORT_LIMIT", 0)
    view.export()
    look.check("History table, too many rows for Excel")
    history.show_table(False)


def lost_notices(look):
    shop = look.shop
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="L-1", name="U Mya")
    lost = shop.open_tab(LOST)
    lost.find_form.name_input.setText("U Mya")
    lost.find_form.address_input.setText("Pyay Road")
    lost.find_form.item_input.setText("Gold necklace")
    lost.search_timer.timeout.emit()
    next(card for card in lost.find_matches.cards if card.loan_id == loan.id).button.click()
    lost.save_case_button.click()
    case = lost.case
    look.check("Lost receipts, a case with its loan")
    lost.edit_button.click()
    look.check("Lost receipts, editing the case")
    lost.edit_no.click()
    lost.redeem_button.click()
    lost.redeem_yes.click()
    look.check("Lost receipts, redeem: tick the proof first")
    lost.proof_checked_box.click()
    lost.redeem_password.setText(PASSWORD)
    lost.redeem_yes.click()
    look.check("Lost receipts, redeemed: keep it pawned")
    lost.open_case(case.id)
    look.check("Lost receipts, a redeemed case")


def night_notices(look, tmp_path, qapp):
    entry = NewLoan(TODAY - timedelta(days=1), "W-1", "ဒေါ်နီနီဝင်း", "89 Anawrahta Road", 500_000, "Gold chain")
    shop = other_shop(tmp_path / "one", qapp, look.size, [entry])
    try:
        look.check("Night entry locked, 1 entry brought back", shop)
        shop.open_tab(1)
        look.check("Night entry, 1 entry brought back", shop)
        shop.night.save_button.click()
        look.check("Night entry, saved", shop)
        change_date(shop.night, date(2026, 10, 17))
        look.check("Night entry, late items", shop)
    finally:
        shop.close()
    shop = other_shop(tmp_path / "broken", qapp, look.size, "{ not a list")
    try:
        look.check("Night entry locked, the list could not be read", shop)
        shop.open_tab(1)
        look.check("Night entry, the list could not be read", shop)
    finally:
        shop.close()


@pytest.mark.parametrize("size", SIZES, ids=lambda size: f"{size[0]}x{size[1]}")
def test_no_notice_is_cut_off_or_drawn_over_itself(shop, size, monkeypatch, tmp_path, qapp):
    shop.window.resize(*size)
    shop.settle()
    look = Looker(shop, size)
    counter_notices(look)
    past_year_notices(look, tmp_path, qapp)
    export_notices(look, monkeypatch, tmp_path)
    lost_notices(look)
    night_notices(look, tmp_path, qapp)
    assert len(look.found) == 29  # every state was looked at
    assert {state: found for state, found in look.found.items() if found} == {}
