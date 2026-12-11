# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The boss's phones in the app (spec 6.12), part 3: once a phone is added, every place that
asked for the password asks his phone ("Use your phone"), with the password on the PC
behind "Type the password here instead". Until then, nothing changes (the other tests
check each place with the password, as before)."""
import time
from datetime import date, timedelta

import pytest
from helpers import PASSWORD, TODAY, Shop, add_app, app_approves
from PySide6.QtWidgets import QLabel
from test_lost_receipts import new_case, open_lost, with_loan
from test_phones_app import phone_rows
from test_reports import choose_file, mockup_day, open_reports

from pawnshop import night_draft, security
from pawnshop.repo import CaseStatus, NewLoan
from pawnshop.phone.signin import SigninError
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells
from pawnshop.ui.boss_screen import BossAsk
from pawnshop.ui.customer_screen import CustomerScreen


def boss_approves(shop, phone, panel):
    """In Boss OK the boss presses Approve, with his fingerprint, for the request the panel shows."""
    assert panel.isVisible() and panel.request is not None
    app_approves(shop.phones.signin, phone, panel.request.id)
    panel.poll()
    shop.settle()


@pytest.fixture
def phone(shop):
    return add_app(shop, "Samsung A54")


# ============================================================== no phone: as before


def test_nothing_changes_until_a_phone_is_added(shop):
    window = shop.window
    for index, gate in ((1, window.night_gate), (3, window.admin_gate), (4, window.history_gate)):
        window.tab_bar.setCurrentIndex(index)
        shop.settle()
        page = gate.lock_page
        assert page.password_input.isVisible() and page.unlock_button.isVisible()
        assert not page.phone_button.isVisible() and not page.boss_ok.panel.isVisible()
    admin = shop.open_tab(3)
    admin.show_section("password")
    assert admin.password.form.isVisible() and not admin.password.instead_button.isVisible()
    assert shop.phones.signin.requests == {} and phone_rows(shop.repo) == []  # nothing asked, nothing logged


# ============================================================== the locked tabs


def test_a_locked_tab_asks_the_phone_as_it_opens(shop, phone):
    window = shop.window
    for index, gate, name in ((1, window.night_gate, "Night entry"), (3, window.admin_gate, "Admin"),
                              (4, window.history_gate, "History")):
        window.tab_bar.setCurrentIndex(index)
        shop.settle()
        page = gate.lock_page
        panel = page.boss_ok.panel
        assert panel.isVisible() and panel.what.text() == f"Open {name}" and panel.clock.text() == "1:00"
        assert not page.password_field.isVisible() and not page.unlock_button.isVisible()
        assert page.hint.text() == "The boss approves on his phone."
        boss_approves(shop, phone, panel)
        assert gate.is_unlocked()
        window.tab_bar.setCurrentIndex(0)  # left: locked again
        shop.settle()
        assert not gate.is_unlocked()
    assert [what for what, _ in phone_rows(shop.repo)][-3:] == ["approved"] * 3

    window.tab_bar.setCurrentIndex(3)  # left while it waits: cancelled, not left waiting
    shop.settle()
    window.tab_bar.setCurrentIndex(0)
    shop.settle()
    assert phone_rows(shop.repo)[-1] == ("cancelled", {"action": "Open Admin"})

    admin = shop.open_tab(3)  # Lock pressed: asked again only when the boss presses "Use your phone"
    window.lock()
    shop.settle()
    page = window.admin_gate.lock_page
    assert page.phone_button.isVisible() and not page.boss_ok.panel.isVisible()
    page.phone_button.click()
    assert page.boss_ok.panel.isVisible() and not page.phone_button.isVisible()
    page.boss_ok.panel.stop_button.click()  # Stop asking: the button again
    assert page.phone_button.isVisible() and not page.boss_ok.panel.isVisible()
    assert admin is window.admin


def test_the_lock_pages_password_link_is_limited_and_logged(shop, phone):
    shop.window.tab_bar.setCurrentIndex(3)
    shop.settle()
    panel = shop.window.admin_gate.lock_page.boss_ok.panel
    panel.instead_button.click()
    panel.password_input.setText("wrong")
    panel.ok_button.click()
    assert panel.error.text() == "That is not the password. Try again." and not shop.window.admin_gate.is_unlocked()
    panel.password_input.setText(PASSWORD)
    panel.ok_button.click()
    shop.settle()
    assert shop.window.admin_gate.is_unlocked()
    assert phone_rows(shop.repo)[-2:] == [
        ("wrong_password", {"where": "PC", "action": "Open Admin"}),
        ("approved", {"action": "Open Admin", "how": "password on the PC"}),
    ]


def boss_banner(shop):
    """The Boss screen's "Waiting for your OK on your phone": (what is asked, time left), or None."""
    boss = shop.boss
    boss.show_ask()
    ask = boss.ask
    if not ask.isVisible():
        return None
    assert ask.title.text() == "Waiting for your OK on your phone"
    return ask.what.text(), ask.clock.text()


def test_the_boss_screen_shows_the_waiting_request_but_the_customer_screen_does_not(shop, phone):
    customer = CustomerScreen(shop.store)
    customer.show()
    window = shop.window
    assert shop.boss.isVisible() and boss_banner(shop) is None
    window.tab_bar.setCurrentIndex(4)  # History: the boss's phone is asked
    shop.settle()
    panel = window.history_gate.lock_page.boss_ok.panel
    start = time.perf_counter()
    while not shop.boss.ask.isVisible():  # the Boss screen's own timer, not the main window
        shop.qapp.processEvents()
        assert time.perf_counter() - start < 1, "the Boss screen did not show the request within a second"
    assert boss_banner(shop) == ("Open History", "1:00 left")
    shop.phone_clock.t += 15
    assert boss_banner(shop) == ("Open History", "0:45 left")
    assert not customer.findChildren(BossAsk)
    shown = " ".join(w.text() for w in customer.findChildren(QLabel))
    assert "OK" not in shown and "History" not in shown and "left" not in shown
    boss_approves(shop, phone, panel)  # approved: gone
    assert boss_banner(shop) is None

    window.tab_bar.setCurrentIndex(0)
    window.tab_bar.setCurrentIndex(3)
    shop.settle()
    page = window.admin_gate.lock_page
    panel = page.boss_ok.panel
    assert boss_banner(shop) == ("Open Admin", "1:00 left")
    shop.phones.signin.refuse(phone.token, panel.request.id)  # refused: gone
    assert boss_banner(shop) is None
    panel.again_button.click()
    assert boss_banner(shop) == ("Open Admin", "1:00 left")
    panel.stop_button.click()  # stopped: gone
    assert boss_banner(shop) is None
    page.phone_button.click()
    assert boss_banner(shop) == ("Open Admin", "1:00 left")
    shop.phone_clock.t += 60  # ran out: gone
    assert boss_banner(shop) is None
    customer.close()


# ============================================================== the places inside


def test_night_entrys_change_date_asks_the_phone_then_the_date(shop, phone):
    night = shop.open_tab(1)
    night.change_date_button.click()
    panel = night.date_ok.panel
    assert panel.isVisible() and panel.what.text() == "Change Night entry's date" and not night.date_ask.isVisible()
    boss_approves(shop, phone, panel)
    assert night.date_ask.isVisible() and not night.late_password_field.isVisible()
    night.late_date_input.edit.setText("17 Oct 2026")
    night.late_use_button.click()
    assert night.late and night.day == date(2026, 10, 17)
    night.change_date_button.click()  # every time: the approval was for that one change
    assert panel.isVisible() and not night.date_ask.isVisible()
    panel.stop_button.click()
    assert not panel.isVisible() and not night.date_ask.isVisible() and night.day == date(2026, 10, 17)


def test_reports_eye_and_export_ask_the_phone(shop, phone, tmp_path, monkeypatch):
    mockup_day(shop)
    reports = open_reports(shop)
    reports.interest_tile.eye.click()
    panel = reports.boss_ok.panel
    assert reports.ask.isVisible() and not reports.ask_row.isVisible()
    assert panel.isVisible() and panel.what.text() == "Show Reports' hidden figures"
    boss_approves(shop, phone, panel)
    assert reports.figures_shown and not reports.ask.isVisible()
    shop.window.lock()
    assert not reports.figures_shown
    asked = choose_file(monkeypatch, tmp_path / "day.xlsx")
    reports.export_button.click()
    assert panel.what.text() == "Export Reports to Excel" and asked == []
    boss_approves(shop, phone, panel)
    assert len(asked) == 1 and (tmp_path / "day.xlsx").exists() and not reports.figures_shown


def test_the_counters_special_rate_asks_the_phone_each_time(shop, phone):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-14", name="U Kyaw Min")
    c = shop.find(loan)
    c.special_switch.click()
    panel = c.special_ok.panel
    assert c.special_ask.isVisible() and not c.special_row.isVisible()
    # the screen names the loan by its first line: no item number before the money is in (24 Nov 2026)
    assert panel.what.text() == "Turn on the special rate · 10 Sep 2026 · 455,000 · U Kyaw Min"
    assert shop.phones.signin.asking().action == "Turn on the special rate · B-14 · U Kyaw Min"  # the boss's phone
    request = panel.request
    boss_approves(shop, phone, panel)
    assert shop.repo.get_loan(loan.id).special_rate and not c.special_ask.isVisible() and c.special_switch.on
    assert not shop.phones.signin.use(request.id)  # acted on once only
    entry = next(e for e in shop.repo.audit_entries() if e.what == "phone")
    assert entry.loan_id == loan.id and entry.old_value == "approved"  # in that loan's History too
    c.special_switch.click()
    assert panel.what.text() == "Turn off the special rate · 10 Sep 2026 · 455,000 · U Kyaw Min" and panel.request is not request


def test_the_change_log_names_the_loan_of_a_request_about_it(shop, phone):
    """Every row of a request about a loan names it in the Loan column, as other loan
    changes do: a wrong password, a failed fingerprint check, and how it ended."""
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-21", name="Daw Aye Aye")
    c = shop.find(loan)
    c.special_switch.click()
    panel = c.special_ok.panel
    panel.instead_button.click()
    panel.password_input.setText("wrong")
    panel.ok_button.click()
    signin = shop.phones.signin
    request = panel.request
    with pytest.raises(SigninError):  # not signed for this request: the check fails
        signin.approve_in_app(phone.token, request.id, phone.signature(request.id, b"another request's challenge"))
    boss_approves(shop, phone, panel)
    rows = [entry for entry in shop.repo.audit_entries() if entry.what == "phone"][:3]
    assert [entry.old_value for entry in rows] == ["approved", "check_failed", "wrong_password"]
    for entry in rows:
        assert entry.loan_id == loan.id
        assert log_cells(entry)[1].text == s.loan_label(s.item_label_en(entry), "Daw Aye Aye")  # the change log: English
    assert "B-21" in log_cells(rows[0])[1].text


def test_a_payment_past_the_1_year_date_is_allowed_on_the_phone(shop, phone):
    loan = shop.add_loan(date(2025, 9, 10), 455_000, code="K-07", name="U Mya")
    c = shop.find(loan)
    c.past_year.allow_button.click()
    panel = c.past_year.boss_ok.panel
    assert panel.isVisible() and not c.past_year.ask.isVisible() and not c.past_year.allow_button.isVisible()
    assert panel.what.text() == "Allow a payment past the 1-year date · 10 Sep 2025 · 455,000 · U Mya"  # no item number
    assert shop.phones.signin.asking().action == "Allow a payment past the 1-year date · K-07 · U Mya"
    boss_approves(shop, phone, panel)
    assert c.allowed_past_loan == loan.id and not panel.isVisible()
    assert c.past_year.notice.title.text().endswith("The boss allowed this payment.")


def test_an_add_money_is_cancelled_on_the_phone(shop, phone):
    loan = shop.add_loan(date(2026, 10, 1), 1_000_000, code="B-1", name="U Mya")
    c = shop.find(loan)
    c.mode_control.buttons["add_money"].click()
    c.added_input.set_value(500_000)
    c.pay_when.buttons["later"].click()
    c.main_button.click()
    shop.collect()
    c.next_customer()
    c.strip.expand()
    shop.settle()
    [card] = c.strip.cards
    card.cancel_button.click()
    panel = card.cancel_ok.panel
    assert panel.isVisible() and not card.cancel_ask.isVisible()
    # Not a second "Cancel" just below the boss's own Cancel of the Add money: they mean opposite things.
    assert panel.stop_button.text() == "Stop asking" and card.cancel_button.text().strip() == "Cancel"
    assert panel.what.text() == "Cancel the Add money · B-1 · U Mya · 500,000 Ks"
    boss_approves(shop, phone, panel)
    assert shop.repo.open_write_jobs() == []
    assert shop.repo.get_loan(loan.id).current_amount == 1_000_000
    [result] = c.strip.cards
    assert result.result_text.text().startswith("Add money cancelled for U Mya")


def test_lost_receipts_steps_ask_the_phone(shop, phone):
    case = shop.repo.open_lost_case(new_case(), today=TODAY)
    lost = open_lost(shop)
    lost.open_case(case.id)
    lost.not_found_button.click()
    assert not lost.not_found_password.holder.isVisible() and shop.window.focusWidget() is lost.not_found_yes
    lost.not_found_yes.click()
    panel = lost.not_found_ok.panel
    assert panel.isVisible() and panel.what.text() == "Close LR-1 as not found"
    boss_approves(shop, phone, panel)
    assert lost.case.status is CaseStatus.NOT_FOUND

    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    case = with_loan(shop.repo, loan)
    lost.open_case(case.id)
    lost.redeem_button.click()
    assert not lost.redeem_password.holder.isVisible()
    lost.redeem_yes.click()  # the tick first, as before
    panel = lost.redeem_ok.panel
    assert lost.redeem_error.text() == s.REDEEM_NEEDS_TICK and not panel.isVisible()
    lost.proof_checked_box.setChecked(True)
    lost.redeem_yes.click()
    assert panel.isVisible() and panel.what.text() == "Redeem LR-2 without the receipt · 482,500 Ks"
    boss_approves(shop, phone, panel)
    assert lost.done_card.isVisible() and shop.repo.get_lost_case(case.id).status is CaseStatus.REDEEMED


def test_admins_password_is_changed_on_the_phone_or_behind_the_link(shop, phone):
    admin = shop.open_tab(3)
    admin.show_section("password")
    section = admin.password
    assert section.phone_note.isVisible() and section.instead_button.isVisible()
    assert not section.form.isVisible() and not section.change_button.isVisible()
    section.instead_button.click()
    assert section.form.isVisible() and section.change_button.isVisible() and not section.instead_button.isVisible()
    section.new_input.setText("new-gold-77")
    section.repeat_input.setText("new-gold-77")
    for _ in range(4):
        section.current_input.setText("wrong")
        section.change_button.click()
        assert section.error.text() == s.CURRENT_PASSWORD_WRONG
    section.current_input.setText("wrong")
    section.change_button.click()
    assert section.error.text() == "Too many wrong passwords. Wait 60 seconds."
    shop.phone_clock.t += 61
    section.current_input.setText(PASSWORD)
    section.new_input.setText("new-gold-77")
    section.repeat_input.setText("new-gold-77")
    section.change_button.click()
    assert section.saved.text() == s.PASSWORD_CHANGED and shop.phones.storage.check_password("new-gold-77")
    password = next(e for e in shop.repo.audit_entries() if e.what == "password")
    assert password.reason == "Changed in Admin, typed on the PC"
    rows = [d for what, d in phone_rows(shop.repo) if what == "wrong_password"]
    assert rows == [{"where": "PC", "action": "Change the password"}] * 5
    assert not section.form.isVisible()  # back behind the link


# ============================================================== Boss OK


def test_the_password_is_changed_in_boss_ok_with_the_apps_rules(shop, phone):
    service = shop.phones

    def change(current, new, repeat):
        return phone.call("POST", "/app/change-password", {"current": current, "new": new, "repeat": repeat})

    assert change(PASSWORD, "abc", "abc") == (400, {"error": s.PASSWORD_TOO_SHORT.format(n=security.MIN_LENGTH),
                                                    "not_a_phone": False})
    assert change(PASSWORD, "new-gold-88", "new-gold-89") == (400, {"error": s.PASSWORDS_DIFFER, "not_a_phone": False})
    assert change("wrong", "new-gold-88", "new-gold-88")[1]["error"] == "That is not the password. Try again."
    assert change(PASSWORD, "new-gold-88", "new-gold-88") == (200, {"changed": True})
    assert shop.repo.password() is not None and service.storage.check_password("new-gold-88")
    entry = next(e for e in shop.repo.audit_entries() if e.what == "password")
    assert entry.reason == "Changed on the boss's phone (Samsung A54)"
    assert phone_rows(shop.repo)[-1] == ("wrong_password", {"where": "phone Samsung A54", "action": "change the password"})
    shop.window.tab_bar.setCurrentIndex(3)  # the PC's link takes the new one at once
    shop.settle()
    panel = shop.window.admin_gate.lock_page.boss_ok.panel
    panel.instead_button.click()
    panel.password_input.setText("new-gold-88")
    panel.ok_button.click()
    assert shop.window.admin_gate.is_unlocked()


def test_a_tab_the_app_opens_as_it_starts_asks_no_phone(tmp_path, qapp):
    """Night entry's unsaved list brought back opens its tab: the lock page waits for the
    boss to press "Use your phone", rather than asking a phone nobody is looking at."""
    first = Shop(tmp_path, qapp)
    add_app(first)
    first.close()
    entry = NewLoan(TODAY - timedelta(days=1), "B-16", "Daw Su Su", "89 Anawrahta Road", 500_000, "Gold chain")
    night_draft.save(tmp_path / "pawnshop_night_draft.json", [entry], TODAY - timedelta(days=1))
    shop = Shop(tmp_path, qapp)
    try:
        page = shop.window.night_gate.lock_page
        assert shop.window.pages.currentWidget() is shop.window.night_gate and page.phone_mode()
        assert page.phone_button.isVisible() and not page.boss_ok.panel.isVisible()
        assert shop.phones.signin.requests == {}
        page.phone_button.click()
        assert page.boss_ok.panel.isVisible() and page.boss_ok.panel.what.text() == "Open Night entry"
    finally:
        shop.close()
