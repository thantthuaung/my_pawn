# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Lost receipts (spec 3.10): a case for each customer who lost a receipt, from
the first visit until it is redeemed with proof, or closed."""
import sqlite3
from datetime import date, datetime, timedelta

import pytest
from openpyxl import load_workbook
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from helpers import PASSWORD, TODAY, visible_texts
from pawnshop import db, export
from pawnshop.history import EventKind, day_events, filter_events, loan_events, search_all_days
from pawnshop.lost import Candidate, Hit, address_words, candidates, name_words, possible_matches
from pawnshop.reports import day_report
from pawnshop.repo import (
    CaseStatus,
    CaseStep,
    InvalidInput,
    NewLoan,
    NewLostCase,
    NotActive,
    Proof,
    QuoteChanged,
    ReportedLost,
    Repo,
    Status,
    Told,
)
from pawnshop.ui import strings as s
from pawnshop.ui.counter import loan_chips

LOST = 5  # the tab
NEXT_WEEK = TODAY + timedelta(days=7)
ID_NUMBER = "12/KaMaYa(N)123456"
HIDDEN_ID = "12/KaMaYa(N)••••56"  # on the screens without a password


@pytest.fixture
def repo(tmp_path):
    conn = db.connect(tmp_path / "pawnshop.db")
    yield Repo(conn, now=lambda: datetime(2026, 10, 21, 10, 0))
    conn.close()


def add_loan(repo, pawn_date=date(2026, 9, 10), amount=455_000, code="B-19", name="U Mya",
             address="No. 34, Pyay Road, Kamayut"):
    [loan] = repo.add_loans([NewLoan(pawn_date, code, name, address, amount, "Gold necklace, 1 kyattha")])
    return loan


def new_case(name="U Mya", address="Pyay Road", told=Told(original_amount=455_000), loan=None, come_back=NEXT_WEEK,
             phone=None):
    return NewLostCase(name, address, phone, told, come_back, loan)


def proof(id_name="U Mya", reason=None, letter=date(2026, 10, 19), signed=True):
    return Proof(id_name, ID_NUMBER, "U Tin Maung", "Ward 5, Kamayut", letter, signed, reason)


def ready_to_redeem(repo, loan):
    case = repo.open_lost_case(new_case(loan=loan.id), today=TODAY)
    return repo.record_lost_proof(case.id, proof(), today=TODAY)


# ============================================================== the rules


def test_case_numbers_run_on_and_are_never_given_twice(repo):
    first = repo.open_lost_case(new_case(), today=TODAY)
    second = repo.open_lost_case(new_case(name="Ko Thura"), today=TODAY)
    assert (first.number, second.number) == ("LR-1", "LR-2")
    assert repo.next_lost_case_number() == 3
    repo.close_lost_case(second.id, CaseStatus.RECEIPT_FOUND)
    assert repo.open_lost_case(new_case(), today=TODAY).number == "LR-3"


def test_a_new_case_needs_a_name_an_address_and_a_come_back_day_from_today(repo):
    with pytest.raises(InvalidInput):
        repo.open_lost_case(new_case(name=" "), today=TODAY)
    with pytest.raises(InvalidInput):
        repo.open_lost_case(new_case(address=""), today=TODAY)
    with pytest.raises(InvalidInput, match="before today"):
        repo.open_lost_case(new_case(come_back=TODAY - timedelta(days=1)), today=TODAY)
    with pytest.raises(InvalidInput, match="after today"):
        repo.open_lost_case(new_case(told=Told(original_date=TODAY + timedelta(days=1))), today=TODAY)
    case = repo.open_lost_case(new_case(phone="09 450 123 456", come_back=TODAY), today=TODAY)
    assert (case.status, case.loan_id, case.phone, case.told.original_amount) == (
        CaseStatus.SEARCHING, None, "09 450 123 456", 455_000
    )
    assert case.due(TODAY) and not case.due(TODAY - timedelta(days=1))
    assert [step.step for step in repo.lost_steps(case.id)] == [CaseStep.OPENED]
    assert repo.lost_cases_due(TODAY) == [case]


def test_linking_the_loan_blocks_its_receipt_at_the_counter(repo):
    loan = add_loan(repo)
    case = repo.open_lost_case(new_case(loan=loan.id), today=TODAY)
    assert case.status is CaseStatus.FOUND
    assert [(step.step, step.loan_id) for step in repo.lost_steps(case.id)] == [
        (CaseStep.OPENED, None), (CaseStep.LINKED, loan.id)
    ]
    loan = repo.get_loan(loan.id)
    assert loan.reported_lost and loan.lost_case_number == "LR-1"
    assert loan_chips(loan) == [("Receipt reported lost (LR-1)", "danger")]
    with pytest.raises(ReportedLost):
        repo.redeem(loan.id, today=TODAY, expected_total=482_500)
    with pytest.raises(ReportedLost):
        repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=27_500)
    with pytest.raises(ReportedLost):
        repo.partial_payment(loan.id, today=TODAY, principal_paid=100_000, expected_total=127_500)
    assert repo.transactions_for_loan(loan.id)[-1].type == "pawn"  # nothing was saved


def test_a_loan_is_in_one_open_case_at_most_and_only_active_loans_are_linked(repo):
    loan = add_loan(repo)
    repo.open_lost_case(new_case(loan=loan.id), today=TODAY)
    other = repo.open_lost_case(new_case(name="Daw Mya"), today=TODAY)
    with pytest.raises(ReportedLost):
        repo.link_lost_case(other.id, loan.id)
    done = add_loan(repo, code="B-20")
    repo.redeem(done.id, today=TODAY, expected_total=482_500)
    with pytest.raises(NotActive):
        repo.link_lost_case(other.id, done.id)
    assert repo.get_lost_case(other.id).status is CaseStatus.SEARCHING
    free = add_loan(repo, code="B-21")
    assert repo.link_lost_case(other.id, free.id).status is CaseStatus.FOUND
    with pytest.raises(InvalidInput, match="already has its loan"):
        repo.link_lost_case(other.id, add_loan(repo, code="B-22").id)


def test_a_visit_keeps_a_note_and_the_next_come_back_day(repo):
    case = repo.open_lost_case(new_case(come_back=TODAY), today=TODAY)
    with pytest.raises(InvalidInput):
        repo.add_lost_visit(case.id, "  ", NEXT_WEEK, today=TODAY)
    case = repo.add_lost_visit(case.id, "Came back. Still lost.", NEXT_WEEK, today=TODAY)
    assert case.come_back_on == NEXT_WEEK and not case.due(TODAY)
    step = repo.lost_steps(case.id)[-1]
    assert (step.step, step.note, step.come_back_on) == (CaseStep.VISIT, "Came back. Still lost.", NEXT_WEEK)


def test_receipt_found_closes_the_case_and_frees_the_loan(repo):
    loan = add_loan(repo)
    case = repo.open_lost_case(new_case(loan=loan.id), today=TODAY)
    case = repo.close_lost_case(case.id, CaseStatus.RECEIPT_FOUND)
    assert not case.is_open and case.closed_at == "2026-10-21 10:00:00"
    loan = repo.get_loan(loan.id)
    assert not loan.reported_lost and loan_chips(loan) == [("Active", "active")]
    repo.redeem(loan.id, today=TODAY, expected_total=482_500)  # the Counter works again
    with pytest.raises(InvalidInput, match="closed"):
        repo.add_lost_visit(case.id, "Too late", NEXT_WEEK, today=TODAY)


def test_not_found_is_only_for_a_case_without_a_loan(repo):
    loan = add_loan(repo)
    with_loan = repo.open_lost_case(new_case(loan=loan.id), today=TODAY)
    with pytest.raises(InvalidInput, match="not found"):
        repo.close_lost_case(with_loan.id, CaseStatus.NOT_FOUND)
    without = repo.open_lost_case(new_case(name="U Hla Win"), today=TODAY)
    assert repo.close_lost_case(without.id, CaseStatus.NOT_FOUND).status is CaseStatus.NOT_FOUND
    with pytest.raises(InvalidInput):
        repo.close_lost_case(with_loan.id, CaseStatus.REDEEMED)  # only through the redeem


def test_proof_needs_the_loan_every_detail_and_the_signature(repo):
    searching = repo.open_lost_case(new_case(), today=TODAY)
    with pytest.raises(InvalidInput, match="needs its loan"):
        repo.record_lost_proof(searching.id, proof(), today=TODAY)
    loan = add_loan(repo)
    case = repo.open_lost_case(new_case(loan=loan.id), today=TODAY)
    with pytest.raises(InvalidInput):
        repo.record_lost_proof(case.id, proof(signed=False), today=TODAY)
    with pytest.raises(InvalidInput, match="after today"):
        repo.record_lost_proof(case.id, proof(letter=TODAY + timedelta(days=1)), today=TODAY)
    with pytest.raises(InvalidInput):
        repo.record_lost_proof(case.id, Proof("U Mya", "", "U Tin Maung", "Ward 5", TODAY, True), today=TODAY)
    assert repo.get_lost_case(case.id).status is CaseStatus.FOUND
    case = repo.record_lost_proof(case.id, proof(id_name=" u  MYA ", reason="ignored"), today=TODAY)
    assert case.status is CaseStatus.PROOF
    assert case.proof.id_name == "u  MYA" and case.proof.name_reason is None  # the same name: no reason kept
    with pytest.raises(InvalidInput, match="once"):
        repo.record_lost_proof(case.id, proof(), today=TODAY)


def test_another_name_on_the_id_card_needs_a_reason(repo):
    loan = add_loan(repo)
    case = repo.open_lost_case(new_case(loan=loan.id), today=TODAY)
    with pytest.raises(InvalidInput, match="reason"):
        repo.record_lost_proof(case.id, proof(id_name="Daw Hla Hla"), today=TODAY)
    case = repo.record_lost_proof(case.id, proof(id_name="Daw Hla Hla", reason="His wife; he is in hospital"), today=TODAY)
    assert case.proof.name_reason == "His wife; he is in hospital"


def test_redeem_without_receipt_is_a_normal_redeem_saved_with_the_case(repo):
    loan = add_loan(repo)  # 455,000 from 10 Sep 2026: 482,500 on 21 Oct (spec scenario 1)
    searching = repo.open_lost_case(new_case(), today=TODAY)
    with pytest.raises(InvalidInput, match="proof first"):
        repo.redeem_without_receipt(searching.id, today=TODAY, expected_total=482_500)
    case = ready_to_redeem(repo, loan)
    with pytest.raises(QuoteChanged):
        repo.redeem_without_receipt(case.id, today=TODAY, expected_total=480_000)
    assert repo.get_lost_case(case.id).status is CaseStatus.PROOF
    result = repo.redeem_without_receipt(case.id, today=TODAY, expected_total=482_500)
    t = result.transaction
    assert (t.type, t.total_paid, t.interest_collected, t.principal_paid) == ("redeem", 482_500, 27_500, 455_000)
    case = repo.get_lost_case(case.id)
    assert (case.status, case.transaction_id, case.is_open) == (CaseStatus.REDEEMED, t.id, False)
    loan = repo.get_loan(loan.id)
    assert loan.status is Status.DONE and loan.redeemed_without_receipt and not loan.reported_lost
    assert loan_chips(loan) == [("Done · no receipt", "done")]
    assert [step.step for step in repo.lost_steps(case.id)][-2:] == [CaseStep.PROOF, CaseStep.REDEEMED]


def test_redeem_without_receipt_closes_a_receipt_left_with_the_boss(repo):
    loan = add_loan(repo)
    job = repo.renew(loan.id, today=date(2026, 10, 10), months_paid=1, expected_total=13_500).write_job
    case = ready_to_redeem(repo, loan)
    quote = repo.quote_redeem(repo.get_loan(loan.id), TODAY)
    result = repo.redeem_without_receipt(case.id, today=TODAY, expected_total=quote.total)
    assert [closed.id for closed in result.closed_jobs] == [job.id]
    assert repo.open_write_jobs() == []


def test_case_steps_are_never_changed_or_deleted(repo):
    case = repo.open_lost_case(new_case(), today=TODAY)
    for sql in ("UPDATE lost_case_steps SET note = 'x'", "DELETE FROM lost_case_steps"):
        with pytest.raises(sqlite3.IntegrityError):
            repo.conn.execute(sql)
    assert len(repo.lost_steps(case.id)) == 1


def test_admins_old_receipt_lost_marks_become_closed_cases(tmp_path):
    """Upgrading a version-3 database: each loan marked "Receipt lost" in Admin is now a
    closed case (nothing blocked), with its note; the two old columns are gone."""
    path = tmp_path / "pawnshop.db"
    conn = sqlite3.connect(path, isolation_level=None)
    for step in db.MIGRATIONS[:3]:
        step(conn)
    conn.execute("INSERT INTO settings (key, value) VALUES ('schema_version', '3')")
    for loan_id, code, lost in ((1, "B-14", 1), (2, "B-15", 0)):
        conn.execute(
            """
            INSERT INTO loans (id, item_code, pawn_date, original_amount, customer_name, address, description,
                current_amount, current_rate, current_start_date, forfeit_from_date, lost_receipt,
                lost_receipt_note, created_at, updated_at)
            VALUES (?, ?, '2026-09-10', 455000, 'ဒေါ်ခင်မာ', 'Pyay Road', 'Gold ring', 455000, '3',
                '2026-09-10', '2026-09-10', ?, ?, '2026-09-10 20:00:00', '2026-10-19 16:00:00')
            """,
            (loan_id, code, lost, "Checked NRC against the book" if lost else None),
        )
    conn.execute(
        "INSERT INTO audit_log (at, loan_id, what, old_value, new_value, reason)"
        " VALUES ('2026-10-19 16:00:00', 1, 'lost_receipt', '0', '1', 'Checked NRC against the book')"
    )
    conn.close()

    conn = db.connect(path)
    repo = Repo(conn)
    columns = [row["name"] for row in conn.execute("PRAGMA table_info(loans)")]
    assert "lost_receipt" not in columns and "lost_receipt_note" not in columns
    [case] = repo.lost_cases()
    assert (case.number, case.status, case.loan_id, case.customer_name, case.opened_at, case.closed_at) == (
        "LR-1", CaseStatus.MARKED, 1, "ဒေါ်ခင်မာ", "2026-10-19 16:00:00", "2026-10-19 16:00:00"
    )
    [step] = repo.lost_steps(case.id)
    assert (step.step, step.note) == (CaseStep.MARKED, "Checked NRC against the book")
    marked = repo.get_loan(1)
    assert not marked.reported_lost and loan_chips(marked) == [("Active", "active")]
    assert s.xl_case(marked) == "LR-1 · Marked lost in Admin" and repo.get_loan(2).lost_case is None
    # History keeps the change-log row only, not the case's copy of it.
    assert [e.kind for e in loan_events(repo, 1)] == [EventKind.ADMIN]
    assert repo.next_lost_case_number() == 2
    conn.close()


# ============================================================== matching


def candidate(repo, loan):
    return Candidate(repo.get_loan(loan.id), tuple(repo.later_lines().get(loan.id, ())))


def test_names_and_addresses_are_searched_by_their_telling_words():
    assert name_words("U Mya") == ["mya"]
    assert name_words("Daw  Khin Khin") == ["khin", "khin"]
    assert name_words("ဦးအောင်ကျော်") == ["အောင်ကျော်"]  # the title is written without a space
    assert name_words("ဒေါ် နီနီဝင်း") == ["နီနီဝင်း"]
    assert address_words("No. 34, Pyay Road, Kamayut") == ["pyay", "kamayut"]
    assert address_words("အမှတ် ၁၂၊ ဗိုလ်ချုပ်လမ်း") == ["ဗိုလ်ချုပ်လမ်း"]


def test_matches_rank_by_how_many_details_fit_and_say_which(repo):
    mya = add_loan(repo)
    mya_win = add_loan(repo, date(2026, 9, 2), 450_000, code="C-02", name="U Mya Win", address="12 Insein Road, Hlaing")
    other = add_loan(repo, code="A-01", name="Ko Ko", address="Bahan")  # the same first line, nothing else
    loans = [candidate(repo, loan) for loan in (mya, mya_win, other)]
    told = Told(original_date=date(2026, 9, 15), original_amount=455_000)
    found = possible_matches("U Mya", "Pyay Road", told, loans)
    assert [(m.loan.item_code, m.hits) for m in found] == [
        ("B-19", (Hit.NAME, Hit.ADDRESS, Hit.AMOUNT, Hit.DATE)),
        ("A-01", (Hit.AMOUNT, Hit.DATE)),
        ("C-02", (Hit.NAME, Hit.DATE)),
    ]
    assert possible_matches("U", "Road", Told(), loans) is None  # nothing to search by yet
    assert possible_matches("Daw Su", "Lanmadaw", Told(), loans) == []
    far = possible_matches("", "", Told(original_date=date(2026, 11, 20)), loans)
    assert far == []  # more than about a month away


def test_renew_dates_and_new_amounts_match_the_later_lines_and_done_loans_are_found_too(repo):
    renewed = add_loan(repo, date(2026, 7, 3), 1_200_000, code="D-04", name="Daw Khin Khin", address="Thein Byu Road")
    repo.renew(renewed.id, today=date(2026, 9, 3), months_paid=2, expected_total=72_000)
    paid = add_loan(repo, date(2026, 8, 21), 450_000, code="A-17", name="Daw Mya Mya", address="Sanchaung")
    repo.partial_payment(paid.id, today=date(2026, 9, 20), principal_paid=150_000, expected_total=163_500)
    done = add_loan(repo, date(2026, 9, 10), 300_000, code="A-22", name="Ko Zaw Lin", address="Latha")
    repo.redeem(done.id, today=date(2026, 10, 2), expected_total=309_000)
    loans = candidates(repo)
    found = possible_matches("", "", Told(renew_date=date(2026, 9, 10), new_amount=1_200_000), loans)
    assert [(m.loan.item_code, m.hits) for m in found][0] == ("D-04", (Hit.AMOUNT, Hit.DATE))
    assert [m.loan.item_code for m in possible_matches("", "", Told(new_amount=300_000), loans)] == ["A-17", "A-22"]
    [zaw_lin] = possible_matches("Zaw Lin", "", Told(), loans)
    assert zaw_lin.loan.status is Status.DONE


# ============================================================== the screens


def open_lost(shop):
    return shop.open_tab(LOST)


def type_new_case(lost, name="U Mya", address="Pyay Road", amount=455_000):
    lost.new_button.click()
    lost.name_input.setText(name)
    lost.address_input.setText(address)
    lost.told_amount_input.set_value(amount)
    lost._update_new_matches()


def test_the_tab_needs_no_password_and_counts_who_is_due_back_today(shop):
    window = shop.window
    assert window.tab_bar.tabText(LOST) == "Lost receipts" and window.tab_bar.count() == 6
    assert not window.lost_badge.isVisible()
    lost = open_lost(shop)
    assert lost is window.lost and lost.isVisible()  # no lock page in front of it
    shop.repo.open_lost_case(new_case(come_back=TODAY), today=TODAY)
    shop.repo.open_lost_case(new_case(name="Ko Thura"), today=TODAY)
    shop.store.lost_changed.emit()
    shop.settle()
    assert window.lost_badge.text() == "1" and window.lost_badge.isVisible()
    assert [b.text() for b in lost.list_tabs.buttons.values()] == ["Due back today (1)", "Open (2)", "Closed (0)"]
    shop.set_today(TODAY + timedelta(days=7))  # a week later both are due
    assert window.lost_badge.text() == "2"
    window.tab_bar.setCurrentIndex(0)
    QTest.keyClick(window, Qt.Key.Key_6, Qt.KeyboardModifier.ControlModifier)
    assert window.pages.currentWidget() is lost


def test_the_list_searches_by_name_address_or_case_number(shop):
    lost = open_lost(shop)
    for name in ("U Mya", "Daw Khin Khin", "Ko Thura"):
        shop.repo.open_lost_case(new_case(name=name, address=f"{name} Street"), today=TODAY)
    lost.list_tabs.buttons["open"].click()
    assert [card.case_id for card in lost.cards] == [1, 2, 3]
    lost.search_input.setText("khin")
    assert [card.case_id for card in lost.cards] == [2]
    lost.search_input.setText("lr-3")
    assert [card.case_id for card in lost.cards] == [3]
    lost.search_input.setText("nobody")
    assert lost.cards == [] and lost.list_empty.text() == "No cases match “nobody”."
    lost.search_input.clear()
    lost.list_tabs.buttons["due"].click()
    assert lost.list_empty.text() == "Nobody is due back today."


def test_new_case_shows_matches_as_staff_type_and_links_the_chosen_loan(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    shop.add_loan(date(2026, 9, 2), 450_000, code="C-02", name="U Mya Win")
    lost = open_lost(shop)
    lost.new_button.click()
    assert lost.new_title.text().endswith("LR-1</span>") and lost.save_case_button.text() == "Save case LR-1"
    assert lost.come_back_input.value() == NEXT_WEEK
    assert lost.matches_note.text() == "Type the name, address or amount to see possible matches."
    lost.name_input.setText("U Mya")
    lost.name_input.textEdited.emit("U Mya")
    assert [card.loan_id for card in lost.new_matches] == [loan.id, loan.id + 1]
    lost.told_amount_input.set_value(455_000)
    shop.settle()
    assert "✓ amount" in visible_texts(lost.new_matches[0])
    lost.new_matches[0].button.click()
    assert lost.new_matches[0].button.text() == "Chosen"
    assert lost.save_hint.text() == "Loan B-19 · Normal will be linked, and the Counter will block its receipt."
    lost.save_case_button.click()
    assert lost.new_error.text() == "Type at least the name and the address."
    lost.address_input.setText("Pyay Road")
    lost.save_case_button.click()
    assert lost.pages.currentIndex() == 2 and lost.case.status is CaseStatus.FOUND
    assert lost.case_title.text() == "LR-1 · U Mya" and lost.proof_next.isVisible()
    assert shop.repo.get_loan(loan.id).reported_lost


def test_saving_without_a_loan_keeps_looking_and_a_match_can_be_linked_later(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    lost = open_lost(shop)
    type_new_case(lost)
    assert lost.save_hint.text() == "No loan chosen: the case stays as “Looking for the loan”."
    lost.save_case_button.click()
    assert lost.case.status is CaseStatus.SEARCHING
    assert lost.case_matches_title.isVisible() and lost.not_found_row.isVisible()
    lost.case_matches[0].button.click()  # "This is the loan"
    assert lost.case.status is CaseStatus.FOUND and lost.case.loan_id == loan.id
    assert lost.loan_box.isVisible() and lost.block_note.isVisible() and not lost.case_matches_title.isVisible()


def test_a_loan_in_another_case_or_done_cannot_be_chosen(shop):
    taken = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    shop.repo.open_lost_case(new_case(loan=taken.id), today=TODAY)
    done = shop.add_loan(date(2026, 9, 10), 455_000, code="B-20", name="U Mya Thein")
    shop.repo.redeem(done.id, today=TODAY, expected_total=482_500)
    lost = open_lost(shop)
    type_new_case(lost)
    buttons = {card.loan_id: card.button for card in lost.new_matches}
    assert (buttons[taken.id].text(), buttons[taken.id].isEnabled()) == ("In case LR-1", False)
    assert (buttons[done.id].text(), buttons[done.id].isEnabled()) == ("Already done", False)


def test_the_counter_blocks_a_receipt_reported_lost_and_opens_its_case(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    shop.repo.open_lost_case(new_case(loan=loan.id), today=TODAY)
    c = shop.find(loan)
    assert [chip for chip in loan_chips(c.loan)] == [("Receipt reported lost (LR-1)", "danger")]
    assert c.lost_block.isVisible() and c.collect_card.isHidden() and c.total_box.isHidden()
    assert c.lost_block.title.text() == "This receipt was reported lost"
    assert c.lost_block.text.text() == (
        "Reported lost on 21 Oct 2026 by U Mya (case LR-1). "
        "The case is still open, so this receipt can't be used at the counter."
    )
    assert c.lost_block.instruction.text() == "Don't collect money. Keep the receipt and call the boss."
    c.lost_block.button.click()
    shop.settle()
    lost = shop.window.lost
    assert shop.window.pages.currentWidget() is lost and lost.case.number == "LR-1"


def test_a_visit_needs_a_note_and_moves_the_come_back_day(shop):
    case = shop.repo.open_lost_case(new_case(come_back=TODAY), today=TODAY)
    lost = open_lost(shop)
    lost.open_case(case.id)
    assert lost.case_meta.text() == "Opened 21 Oct 2026 · Due back today" and lost.case_meta.property("due")
    assert lost.visit_date.value() == NEXT_WEEK
    lost.save_visit_button.click()
    assert lost.visit_error.text() == "Write what happened at this visit."
    lost.visit_note.setPlainText("Came back. Still lost")
    lost.save_visit_button.click()
    assert lost.case.come_back_on == NEXT_WEEK
    assert lost.case_meta.text() == "Opened 21 Oct 2026 · Come back 28 Oct 2026"
    shop.settle()
    assert "Came back. Still lost. Come back 28 Oct 2026." in visible_texts(lost)


def test_receipt_found_is_for_staff_and_frees_the_counter(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    case = shop.repo.open_lost_case(new_case(loan=loan.id), today=TODAY)
    lost = open_lost(shop)
    lost.open_case(case.id)
    lost.receipt_found_button.click()
    assert lost.found_card.isVisible() and not lost.visit_card.isVisible()
    assert lost.found_text.text() == (
        "Check it's the right receipt (first line 10 Sep 2026 · 455,000). This closes LR-1 and removes the block on the Counter."
    )
    lost.found_yes.click()
    assert lost.case.status is CaseStatus.RECEIPT_FOUND and lost.closed_card.isVisible()
    shop.window.tab_bar.setCurrentIndex(0)
    c = shop.find(loan)
    assert not c.lost_block.isVisible() and c.total_box.isVisible()


def test_not_found_asks_for_the_password(shop):
    case = shop.repo.open_lost_case(new_case(), today=TODAY)
    lost = open_lost(shop)
    lost.open_case(case.id)
    lost.not_found_button.click()
    assert lost.not_found_card.title.text() == "Close LR-1 as not found?"
    lost.not_found_yes.click()
    assert lost.not_found_error.text() == "Type the password to close the case."
    lost.not_found_password.setText("wrong")
    lost.not_found_yes.click()
    assert lost.not_found_error.text() == "That is not the password. Try again."
    assert shop.repo.get_lost_case(case.id).is_open
    lost.not_found_password.setText(PASSWORD)
    lost.not_found_yes.click()
    assert lost.case.status is CaseStatus.NOT_FOUND
    assert lost.closed_card.title.text() == "Not found" and lost.no_loan_closed.isVisible()


def test_proof_checks_every_detail_the_name_and_the_password(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    case = shop.repo.open_lost_case(new_case(loan=loan.id), today=TODAY)
    lost = open_lost(shop)
    lost.open_case(case.id)
    lost.record_proof_button.click()
    assert lost.proof_form.isVisible()
    lost.proof_yes.click()
    assert lost.proof_error.text() == (
        "Still needed: name on the ID card, ID card number, village head's name, village / ward, date on the letter."
    )
    lost.id_name_input.setText("Daw Hla Hla")
    assert lost.name_bad.isVisible() and not lost.name_ok.isVisible()
    assert lost.name_bad_title.text() == "The name on the ID is different from the loan (U Mya)."
    lost.id_number_input.setText(ID_NUMBER)
    lost.village_head_input.setText("U Tin Maung")
    lost.village_input.setText("Ward 5, Kamayut")
    lost.letter_date_input.set_value(date(2026, 10, 19))
    lost.proof_yes.click()
    assert lost.proof_error.text() == "The ID name is different from the loan name. Write the reason to continue."
    lost.id_name_input.setText("u mya")
    assert lost.name_ok.isVisible() and lost.name_ok.text() == "Same name as on the loan: U Mya"
    lost.proof_yes.click()
    assert lost.proof_error.text() == "Tick “The customer signed in the paper book” after they sign."
    lost.signed_box.click()
    lost.proof_yes.click()
    assert lost.proof_error.text() == "Type the password to save the proof."
    lost.proof_password.setText("wrong")
    lost.proof_yes.click()
    assert lost.proof_error.text() == "That is not the password. Try again."
    lost.proof_password.setText(PASSWORD)
    lost.proof_yes.click()
    assert lost.case.status is CaseStatus.PROOF and lost.proof_done.isVisible()
    shop.settle()
    assert HIDDEN_ID in visible_texts(lost.proof_done)  # saved in full, shown partly hidden


def test_redeem_without_receipt_on_screen_then_the_old_receipt_at_the_counter(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    case = ready_to_redeem(shop.repo, loan)
    lost = open_lost(shop)
    lost.open_case(case.id)
    lost.redeem_button.click()
    assert lost.redeem_total_label.text() == "482,500"
    assert lost.redeem_yes.text() == "Collect 482,500 Ks and release item"
    assert lost.r_interest.chip.text() == "Rounded up 200"
    lost.redeem_yes.click()
    assert lost.redeem_error.text() == "Type the password to redeem."
    lost.redeem_password.setText(PASSWORD)
    lost.redeem_yes.click()
    assert lost.done_card.isVisible() and lost.done_code.text() == "B-19 · Normal"
    assert lost.done_collected.text() == "Collected 482,500 Ks from U Mya (LR-1)."
    texts = visible_texts(lost.done_card)
    assert s.KEEP_PAWNED in texts and "Keep the village head's letter with the signed paper book entry, marked LR-1." in texts
    assert shop.repo.get_loan(loan.id).status is Status.DONE

    shop.window.tab_bar.setCurrentIndex(0)
    c = shop.find(loan)  # the old receipt turns up
    assert c.done_notice.isHidden() and c.lost_block.isVisible()
    assert c.lost_block.title.text() == "Redeemed without the receipt on 21 Oct 2026"
    assert c.lost_block.text.text() == (
        "Case LR-1 · ID: U Mya, 12/KaMaYa(N)••••56 · Village head letter from U Tin Maung, Ward 5, Kamayut, "
        "dated 19 Oct 2026 · Signed in the paper book."
    )
    assert c.lost_block.instruction.text() == "This receipt is no longer valid. Keep it and tell the boss."


def test_a_wrong_password_redeems_nothing(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    case = ready_to_redeem(shop.repo, loan)
    lost = open_lost(shop)
    lost.open_case(case.id)
    lost.redeem_button.click()
    lost.redeem_password.setText("1234")
    lost.redeem_yes.click()
    assert lost.redeem_error.text() == "That is not the password. Try again."
    assert shop.repo.get_loan(loan.id).status is Status.ACTIVE


# ============================================================== ID numbers without the password


def test_id_numbers_are_partly_hidden_without_the_password():
    assert s.hidden_id_number(ID_NUMBER) == HIDDEN_ID
    assert s.hidden_id_number("၁၂/ကမရ(နိုင်)၁၂၃၄၅၆") == "၁၂/ကမရ(နိုင်)••••၅၆"  # Myanmar digits too
    assert s.hidden_id_number(f"{ID_NUMBER} (old card)") == f"{HIDDEN_ID} (old card)"
    assert s.hidden_id_number("AB12CD") == "••••CD"  # no long number: only the last two characters


def case_texts(lost):
    return visible_texts(lost.case_scroll)


def test_a_case_shows_the_full_id_only_after_the_password(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    case = ready_to_redeem(shop.repo, loan)
    lost = open_lost(shop)
    lost.open_case(case.id)
    shop.settle()
    texts = case_texts(lost)
    assert HIDDEN_ID in texts and any(f"ID U Mya ({HIDDEN_ID})" in text for text in texts)  # proof and visit line
    assert not any(ID_NUMBER in text for text in texts)

    show = lost.proof_show_id
    show.button.click()
    assert show.ask.isVisible() and show.button.isHidden()
    show.yes_button.click()
    assert show.error.text() == "Type the password to see the full ID number."
    show.password.setText("wrong")
    show.yes_button.click()
    assert show.error.text() == "That is not the password. Try again."
    assert not any(ID_NUMBER in text for text in case_texts(lost))
    show.password.setText(PASSWORD)
    show.yes_button.click()
    shop.settle()
    texts = case_texts(lost)
    assert ID_NUMBER in texts and any(f"ID U Mya ({ID_NUMBER})" in text for text in texts)
    assert show.isHidden()
    assert shop.repo.get_lost_case(case.id).proof.id_number == ID_NUMBER  # always saved in full

    shop.window.tab_bar.setCurrentIndex(0)  # leaving the tab hides it again
    shop.window.tab_bar.setCurrentIndex(LOST)
    shop.settle()
    assert not any(ID_NUMBER in text for text in case_texts(lost))
    assert show.button.isVisible() and show.ask.isHidden()

    show.button.click()
    show.password.setText(PASSWORD)
    show.password.returnPressed.emit()
    lost.open_case(case.id)  # so does opening a case again
    shop.settle()
    assert not any(ID_NUMBER in text for text in case_texts(lost))


def test_a_closed_case_shows_the_full_id_after_the_password_too(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    case = ready_to_redeem(shop.repo, loan)
    shop.repo.redeem_without_receipt(case.id, today=TODAY, expected_total=482_500)
    lost = open_lost(shop)
    lost.open_case(case.id)
    shop.settle()
    assert lost.closed_card.isVisible() and HIDDEN_ID in visible_texts(lost.closed_card)
    assert not any(ID_NUMBER in text for text in case_texts(lost))
    lost.closed_show_id.button.click()
    lost.closed_show_id.password.setText(PASSWORD)
    lost.closed_show_id.yes_button.click()
    shop.settle()
    assert ID_NUMBER in visible_texts(lost.closed_card)


# ============================================================== History and Excel


def every_step(repo):
    """A case through every step on 21 Oct 2026, a second closed as not found."""
    clock = {"now": datetime(2026, 10, 21, 9, 0)}
    repo.now = lambda: clock["now"]

    def at(hour, minute=0):
        clock["now"] = datetime(2026, 10, 21, hour, minute)

    loan = add_loan(repo, date(2026, 9, 10))
    at(10)
    case = repo.open_lost_case(new_case(), today=TODAY)
    at(10, 5)
    repo.link_lost_case(case.id, loan.id)
    at(11)
    repo.add_lost_visit(case.id, "Asked for the village head letter", NEXT_WEEK, today=TODAY)
    at(14)
    repo.record_lost_proof(case.id, proof(), today=TODAY)
    at(14, 5)
    repo.redeem_without_receipt(case.id, today=TODAY, expected_total=482_500)
    at(15)
    other = repo.open_lost_case(new_case(name="U Hla Win", address="Thaketa"), today=TODAY)
    at(16)
    repo.close_lost_case(other.id, CaseStatus.NOT_FOUND)
    return loan


def test_history_has_a_row_for_every_step(shop):
    loan = every_step(shop.repo)
    events = day_events(shop.repo, TODAY)
    lost = [e for e in events if e.kind is EventKind.LOST]
    assert [(e.case.number, e.step.step) for e in lost] == [
        ("LR-1", CaseStep.OPENED), ("LR-1", CaseStep.LINKED), ("LR-1", CaseStep.VISIT), ("LR-1", CaseStep.PROOF),
        ("LR-1", CaseStep.REDEEMED), ("LR-2", CaseStep.OPENED), ("LR-2", CaseStep.NOT_FOUND),
    ]
    full = s.IdNumber.FULL
    assert s.lost_event_text(lost[0], full) == (
        "LR-1: Case opened. Remembers original amount 455,000. Come back 28 Oct 2026."
    )
    assert lost[0].snapshot is None and lost[1].snapshot.item_code == "B-19"  # the loan from when it was linked
    assert s.lost_event_text(lost[4], full) == (
        "LR-1: Redeemed without receipt. Collected 482,500 Ks. Item B-19 · Normal released."
    )
    [redeem] = [e for e in events if e.kind is EventKind.REDEEM]
    assert redeem.case.number == "LR-1"  # the money's own row says so
    assert events.index(redeem) == events.index(lost[4]) - 1  # the money first, then the step
    assert len(filter_events(events, EventKind.LOST, "")) == 7
    assert len(filter_events(events, None, "LR-2")) == 2  # by case number
    assert len(filter_events(events, None, "Hla Win")) == 2  # by the name given, with no loan
    assert [e.kind for e in loan_events(shop.repo, loan.id)].count(EventKind.LOST) == 5
    found, _ = search_all_days(shop.repo, "Hla Win")
    assert [e.step.step for e in found] == [CaseStep.NOT_FOUND, CaseStep.OPENED]

    history = shop.open_tab(4)
    history.filters.buttons[EventKind.LOST].click()
    shop.settle()
    assert len(history.shown) == 7 and "LR-2 · no loan linked yet" in visible_texts(history.table)
    assert history.filters.buttons[EventKind.LOST].text() == "Lost receipts (7)"
    assert any(f"ID U Mya ({ID_NUMBER})" in text for text in visible_texts(history.table))  # behind the password


def test_no_excel_file_has_an_id_number(shop, tmp_path):
    every_step(shop.repo)
    events = day_events(shop.repo, TODAY)
    history_path, report_path = tmp_path / "history.xlsx", tmp_path / "report.xlsx"
    export.write_history(history_path, TODAY, events, sample=False, now=datetime(2026, 10, 21, 21, 0))
    export.write_report(report_path, day_report(shop.repo, TODAY, TODAY), shop.repo.all_loans(), sample=False,
                        now=datetime(2026, 10, 21, 21, 0))
    cells = []
    for path in (history_path, report_path):
        for sheet in load_workbook(path).worksheets:
            cells += [str(cell.value) for row in sheet.iter_rows() for cell in row if cell.value is not None]
    assert not any(ID_NUMBER in cell or "KaMaYa" in cell for cell in cells)
    assert any(cell.startswith("LR-1: Proof recorded: ID U Mya, village head letter from U Tin Maung") for cell in cells)
    assert "Without the receipt · case LR-1" in cells
    assert "LR-1 · Redeemed without receipt" in cells  # the loan list's Lost receipt case column
    rows = list(load_workbook(history_path).active.iter_rows(values_only=True))
    totals = [row[12] for row in rows if row[12] is not None and isinstance(row[12], int)]
    assert totals == [482_500]  # the money once: on the redeem, not again on its case step
