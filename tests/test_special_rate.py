# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The boss's special rate (spec 3.13)."""
import json
from datetime import date, datetime
from decimal import Decimal

import pytest
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from helpers import PASSWORD, TODAY, Shop, fully_visible, visible_texts
from pawnshop import calc, db, night_draft, records as r
from pawnshop.records import Filters, RecordList, Sort
from pawnshop.repo import ItemType, NewLoan, NotActive, Repo, Status, TxType
from pawnshop.ui import strings as s

LOANS = RecordList.LOANS
START = date(2026, 9, 10)  # 2 months owed on TODAY, 21 Oct 2026
SETTINGS = calc.RateSettings()


@pytest.fixture
def repo(tmp_path):
    conn = db.connect(tmp_path / "pawnshop.db")
    yield Repo(conn, now=lambda: datetime(2026, 10, 21, 10, 0))
    conn.close()


def add_loan(repo, amount=455_000, special=False, code="B-14", name="U Kyaw Min"):
    [loan] = repo.add_loans(
        [NewLoan(START, code, name, "12 Bogyoke Road", amount, "Necklace", ItemType.NORMAL, special)], "At night"
    )
    return loan


def audit(repo, what="special_rate"):
    return [(e.old_value, e.new_value, e.reason) for e in repo.audit_entries() if e.what == what]


# ================================================================= the rules


def test_the_special_rate_is_the_lower_setting_whatever_the_amount():
    assert calc.special_rate(SETTINGS) == Decimal("2.5")
    assert calc.special_rate(calc.RateSettings(Decimal("2"), Decimal("2.5"), 1)) == Decimal("2")
    assert calc.loan_rate(100_000, SETTINGS) == Decimal("3")
    assert calc.loan_rate(100_000, SETTINGS, special=True) == Decimal("2.5")
    assert calc.loan_rate(3_000_000, SETTINGS, special=True) == Decimal("2.5")


def test_a_partial_payment_keeps_the_special_rate_instead_of_picking_again():
    plain = calc.quote_partial(2_400_000, Decimal("2.5"), START, TODAY, 500_000, SETTINGS)
    assert (plain.new_rate, plain.rate_changed) == (Decimal("3"), True)  # 1,900,000: 3%
    special = calc.quote_partial(2_400_000, Decimal("2.5"), START, TODAY, 500_000, SETTINGS, special=True)
    assert (special.new_rate, special.rate_changed) == (Decimal("2.5"), False)
    assert special.total == plain.total  # this payment's interest is at the rate it already had


def test_switching_on_gives_the_lower_rate_and_it_is_logged(repo):
    loan = add_loan(repo)
    assert repo.set_special_rate(loan.id, True, "A good customer") is True
    fresh = repo.get_loan(loan.id)
    assert fresh.special_rate is True and fresh.current_rate == Decimal("2.5")
    assert audit(repo) == [("0", "1", "A good customer")]
    assert audit(repo, "current_rate") == [("3", "2.5", "A good customer")]


def test_it_applies_to_the_payment_being_made_now(repo):
    loan = add_loan(repo)
    assert repo.quote_redeem(loan, TODAY).total == 482_500  # 3%: 27,300 → 27,500
    repo.set_special_rate(loan.id, True)
    loan = repo.get_loan(loan.id)
    assert repo.quote_redeem(loan, TODAY).total == 478_000  # 2.5%: 22,750 → 23,000
    result = repo.redeem(loan.id, today=TODAY, expected_total=478_000)
    assert result.transaction.rate_used == Decimal("2.5")  # the rate actually used


def test_renewals_and_partial_payments_keep_it(repo):
    loan = add_loan(repo, 1_900_000, special=True)
    assert loan.current_rate == Decimal("2.5")
    quote = repo.quote_renew(loan, TODAY, 1)
    repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=quote.total)
    job = repo.open_write_jobs()[0]
    repo.give_back(job.id)
    fresh = repo.get_loan(loan.id)
    assert fresh.special_rate and fresh.current_rate == Decimal("2.5")

    quote = repo.quote_partial(fresh, TODAY, 500_000)
    assert quote.new_rate == Decimal("2.5") and not quote.rate_changed
    result = repo.partial_payment(fresh.id, today=TODAY, principal_paid=500_000, expected_total=quote.total)
    assert result.transaction.rate_used == Decimal("2.5")
    fresh = repo.get_loan(loan.id)
    assert (fresh.current_amount, fresh.current_rate, fresh.special_rate) == (1_400_000, Decimal("2.5"), True)


def test_a_partial_payment_takes_the_lower_setting_of_that_day(repo):
    loan = add_loan(repo, special=True)
    repo.set_rates(Decimal("3"), Decimal("2.4"), 2_000_000, "Lower for big loans")
    assert repo.get_loan(loan.id).current_rate == Decimal("2.5")  # stored on the loan, like any rate
    fresh = repo.get_loan(loan.id)
    quote = repo.quote_partial(fresh, TODAY, 55_000)
    repo.partial_payment(fresh.id, today=TODAY, principal_paid=55_000, expected_total=quote.total)
    assert repo.get_loan(loan.id).current_rate == Decimal("2.4")


def test_switching_off_picks_the_rate_again_from_the_amount(repo):
    small, big = add_loan(repo, special=True), add_loan(repo, 3_000_000, special=True, code="B-15")
    assert repo.set_special_rate(small.id, False, "No longer") is True
    assert repo.set_special_rate(big.id, False, "No longer") is True
    assert (repo.get_loan(small.id).special_rate, repo.get_loan(small.id).current_rate) == (False, Decimal("3"))
    assert repo.get_loan(big.id).current_rate == Decimal("2.5")
    # The small loan's rate changed (its own row); the big loan's did not.
    assert audit(repo, "current_rate") == [("2.5", "3", "No longer")]
    assert audit(repo)[:2] == [("1", "0", "No longer"), ("1", "0", "No longer")]


def test_it_is_only_for_a_loan_still_open_and_only_when_it_changes(repo):
    loan = add_loan(repo)
    assert repo.set_special_rate(loan.id, False) is False  # already off
    assert audit(repo) == []
    repo.redeem(loan.id, today=TODAY, expected_total=482_500)
    with pytest.raises(NotActive):
        repo.set_special_rate(loan.id, True)


def test_a_new_loan_with_it_on_is_logged_and_one_without_is_not(repo):
    plain = add_loan(repo)
    special = add_loan(repo, special=True, code="B-15")
    assert plain.current_rate == Decimal("3") and special.current_rate == Decimal("2.5")
    assert special.special_rate is True and plain.special_rate is False
    assert [e.loan_id for e in repo.audit_entries() if e.what == "special_rate"] == [special.id]
    assert audit(repo) == [("0", "1", "At night")]
    pawn = repo.transactions_for_loan(special.id)[0]
    assert pawn.rate_used == Decimal("2.5")


def test_the_change_log_reads_in_words():
    assert s.change_text("special_rate", "0", "1") == "Special rate: Off → On"
    assert s.change_text("special_rate", "1", "0") == "Special rate: On → Off"


# ============================================================ on the Counter


def press_switch(shop, password=PASSWORD):
    c = shop.counter
    c.special_switch.click()
    shop.settle()
    c.special_password.setText(password)
    c.special_yes_button.click()
    shop.settle()


def test_the_switch_needs_the_password_every_time(shop):
    loan = shop.add_loan(START, 455_000)
    c = shop.find(loan)
    assert c.special_switch.isVisible() and not c.special_switch.on
    assert not c.special_ask.isVisible()

    c.special_switch.click()  # pressing it changes nothing yet
    shop.settle()
    assert c.special_ask.isVisible() and not shop.repo.get_loan(loan.id).special_rate
    assert c.special_ask_title.text() == "Boss password to turn the special rate on"
    assert c.special_yes_button.text() == "Turn on"
    assert shop.window.focusWidget() is c.special_password

    c.special_yes_button.click()  # nothing typed
    shop.settle()
    assert "Type the boss password." in visible_texts(c.special_ask)
    c.special_password.setText("wrong")
    c.special_yes_button.click()
    shop.settle()
    assert c.special_error.isVisible() and c.special_password.text() == ""
    assert not shop.repo.get_loan(loan.id).special_rate
    assert audit(shop.repo) == []

    c.special_password.setText(PASSWORD)
    c.special_yes_button.click()
    shop.settle()
    assert shop.repo.get_loan(loan.id).special_rate
    assert c.special_switch.on and not c.special_ask.isVisible()
    assert c.special_password.text() == ""  # never left in the box
    assert shop.window.focusWidget() is c.special_switch

    c.special_switch.click()  # and again to turn it off
    shop.settle()
    assert c.special_ask.isVisible()
    assert c.special_ask_title.text() == "Boss password to turn the special rate off"
    assert c.special_yes_button.text() == "Turn off"
    QTest.keyClicks(c.special_password, PASSWORD)
    QTest.keyClick(c.special_password, Qt.Key.Key_Return)
    shop.settle()
    assert not shop.repo.get_loan(loan.id).special_rate and not c.special_switch.on
    assert [row[:2] for row in audit(shop.repo)] == [("1", "0"), ("0", "1")]
    assert all(row[2] == s.SPECIAL_REASON_COUNTER for row in audit(shop.repo))


def test_cancel_leaves_it_as_it_was(shop):
    loan = shop.add_loan(START, 455_000)
    c = shop.find(loan)
    c.special_switch.click()
    shop.settle()
    c.special_password.setText(PASSWORD)
    c.special_cancel_button.click()
    shop.settle()
    assert not c.special_ask.isVisible() and c.special_password.text() == ""
    assert not shop.repo.get_loan(loan.id).special_rate


def test_the_page_stays_where_it_was_after_the_switch(shop):
    c = shop.find(shop.add_loan(START, 455_000))
    press_switch(shop)
    assert c.loan_scroll.verticalScrollBar().value() == 0
    assert fully_visible(shop.window, c.sum_name)  # the top of the page (no item number before the money is in)


def test_the_figures_follow_at_once_and_the_chip_shows(shop):
    loan = shop.add_loan(START, 455_000)
    c = shop.find(loan)
    assert c.total_value.text() == "482,500"
    assert "Special 2.5%" not in visible_texts(c.summary_card)
    press_switch(shop)
    assert c.total_value.text() == "478,000"
    assert c.tile_rate.value.text() == "2.5%" and c.tile_rate.detail.text() == "Special rate"
    assert "Special 2.5%" in visible_texts(c.summary_card)
    assert "Special 2.5%" in visible_texts(c.result_cards[0])  # staff see it in the search too
    assert "Active" in visible_texts(c.result_cards[0])
    shop.collect()
    redeem = shop.repo.transactions_for_loan(loan.id)[-1]
    assert (redeem.total_paid, redeem.rate_used) == (478_000, Decimal("2.5"))


def test_staff_see_the_chip_and_cant_change_it_without_the_password(shop):
    loan = add_loan(shop.repo, special=True)
    c = shop.find(loan)
    assert "Special 2.5%" in visible_texts(c.summary_card)
    assert c.special_switch.on
    c.special_switch.click()
    shop.settle()
    c.special_password.setText("1234")
    c.special_yes_button.click()
    shop.settle()
    assert shop.repo.get_loan(loan.id).special_rate


def test_it_shows_on_open_loans_only(shop):
    loan = add_loan(shop.repo, special=True)
    shop.repo.redeem(loan.id, today=TODAY, expected_total=shop.repo.quote_redeem(loan, TODAY).total)
    c = shop.find(loan)
    assert not c.special_switch.isVisible()
    assert "Special 2.5%" not in visible_texts(c.summary_card)


def test_it_can_be_reached_and_used_with_the_keyboard(shop):
    c = shop.find(shop.add_loan(START, 455_000))
    shop.window.activateWindow()
    c.special_switch.setFocus()
    shop.settle()
    QTest.keyClick(c.special_switch, Qt.Key.Key_Space)
    shop.settle()
    assert shop.window.focusWidget() is c.special_password


def test_a_partial_payment_on_screen_keeps_it(shop):
    loan = add_loan(shop.repo, 2_400_000, special=True)
    c = shop.find(loan)
    c.mode_control.buttons["partial"].click()
    QTest.keyClicks(c.payoff_input, "500000")
    shop.settle()
    assert c.r_new_amount.value.text() == "1,900,000 Ks at 2.5%"
    assert not c.rate_warning_holder.isVisible()


def test_admin_fills_in_the_special_rate_for_a_new_amount(shop):
    loan = add_loan(shop.repo, special=True)
    admin = shop.open_tab(3)
    admin.edit.show_loan(loan)
    shop.settle()
    admin.edit.current_input.set_value(100_000)
    QTest.keyClicks(admin.edit.current_input, "0")  # typed, so it fills in the rate
    shop.settle()
    assert admin.edit.rate_input.text() == "2.5"
    assert "special rate" in admin.edit.rate_hint.text()


def test_the_change_log_shows_the_switch(shop):
    shop.find(shop.add_loan(START, 455_000))
    press_switch(shop)
    admin = shop.open_tab(3)
    admin.show_section("log")
    shop.settle()
    shown = visible_texts(admin.change_log)
    assert "Special rate" in shown and "Off → On" in shown and "3% → 2.5%" in shown


# ============================================================ at Night entry


def type_line(night, amount="500,000"):
    night.name_input.setText("Daw Su Su")
    night.address_input.setText("89 Anawrahta Road")
    night.amount_input.setText(amount)
    night.amount_input.value_changed.emit()
    night.description_input.setText("Gold chain")


def test_night_entry_has_the_same_switch_with_no_second_password(shop):
    night = shop.open_tab(1)
    assert night.special_switch.isVisible() and not night.special_switch.on
    type_line(night)
    assert night.rate_chip.text() == "3% · 2,000,000 or less"
    night.special_switch.click()
    shop.settle()
    assert night.special_switch.on
    assert night.rate_chip.text() == "2.5% · Special rate"
    night.add()
    shop.settle()
    assert night.entries[0].special_rate is True
    assert "Special 2.5%" in visible_texts(night.table)
    assert not night.special_switch.on  # off again for the next line
    assert night.rate_chip.text() == "Rate is set from the amount"
    night.save()
    shop.settle()
    [loan] = shop.repo.all_loans()
    assert loan.special_rate and loan.current_rate == Decimal("2.5")
    assert audit(shop.repo) == [("0", "1", s.SPECIAL_REASON_NIGHT)]


def test_editing_a_line_shows_its_switch(shop):
    night = shop.open_tab(1)
    type_line(night)
    night.special_switch.click()
    night.add()
    type_line(night)
    night.add()
    night.edit(0)
    shop.settle()
    assert night.special_switch.on and night.rate_chip.text() == "2.5% · Special rate"
    night.special_switch.click()  # the boss changes it back
    night.add()
    shop.settle()
    assert night.entries[0].special_rate is False
    assert "Special 2.5%" not in visible_texts(night.table)


def test_the_unsaved_list_keeps_the_switch(tmp_path, qapp):
    shop = Shop(tmp_path, qapp)
    night = shop.open_tab(1)
    type_line(night)
    night.special_switch.click()
    night.add()
    kept = list(night.entries)
    shop.night.entries.clear()  # as Shop.close would, but the file stays
    shop.window.close()
    shop.boss.close()
    shop.conn.close()
    assert night_draft.load(shop.draft_path).entries == kept
    assert kept[0].special_rate is True


def test_a_list_from_before_this_version_is_off(tmp_path):
    path = tmp_path / "draft.json"
    night_draft.save(path, [NewLoan(TODAY, "W-1", "A", "B", 500_000, "C")], TODAY)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["version"] = 2
    del data["entries"][0]["special_rate"]
    path.write_text(json.dumps(data), encoding="utf-8")
    assert night_draft.load(path).entries[0].special_rate is False


# ============================================================ in the Table


def test_the_table_filter_finds_the_special_loans(repo):
    plain, special = add_loan(repo), add_loan(repo, special=True, code="B-15", name="Daw Hnin Wai")
    add_loan(repo, special=True, code="B-16", name="Ko Zaw Lin")
    repo.redeem(special.id, today=TODAY, expected_total=repo.quote_redeem(special, TODAY).total)
    found = r.counts(repo, LOANS, Filters())
    assert found.total() == 3 and found.only_special().total() == 2
    assert found.only_special().by_choice()[Status.DONE] == 1
    for ordered in (True, False):
        rows = r.page(repo, LOANS, Filters(special=True), r.NEWEST_FIRST, ordered=ordered)
        assert plain.id not in [row.record.id for row in rows] and len(rows) == 2
        searched = r.page(repo, LOANS, Filters(special=True, text="Hnin"), r.NEWEST_FIRST, ordered=ordered)
        assert [row.record.id for row in searched] == [special.id]
        day = r.page(repo, LOANS, Filters(TODAY, TODAY, special=True), r.NEWEST_FIRST, ordered=ordered)
        assert day == []
    assert r.counts(repo, LOANS, Filters(text="Hnin")).only_special().total() == 1
    assert r.counts(repo, RecordList.PAYMENTS, Filters()).only_special().total() == 0


def test_every_order_with_the_filter_reads_an_index_never_the_whole_table(repo):
    add_loan(repo, special=True)
    add_loan(repo, code="B-15")
    filters = [
        Filters(special=True), Filters(special=True, text="mya"), Filters(START, TODAY, special=True),
        Filters(START, TODAY, Status.ACTIVE, "mya", ItemType.NORMAL, True),
    ]

    def steps(sql, params):
        return [row[3] for row in repo.conn.execute(f"EXPLAIN QUERY PLAN {sql}", params)]

    for column in range(len(r.COLUMNS[LOANS])):
        for f in filters:
            for ordered in (True, False):
                plan = steps(*r.page_query(LOANS, f, Sort(column, False), None, 200, ordered))
                assert not [step for step in plan if step.startswith("SCAN loans") and "INDEX" not in step], plan
                if not ordered:  # found through the index of just the special loans
                    assert any("idx_loans_special" in step for step in plan), plan
    for f in filters:
        plan = " ".join(steps(*r.counts_query(LOANS, f)))
        assert "COVERING INDEX idx_loans_special" in plan


def test_the_table_has_the_filter_for_loans_only(shop):
    add_loan(shop.repo, special=True)
    add_loan(shop.repo, code="B-15", name="Daw Hnin Wai")
    history = shop.open_tab(4)
    history.view_switch.buttons[True].click()
    shop.settle()
    view = history.records
    assert [b.text() for b in view.rates.buttons.values()] == ["All rates (2)", "Special rate (1)"]
    assert view.total() == 2

    view.rates.buttons[True].click()
    shop.settle()
    assert view.total() == 1
    assert view.model.cells[0][2] == "U Kyaw Min"
    assert [b.text() for b in view.choices.buttons.values()][:2] == ["All (1)", "Active (1)"]  # among the special ones
    assert [b.text() for b in view.rates.buttons.values()] == ["All rates (2)", "Special rate (1)"]
    assert "Special rate" in s.records_filter_text(None, None, None, "", None, True)

    view.lists.buttons[RecordList.PAYMENTS].click()
    shop.settle()
    assert not view.rates.isVisible() and view.total() == 2  # both pawns


def test_the_switch_is_a_change_in_the_history_diary(repo):
    from pawnshop.history import day_events

    loan = add_loan(repo)
    repo.set_special_rate(loan.id, True, "Why")
    texts = [str(change) for event in day_events(repo, TODAY) for change in getattr(event, "changes", ())]
    assert any("special_rate" in text for text in texts)


def test_the_payment_keeps_the_rate_after_it_is_switched_off(repo):
    loan = add_loan(repo, special=True)
    quote = repo.quote_renew(loan, TODAY, 1)
    repo.renew(loan.id, today=TODAY, months_paid=1, expected_total=quote.total)
    repo.give_back(repo.open_write_jobs()[0].id)
    repo.set_special_rate(loan.id, False, "No longer")
    renew = [t for t in repo.transactions_for_loan(loan.id) if t.type is TxType.RENEW][0]
    assert renew.rate_used == Decimal("2.5")
    assert repo.get_loan(loan.id).current_rate == Decimal("3")
