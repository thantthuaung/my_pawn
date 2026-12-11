# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Lost receipts (spec 3.10): find the loan of a customer who lost the receipt, and a
case only when the shop wants to follow it, from the first visit until it is redeemed
(the proof checked on paper) or closed."""
import json
import sqlite3
from datetime import date, datetime, timedelta

import pytest
from openpyxl import load_workbook
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from helpers import PASSWORD, TODAY, old_proof, visible_texts
from pawnshop import db, export
from pawnshop.history import EventKind, day_events, filter_events, loan_events, search_all_days
from pawnshop.lost import Candidate, Hit, address_words, candidates, item_words, name_words, possible_matches
from pawnshop.reports import day_report
from pawnshop.repo import (
    CaseStatus,
    CaseStep,
    InvalidInput,
    NewLoan,
    NewLostCase,
    NotActive,
    QuoteChanged,
    ReportedLost,
    Repo,
    Status,
    Told,
)
from pawnshop.ui import strings as s
from pawnshop.ui.counter import loan_chips
from pawnshop.ui.lost_receipts import CASE, FIND, LIST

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
             address="No. 34, Pyay Road, Kamayut", item="Gold necklace, 1 kyattha"):
    [loan] = repo.add_loans([NewLoan(pawn_date, code, name, address, amount, item)])
    return loan


def new_case(name="U Mya", address="Pyay Road", told=Told(original_amount=455_000), loan=None, come_back=NEXT_WEEK,
             phone=None, item=None):
    return NewLostCase(name, address, phone, told, come_back, loan, item)


def with_loan(repo, loan):
    """A case started from its loan: ready to redeem once the shop has checked the proof."""
    return repo.open_lost_case(new_case(loan=loan.id), today=TODAY)


def old_proof_case(repo, loan):
    """A case from before 16 Nov 2026, with the proof staff recorded on screen then."""
    return old_proof(repo, with_loan(repo, loan).id, "U Mya", ID_NUMBER)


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
    assert (case.status, case.loan_id, case.phone, case.told.original_amount, case.item_note) == (
        CaseStatus.SEARCHING, None, "09 450 123 456", 455_000, None
    )
    assert case.due(TODAY) and not case.due(TODAY - timedelta(days=1))
    assert [step.step for step in repo.lost_steps(case.id)] == [CaseStep.OPENED]
    assert repo.lost_cases_due(TODAY) == [case]


def test_a_case_keeps_a_note_of_the_item_and_what_was_said_when_it_opened(repo):
    case = repo.open_lost_case(new_case(item="  gold chain with a heart "), today=TODAY)
    assert case.item_note == "gold chain with a heart"
    [opened] = repo.lost_steps(case.id)
    assert json.loads(opened.note) == {
        "told": {"told_original_date": None, "told_original_amount": 455_000, "told_renew_date": None,
                 "told_new_amount": None},
        "item": "gold chain with a heart",
    }
    assert repo.open_lost_case(new_case(item="  "), today=TODAY).item_note is None


def test_without_a_case_nothing_is_blocked(repo):
    loan = add_loan(repo)
    found = possible_matches("U Mya", "Pyay Road", Told(), candidates(repo), "necklace")
    assert [m.loan.id for m in found] == [loan.id]  # found, and no case started
    loan = repo.get_loan(loan.id)
    assert not loan.reported_lost and loan_chips(loan, TODAY) == [("Active", "active")]
    repo.redeem(loan.id, today=TODAY, expected_total=482_500)


def test_linking_the_loan_blocks_its_receipt_at_the_counter(repo):
    loan = add_loan(repo)
    case = with_loan(repo, loan)
    assert case.status is CaseStatus.FOUND
    assert [(step.step, step.loan_id) for step in repo.lost_steps(case.id)] == [
        (CaseStep.OPENED, None), (CaseStep.LINKED, loan.id)
    ]
    loan = repo.get_loan(loan.id)
    assert loan.reported_lost and loan.lost_case_number == "LR-1"
    assert loan_chips(loan, TODAY) == [("စာရွက်ပျောက်(LR-1)", "danger")]  # Burmese on the shop's list
    with pytest.raises(ReportedLost):
        repo.redeem(loan.id, today=TODAY, expected_total=482_500)
    with pytest.raises(ReportedLost):
        repo.renew(loan.id, today=TODAY, months_paid=2, expected_total=27_500)
    with pytest.raises(ReportedLost):
        repo.partial_payment(loan.id, today=TODAY, principal_paid=100_000, expected_total=127_500)
    assert repo.transactions_for_loan(loan.id)[-1].type == "pawn"  # nothing was saved


def test_a_loan_is_in_one_open_case_at_most_and_only_active_loans_are_linked(repo):
    loan = add_loan(repo)
    with_loan(repo, loan)
    other = repo.open_lost_case(new_case(name="Daw Mya"), today=TODAY)
    with pytest.raises(ReportedLost):
        repo.link_lost_case(other.id, loan.id)
    done = add_loan(repo, code="B-20")
    repo.redeem(done.id, today=TODAY, expected_total=482_500)
    with pytest.raises(NotActive):
        repo.link_lost_case(other.id, done.id)
    with pytest.raises(NotActive):
        repo.open_lost_case(new_case(loan=done.id), today=TODAY)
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


def test_editing_a_case_keeps_each_change_in_its_history(repo):
    case = repo.open_lost_case(new_case(come_back=TODAY), today=TODAY)
    changes = {
        "customer_name": "U Mya Thein", "address": "Pyay Road", "phone": "09 450 123 456", "item_note": "gold chain",
        "told_original_date": date(2026, 9, 10), "told_original_amount": 455_000, "told_renew_date": None,
        "told_new_amount": None, "come_back_on": NEXT_WEEK,
    }
    case = repo.edit_lost_case(case.id, changes, today=TODAY)
    assert (case.customer_name, case.phone, case.item_note, case.told.original_date, case.come_back_on) == (
        "U Mya Thein", "09 450 123 456", "gold chain", date(2026, 9, 10), NEXT_WEEK
    )
    step = repo.lost_steps(case.id)[-1]
    assert (step.step, step.come_back_on) == (CaseStep.EDITED, NEXT_WEEK)
    assert json.loads(step.note) == {  # only what changed, before and after
        "customer_name": ["U Mya", "U Mya Thein"], "phone": [None, "09 450 123 456"], "item_note": [None, "gold chain"],
        "told_original_date": [None, "2026-09-10"], "come_back_on": ["2026-10-21", "2026-10-28"],
    }
    assert s.step_text(step, case, None, None) == (
        "Case edited: name U Mya → U Mya Thein; phone – → 09 450 123 456; item – → gold chain; "
        "original date – → 10 Sep 2026; come back 21 Oct 2026 → 28 Oct 2026."
    )
    repo.edit_lost_case(case.id, changes, today=TODAY)  # nothing changed: no step
    repo.edit_lost_case(case.id, {"phone": None}, today=TODAY)
    assert json.loads(repo.lost_steps(case.id)[-1].note) == {"phone": ["09 450 123 456", None]}
    assert [step.step for step in repo.lost_steps(case.id)].count(CaseStep.EDITED) == 2
    # The first step still says what they said when the case was opened.
    assert s.step_text(repo.lost_steps(case.id)[0], case, None, None) == (
        "Case opened. Remembers original amount 455,000. Come back 21 Oct 2026."
    )


def test_an_edit_checks_what_it_changes(repo):
    case = repo.open_lost_case(new_case(come_back=TODAY), today=TODAY)
    for bad, match in (
        ({"customer_name": " "}, "customer_name"),
        ({"address": None}, "address"),
        ({"told_original_date": TODAY + timedelta(days=1)}, "after today"),
        ({"told_new_amount": -5}, "new_amount"),
        ({"come_back_on": TODAY - timedelta(days=1)}, "before today"),
        ({"loan_id": 1}, "no loan_id"),
        ({"status": "redeemed"}, "no status"),
    ):
        with pytest.raises(InvalidInput, match=match):
            repo.edit_lost_case(case.id, bad, today=TODAY)
    assert len(repo.lost_steps(case.id)) == 1
    # A week later the case is overdue: its old come-back date can stay while the rest is edited.
    later = TODAY + timedelta(days=7)
    case = repo.edit_lost_case(case.id, {"customer_name": "U Mya Win", "come_back_on": TODAY}, today=later)
    assert case.customer_name == "U Mya Win" and case.come_back_on == TODAY
    repo.close_lost_case(case.id, CaseStatus.RECEIPT_FOUND)
    with pytest.raises(InvalidInput, match="closed"):
        repo.edit_lost_case(case.id, {"customer_name": "Daw Mya"}, today=TODAY)


def test_receipt_found_closes_the_case_and_frees_the_loan(repo):
    loan = add_loan(repo)
    case = with_loan(repo, loan)
    case = repo.close_lost_case(case.id, CaseStatus.RECEIPT_FOUND)
    assert not case.is_open and case.closed_at == "2026-10-21 10:00:00"
    loan = repo.get_loan(loan.id)
    assert not loan.reported_lost and loan_chips(loan, TODAY) == [("Active", "active")]
    repo.redeem(loan.id, today=TODAY, expected_total=482_500)  # the Counter works again
    with pytest.raises(InvalidInput, match="closed"):
        repo.add_lost_visit(case.id, "Too late", NEXT_WEEK, today=TODAY)


def test_not_found_is_only_for_a_case_without_a_loan(repo):
    loan = add_loan(repo)
    linked = with_loan(repo, loan)
    with pytest.raises(InvalidInput, match="not found"):
        repo.close_lost_case(linked.id, CaseStatus.NOT_FOUND)
    without = repo.open_lost_case(new_case(name="U Hla Win"), today=TODAY)
    assert repo.close_lost_case(without.id, CaseStatus.NOT_FOUND).status is CaseStatus.NOT_FOUND
    with pytest.raises(InvalidInput):
        repo.close_lost_case(linked.id, CaseStatus.REDEEMED)  # only through the redeem


def test_redeem_without_receipt_needs_the_proof_ticked_and_is_a_normal_redeem(repo):
    loan = add_loan(repo)  # 455,000 from 10 Sep 2026: 482,500 on 21 Oct (spec scenario 1)
    searching = repo.open_lost_case(new_case(), today=TODAY)
    with pytest.raises(InvalidInput, match="no loan"):
        repo.redeem_without_receipt(searching.id, today=TODAY, expected_total=482_500, proof_checked=True)
    case = with_loan(repo, loan)
    for ticked in (False, None, "yes"):
        with pytest.raises(InvalidInput, match="checked on paper"):
            repo.redeem_without_receipt(case.id, today=TODAY, expected_total=482_500, proof_checked=ticked)
    with pytest.raises(QuoteChanged):
        repo.redeem_without_receipt(case.id, today=TODAY, expected_total=480_000, proof_checked=True)
    assert repo.get_lost_case(case.id).status is CaseStatus.FOUND
    result = repo.redeem_without_receipt(
        case.id, today=TODAY, expected_total=482_500, proof_checked=True, note=" Village head letter seen ",
    )
    t = result.transaction
    assert (t.type, t.total_paid, t.interest_collected, t.principal_paid) == ("redeem", 482_500, 27_500, 455_000)
    case = repo.get_lost_case(case.id)
    assert (case.status, case.transaction_id, case.is_open, case.proof) == (CaseStatus.REDEEMED, t.id, False, None)
    loan = repo.get_loan(loan.id)
    assert loan.status is Status.DONE and loan.redeemed_without_receipt and not loan.reported_lost
    assert loan_chips(loan, TODAY) == [("Done · no receipt", "done")]
    steps = repo.lost_steps(case.id)
    assert [step.step for step in steps] == [CaseStep.OPENED, CaseStep.LINKED, CaseStep.REDEEMED]
    assert steps[-1].note == "Village head letter seen"
    assert s.step_text(steps[-1], case, "B-19 · Normal", 482_500) == (
        "Redeemed without receipt; proof checked on paper. Collected 482,500 Ks. Item B-19 · Normal released. "
        "Note: Village head letter seen"
    )
    other = with_loan(repo, add_loan(repo, code="B-20"))
    repo.redeem_without_receipt(other.id, today=TODAY, expected_total=482_500, proof_checked=True, note="  ")
    assert repo.lost_steps(other.id)[-1].note is None  # the note is optional


def test_redeem_without_receipt_closes_a_receipt_left_with_the_boss(repo):
    loan = add_loan(repo)
    job = repo.renew(loan.id, today=date(2026, 10, 10), months_paid=1, expected_total=13_500).write_job
    case = with_loan(repo, loan)
    quote = repo.quote_redeem(repo.get_loan(loan.id), TODAY)
    result = repo.redeem_without_receipt(case.id, today=TODAY, expected_total=quote.total, proof_checked=True)
    assert [closed.id for closed in result.closed_jobs] == [job.id]
    assert repo.open_write_jobs() == []


def test_an_old_case_keeps_its_proof_and_can_still_be_redeemed(repo):
    loan = add_loan(repo)
    case = old_proof_case(repo, loan)
    assert case.status is CaseStatus.PROOF and case.proof.id_number == ID_NUMBER
    assert not hasattr(repo, "record_lost_proof")  # nothing records a proof any more
    with pytest.raises(InvalidInput, match="checked on paper"):
        repo.redeem_without_receipt(case.id, today=TODAY, expected_total=482_500, proof_checked=False)
    repo.redeem_without_receipt(case.id, today=TODAY, expected_total=482_500, proof_checked=True)
    case = repo.get_lost_case(case.id)
    steps = repo.lost_steps(case.id)
    assert [step.step for step in steps] == [CaseStep.OPENED, CaseStep.LINKED, CaseStep.PROOF, CaseStep.REDEEMED]
    assert s.step_text(steps[2], case, "B-19 · Normal", None) == (
        f"Proof recorded: ID U Mya ({HIDDEN_ID}), village head letter from U Tin Maung, Ward 5, Kamayut, "
        "dated 19 Oct 2026. Signed in the paper book."
    )
    assert s.step_text(steps[3], case, "B-19 · Normal", 482_500) == (
        "Redeemed without receipt. Collected 482,500 Ks. Item B-19 · Normal released."
    )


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
    assert not marked.reported_lost and loan_chips(marked, TODAY) == [("Active", "active")]
    assert s.xl_case(marked) == "LR-1 · Marked lost in Admin" and repo.get_loan(2).lost_case is None
    # History keeps the change-log row only, not the case's copy of it.
    assert [e.kind for e in loan_events(repo, 1)] == [EventKind.ADMIN]
    assert repo.next_lost_case_number() == 2
    conn.close()


def test_version_9_cases_keep_their_steps_and_proof_and_can_be_edited(tmp_path):
    """Upgrading a version-9 database (before 16 Nov 2026): every case and step is kept,
    the steps still can't be changed, and cases get an item note and edits."""
    path = tmp_path / "pawnshop.db"
    conn = sqlite3.connect(path, isolation_level=None)
    for step in db.MIGRATIONS[:9]:
        step(conn)
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES ('schema_version', '9')")
    conn.execute(
        """
        INSERT INTO loans (id, item_code, pawn_date, original_amount, customer_name, address, description,
            current_amount, current_rate, current_start_date, forfeit_from_date, created_at, updated_at)
        VALUES (1, 'B-19', '2026-09-10', 455000, 'U Mya', 'Pyay Road', 'Gold necklace', 455000, '3',
            '2026-09-10', '2026-09-10', '2026-09-10 20:00:00', '2026-09-10 20:00:00')
        """
    )
    conn.execute(
        """
        INSERT INTO lost_cases (id, opened_at, customer_name, address, told_original_amount, come_back_on, status,
            loan_id, proof_id_name, proof_id_number, proof_village_head, proof_village, proof_letter_date, proof_signed)
        VALUES (1, '2026-10-14 10:00:00', 'U Mya', 'Pyay Road', 455000, '2026-10-28', 'proof', 1,
            'U Mya', ?, 'U Tin Maung', 'Ward 5', '2026-10-13', 1)
        """,
        (ID_NUMBER,),
    )
    conn.executemany(
        "INSERT INTO lost_case_steps (id, case_id, at, step, note, come_back_on, loan_id) VALUES (?, 1, ?, ?, ?, ?, ?)",
        [
            (1, "2026-10-14 10:00:00", "opened", None, "2026-10-21", None),
            (2, "2026-10-14 10:05:00", "linked", None, None, 1),
            (3, "2026-10-21 09:00:00", "visit", "Brought the letter", "2026-10-28", 1),
            (4, "2026-10-21 09:30:00", "proof", None, None, 1),
        ],
    )
    with pytest.raises(sqlite3.IntegrityError):  # version 9 had no edits
        conn.execute("INSERT INTO lost_case_steps (case_id, at, step) VALUES (1, '2026-10-21 10:00:00', 'edited')")
    conn.close()

    conn = db.connect(path)
    repo = Repo(conn, now=lambda: datetime(2026, 10, 21, 10, 0))
    assert db.schema_version(conn) == db.SCHEMA_VERSION
    case = repo.get_lost_case(1)
    assert (case.status, case.item_note, case.proof.id_number, case.proof.village) == (
        CaseStatus.PROOF, None, ID_NUMBER, "Ward 5"
    )
    steps = repo.lost_steps(1)
    assert [(step.id, step.step, step.note) for step in steps] == [
        (1, CaseStep.OPENED, None), (2, CaseStep.LINKED, None), (3, CaseStep.VISIT, "Brought the letter"),
        (4, CaseStep.PROOF, None),
    ]
    # The opened step kept no note then: it shows what the case remembers.
    assert s.step_text(steps[0], case, None, None) == (
        "Case opened. Remembers original amount 455,000. Come back 21 Oct 2026."
    )
    for sql in ("UPDATE lost_case_steps SET note = 'x'", "DELETE FROM lost_case_steps"):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(sql)
    case = repo.edit_lost_case(1, {"item_note": "Gold necklace"}, today=TODAY)
    assert case.item_note == "Gold necklace" and repo.lost_steps(1)[-1].step is CaseStep.EDITED
    assert repo.open_lost_case(new_case(), today=TODAY).number == "LR-2"
    conn.close()


# ============================================================== matching


def candidate(repo, loan):
    return Candidate.of(repo.get_loan(loan.id), repo.later_lines().get(loan.id, ()))


def test_names_addresses_and_items_are_searched_by_their_telling_words():
    assert name_words("U Mya") == ["mya"]
    assert name_words("Daw  Khin Khin") == ["khin", "khin"]
    assert name_words("ဦးအောင်ကျော်") == ["အောင်ကျော်"]  # the title is written without a space
    assert name_words("ဒေါ် နီနီဝင်း") == ["နီနီဝင်း"]
    assert address_words("No. 34, Pyay Road, Kamayut") == ["pyay", "kamayut"]
    assert address_words("အမှတ် ၁၂၊ ဗိုလ်ချုပ်လမ်း") == ["ဗိုလ်ချုပ်လမ်း"]
    assert item_words("a Gold  chain, 2 kyattha") == ["gold", "chain", "kyattha"]  # one-letter words don't count
    assert item_words("ရွှေ ဆွဲကြိုး") == ["ရွှေ", "ဆွဲကြိုး"]


def test_a_candidate_is_folded_once_for_every_search(repo):
    loan = add_loan(repo, name="Daw KHIN Khin", address="Thein Byu ROAD", item="Gold CHAIN")
    found = candidate(repo, loan)
    assert (found.name, found.address, found.description) == ("daw khin khin", "thein byu road", "gold chain")
    assert found.later_lines == ()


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
    assert possible_matches("U", "Road", Told(), loans, item="a") is None
    assert possible_matches("Daw Su", "Lanmadaw", Told(), loans) == []
    far = possible_matches("", "", Told(original_date=date(2026, 11, 20)), loans)
    assert far == []  # more than about a month away


def test_the_item_matches_a_loans_description_by_every_word(repo):
    necklace = add_loan(repo)
    chain = add_loan(repo, date(2026, 9, 2), 450_000, code="C-02", name="Ko Ko", address="Bahan",
                     item="Gold chain, 2 kyattha")
    silver = add_loan(repo, date(2026, 9, 3), 120_000, code="C-03", name="Ma Hla", address="Thaketa",
                      item="Silver chain")
    burmese = add_loan(repo, date(2026, 9, 4), 300_000, code="C-04", name="ဒေါ်ခင်မာ", address="Latha",
                       item="ရွှေဆွဲကြိုး ၁ ကျပ်သား")
    loans = [candidate(repo, loan) for loan in (necklace, chain, silver, burmese)]
    [found] = possible_matches("", "", Told(), loans, item="GOLD chain")
    assert (found.loan.id, found.hits) == (chain.id, (Hit.ITEM,))
    assert [m.loan.id for m in possible_matches("", "", Told(), loans, item="chain")] == [silver.id, chain.id]
    assert [m.loan.id for m in possible_matches("", "", Told(), loans, item="ဆွဲကြိုး")] == [burmese.id]
    assert possible_matches("", "", Told(), loans, item="gold ring") == []
    # With the rest: Name, Address, Item, Amount, Date, in that order.
    [best, *_] = possible_matches("U Mya", "Pyay Road", Told(original_amount=455_000), loans, item="necklace")
    assert (best.loan.id, best.hits) == (necklace.id, (Hit.NAME, Hit.ADDRESS, Hit.ITEM, Hit.AMOUNT))


def test_every_match_is_found_not_only_the_first_few(repo):
    loans = repo.add_loans([
        NewLoan(date(2026, 9, 1) + timedelta(days=i), f"A-{i}", f"U Mya {i}", "Pyay Road", 100_000 + i, "Gold ring")
        for i in range(40)
    ])
    found = possible_matches("U Mya", "", Told(), candidates(repo))
    assert len(found) == 40 and [m.loan.id for m in found] == [loan.id for loan in reversed(loans)]  # newest first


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


def search(lost, name="", address="", item="", amount=None):
    """Types in Find a loan, then the pause that runs the search."""
    form = lost.find_form
    form.name_input.setText(name)
    form.address_input.setText(address)
    form.item_input.setText(item)
    form.amount_input.set_value(amount)
    lost.search_timer.timeout.emit()


def case_texts(lost):
    return visible_texts(lost.case_scroll)


def test_the_tab_opens_on_find_a_loan_and_counts_who_is_due_back_today(shop):
    window = shop.window
    assert window.tab_bar.tabText(LOST) == "Lost receipts" and window.tab_bar.count() == 6
    assert not window.lost_badge.isVisible()
    lost = open_lost(shop)
    assert lost is window.lost and lost.isVisible()  # no lock page in front of it
    assert lost.pages.currentIndex() == FIND and lost.cases_button.text() == " Cases"
    assert lost.matches_note.text() == "Type the name, address, item or amount to see the possible loans."
    assert not lost.start_card.isVisible() and not lost.match_count.isVisible()
    shop.repo.open_lost_case(new_case(come_back=TODAY), today=TODAY)
    shop.repo.open_lost_case(new_case(name="Ko Thura"), today=TODAY)
    shop.store.lost_changed.emit()
    shop.settle()
    assert window.lost_badge.text() == "1" and window.lost_badge.isVisible()
    assert lost.cases_button.text() == " Cases · 1 due back today"
    lost.cases_button.click()
    assert lost.pages.currentIndex() == LIST
    assert [b.text() for b in lost.list_tabs.buttons.values()] == ["Due back today (1)", "Open (2)", "Closed (0)"]
    shop.set_today(TODAY + timedelta(days=7))  # a week later both are due
    assert window.lost_badge.text() == "2"
    window.tab_bar.setCurrentIndex(0)
    QTest.keyClick(window, Qt.Key.Key_6, Qt.KeyboardModifier.ControlModifier)
    assert window.pages.currentWidget() is lost


def test_find_a_loan_searches_as_staff_type_and_shows_every_match(shop):
    necklace = add_loan(shop.repo)
    chain = add_loan(shop.repo, date(2026, 9, 2), 450_000, code="C-02", name="U Mya Win",
                     address="12 Insein Road, Hlaing", item="Gold chain, 2 kyattha")
    lost = open_lost(shop)
    form = lost.find_form
    QTest.keyClicks(form.name_input, "U Mya")
    assert lost.search_timer.isActive() and lost.find_matches.cards == []  # once typing pauses
    lost.search_timer.timeout.emit()
    assert [card.loan_id for card in lost.find_matches.cards] == [necklace.id, chain.id]
    assert lost.match_count.text() == "2 loans match" and not lost.matches_note.isVisible()
    QTest.keyClicks(form.item_input, "gold chain")
    assert lost.search_timer.isActive()  # the item box searches too
    lost.search_timer.timeout.emit()
    shop.settle()
    assert [card.loan_id for card in lost.find_matches.cards] == [chain.id, necklace.id]
    texts = visible_texts(lost.find_matches.cards[0])
    assert {"✓ name", "✓ item"} <= set(texts) and "Gold chain, 2 kyattha" in texts
    assert [card.button.text() for card in lost.find_matches.cards] == ["Start a case"] * 2

    search(lost, name="Daw Su")
    assert lost.find_matches.cards == [] and lost.matches_note.isVisible()
    assert lost.matches_note.text() == "No loan matches. You can still start a case and keep looking."
    assert lost.no_loan_button.isVisible()
    for i in range(12):  # more than the old five
        add_loan(shop.repo, date(2026, 8, 1) + timedelta(days=i), 100_000 + i, code=f"A-{i}", name=f"Daw Su {i}")
    shop.store.loans_changed.emit()  # the search on screen runs again
    assert lost.match_count.text() == "12 loans match" and len(lost.find_matches.cards) == 10  # a batch at once
    lost.find_matches.batches.everything()  # the rest as the page is scrolled
    assert len(lost.find_matches.cards) == 12

    lost.clear_button.click()
    assert form.name_input.text() == "" and lost.find_matches.cards == []
    assert lost.matches_note.text() == "Type the name, address, item or amount to see the possible loans."
    shop.window.tab_bar.setCurrentIndex(0)  # nothing was started: the Counter takes the money as usual
    c = shop.find(necklace)
    assert not c.lost_block.isVisible() and c.total_box.isVisible() and c.main_button.isEnabled()


def test_start_a_case_from_a_match_and_the_counter_blocks_the_receipt(shop):
    loan = add_loan(shop.repo)
    lost = open_lost(shop)
    search(lost, name="U Mya", item="necklace")
    [card] = lost.find_matches.cards
    card.button.click()
    assert lost.start_card.isVisible() and card.button.text() == "Chosen" and lost.starting
    assert lost.start_card.title.text() == "Start case LR-1" and lost.save_case_button.text() == "Save case LR-1"
    assert lost.start_text.text() == (
        "For loan B-19 · Normal · first line 10 Sep 2026 · 455,000. While the case is open, the Counter blocks its receipt."
    )
    assert lost.come_back_input.value() == NEXT_WEEK
    lost.save_case_button.click()
    assert lost.start_error.text() == "Type the customer's name and address above to start a case."
    assert shop.repo.lost_cases() == []
    lost.find_form.address_input.setText("Pyay Road")
    lost.phone_input.setText("09 450 123 456")
    lost.save_case_button.click()
    assert lost.pages.currentIndex() == CASE
    case = lost.case
    assert (case.number, case.status, case.loan_id, case.phone, case.item_note) == (
        "LR-1", CaseStatus.FOUND, loan.id, "09 450 123 456", "necklace"
    )
    assert lost.case_title.text() == "LR-1 · U Mya" and lost.next_card.isVisible() and lost.block_note.isVisible()
    assert lost.told_tiles[-1].value.text() == "necklace"
    assert shop.repo.get_loan(loan.id).reported_lost
    assert lost.find_form.name_input.text() == "" and not lost.starting  # the search is ready for the next customer

    shop.window.tab_bar.setCurrentIndex(0)
    c = shop.find(loan)
    assert c.lost_block.isVisible() and c.total_box.isHidden()


def test_a_chosen_loan_that_leaves_the_matches_closes_the_start_box(shop):
    add_loan(shop.repo)
    lost = open_lost(shop)
    search(lost, name="U Mya")
    lost.find_matches.cards[0].button.click()
    assert lost.start_card.isVisible()
    search(lost, name="Ko Ko")
    assert not lost.start_card.isVisible() and lost.start_loan is None
    search(lost, name="U Mya")
    assert lost.find_matches.cards[0].button.text() == "Start a case"
    lost.find_matches.cards[0].button.click()
    lost.start_cancel.click()
    assert not lost.start_card.isVisible() and lost.find_matches.cards[0].button.text() == "Start a case"


def test_start_a_case_without_a_loan_and_link_it_later(shop):
    loan = add_loan(shop.repo)
    lost = open_lost(shop)
    search(lost, name="U Mya", address="Pyay Road", amount=455_000)
    lost.no_loan_button.click()
    assert lost.start_text.text() == "No loan yet: the case keeps looking for it."
    assert lost.find_matches.cards[0].button.text() == "Start a case"  # no loan chosen
    lost.save_case_button.click()
    case = lost.case
    assert (case.status, case.loan_id, case.told.original_amount) == (CaseStatus.SEARCHING, None, 455_000)
    assert not shop.repo.get_loan(loan.id).reported_lost  # nothing blocked yet
    assert lost.case_matches_title.isVisible() and lost.not_found_row.isVisible() and not lost.next_card.isVisible()
    lost.case_matches.cards[0].button.click()  # "This is the loan"
    assert lost.case.status is CaseStatus.FOUND and lost.case.loan_id == loan.id
    assert lost.loan_box.isVisible() and lost.block_note.isVisible() and not lost.case_matches_title.isVisible()
    assert lost.next_card.isVisible()


def test_a_loan_in_another_case_done_or_forfeited_cannot_be_chosen(shop):
    taken = add_loan(shop.repo)
    with_loan(shop.repo, taken)
    done = add_loan(shop.repo, code="B-20", name="U Mya Thein")
    shop.repo.redeem(done.id, today=TODAY, expected_total=482_500)
    old = add_loan(shop.repo, date(2025, 9, 1), 300_000, code="K-21", name="U Mya Aung")
    shop.repo.forfeit_loans([old.id], today=TODAY)
    lost = open_lost(shop)
    search(lost, name="U Mya")
    buttons = {card.loan_id: card.button for card in lost.find_matches.cards}
    assert (buttons[taken.id].text(), buttons[taken.id].isEnabled()) == ("In case LR-1", False)
    assert (buttons[done.id].text(), buttons[done.id].isEnabled()) == ("Already done", False)
    assert (buttons[old.id].text(), buttons[old.id].isEnabled()) == ("အပေါင်ဆုံး", False)  # Forfeited


def test_the_cases_search_by_name_address_item_or_case_number(shop):
    lost = open_lost(shop)
    for name, item in (("U Mya", None), ("Daw Khin Khin", "gold chain"), ("Ko Thura", "ring")):
        shop.repo.open_lost_case(new_case(name=name, address=f"{name} Street", item=item), today=TODAY)
    lost.cases_button.click()
    lost.list_tabs.buttons["open"].click()
    assert [card.case_id for card in lost.cards] == [1, 2, 3]
    shop.settle()
    assert "Item: gold chain" in visible_texts(lost.cards[1]) and not any(
        text.startswith("Item:") for text in visible_texts(lost.cards[0])
    )
    lost.search_input.setText("khin")
    assert [card.case_id for card in lost.cards] == [2]
    lost.search_input.setText("CHAIN")
    assert [card.case_id for card in lost.cards] == [2]
    lost.search_input.setText("lr-3")
    assert [card.case_id for card in lost.cards] == [3]
    lost.search_input.setText("nobody")
    assert lost.cards == [] and lost.list_empty.text() == "No cases match “nobody”."
    lost.search_input.clear()
    lost.list_tabs.buttons["due"].click()
    assert lost.list_empty.text() == "Nobody is due back today."
    lost.list_back.click()  # "Find a loan"
    assert lost.pages.currentIndex() == FIND


def test_the_counter_blocks_a_receipt_reported_lost_and_opens_its_case(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    with_loan(shop.repo, loan)
    c = shop.find(loan)
    assert [chip for chip in loan_chips(c.loan, TODAY)] == [("စာရွက်ပျောက်(LR-1)", "danger")]  # Burmese on the shop's list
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


def test_editing_a_case_on_screen(shop):
    case = shop.repo.open_lost_case(new_case(come_back=TODAY), today=TODAY)
    lost = open_lost(shop)
    lost.open_case(case.id)
    assert lost.edit_button.isVisible() and lost.told_tiles[-1].value.text() == "—"
    lost.edit_button.click()
    assert lost.edit_card.isVisible() and not lost.visit_card.isVisible() and not lost.next_card.isVisible()
    form = lost.edit_form
    assert (form.name_input.text(), form.address_input.text(), form.phone_input.text(), form.amount_input.value()) == (
        "U Mya", "Pyay Road", "", 455_000
    )
    assert lost.edit_come_back.value() == TODAY
    form.name_input.clear()
    lost.edit_yes.click()
    assert lost.edit_error.text() == "Type at least the name and the address."
    form.name_input.setText("U Mya Thein")
    form.phone_input.setText("09 450 123 456")
    form.item_input.setText("Gold chain")
    lost.edit_come_back.set_value(TODAY - timedelta(days=1))
    lost.edit_yes.click()
    assert lost.edit_error.text() == "The come-back date can't be before today."
    lost.edit_come_back.set_value(NEXT_WEEK)
    lost.edit_yes.click()
    case = lost.case
    assert (case.customer_name, case.phone, case.item_note, case.come_back_on) == (
        "U Mya Thein", "09 450 123 456", "Gold chain", NEXT_WEEK
    )
    assert lost.edit_card.isHidden() and lost.visit_card.isVisible()
    assert lost.case_title.text() == "LR-1 · U Mya Thein" and lost.told_tiles[-1].value.text() == "Gold chain"
    shop.settle()
    assert (
        "Case edited: name U Mya → U Mya Thein; phone – → 09 450 123 456; item – → Gold chain; "
        "come back 21 Oct 2026 → 28 Oct 2026."
    ) in case_texts(lost)
    lost.edit_button.click()  # saved again with nothing changed: no new step
    lost.edit_yes.click()
    assert [step.step for step in shop.repo.lost_steps(case.id)].count(CaseStep.EDITED) == 1
    lost.edit_button.click()
    lost.edit_no.click()
    assert lost.edit_card.isHidden()
    cancel_lost(lost)
    assert lost.closed_card.isVisible() and not lost.edit_button.isVisible()  # a closed case is kept as it was


def cancel_lost(lost, password=PASSWORD):
    """Cancel lost receipt, with no phone added: the first line ticked, the reason as filled in, the password."""
    lost.receipt_found_button.click()
    lost.found_tick.setChecked(True)
    lost.found_password.setText(password)
    lost.found_yes.click()


def test_cancel_lost_receipt_checks_the_first_line_says_why_and_needs_the_boss(shop):
    """Spec 3.10 (24 Nov 2026): the customer found the receipt. Staff check its first line, say why
    ("Receipt found" to start with), and the boss says OK (here, with no phone added, the password):
    the block on the Counter protects a stolen receipt too. The loan is exactly as before."""
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    case = with_loan(shop.repo, loan)
    row = "SELECT * FROM loans WHERE id = ?"
    before = tuple(shop.repo.conn.execute(row, (loan.id,)).fetchone())
    lost = open_lost(shop)
    lost.open_case(case.id)
    assert lost.receipt_found_button.text() == "Cancel lost receipt"
    lost.receipt_found_button.click()
    assert lost.found_card.isVisible() and not lost.visit_card.isVisible()
    assert lost.found_card.title.text() == "Cancel the lost receipt LR-1?"
    assert lost.found_tick.sentence.text() == "The receipt's first line matches the loan: 10 Sep 2026 · 455,000"
    assert lost.found_reason.text() == "Receipt found" and lost.found_password.holder.isVisible()
    lost.found_yes.click()
    assert lost.found_error.text() == "Check the receipt's first line, then tick it."
    lost.found_tick.setChecked(True)
    lost.found_reason.setText("")
    lost.found_yes.click()
    assert lost.found_error.text() == "Say why the lost receipt is cancelled."
    lost.found_reason.setText("Receipt found in her other bag")
    lost.found_yes.click()
    assert lost.found_error.text() == "Type the password to close the case."
    lost.found_password.setText("wrong")
    lost.found_yes.click()
    assert lost.found_error.text() == "That is not the password. Try again." and shop.repo.get_lost_case(case.id).is_open
    lost.found_password.setText(PASSWORD)
    lost.found_yes.click()
    assert lost.case.status is CaseStatus.RECEIPT_FOUND and lost.closed_card.isVisible()
    assert tuple(shop.repo.conn.execute(row, (loan.id,)).fetchone()) == before  # the loan never changed: exactly as it was
    [step] = [x for x in shop.repo.lost_steps(case.id) if x.step is CaseStep.RECEIPT_FOUND]
    assert step.note == "Receipt found in her other bag"
    assert s.step_text(step, lost.case, None, None) == (
        "Lost receipt cancelled, with the boss's OK: Receipt found in her other bag. The loan is as it was;"
        " the Counter works normally again.")
    kinds = [e.kind for e in loan_events(shop.repo, loan.id)]  # History keeps both: the report and the cancel
    assert kinds.count(EventKind.LOST) == 3  # opened, linked, cancelled
    shop.window.tab_bar.setCurrentIndex(0)
    c = shop.find(loan)
    assert not c.lost_block.isVisible() and c.total_box.isVisible()


def test_cancel_lost_receipt_asks_the_boss_on_his_phone_once_one_is_added(shop):
    from helpers import add_app, app_approves

    app = add_app(shop)
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    case = with_loan(shop.repo, loan)
    lost = open_lost(shop)
    lost.open_case(case.id)
    lost.receipt_found_button.click()
    assert not lost.found_password.holder.isVisible()  # his phone is asked instead
    lost.found_tick.setChecked(True)
    lost.found_yes.click()
    request = shop.phones.signin.asking()
    assert request.action == "Cancel the lost receipt LR-1 · B-19 · Normal · Receipt found"
    assert shop.repo.get_lost_case(case.id).is_open  # nothing until he says OK
    app_approves(shop.phones.signin, app, request.id)
    lost.found_ok.panel.poll()
    shop.settle()
    assert shop.repo.get_lost_case(case.id).status is CaseStatus.RECEIPT_FOUND


def test_a_case_whose_item_went_out_without_the_receipt_cant_be_cancelled(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    case = with_loan(shop.repo, loan)
    shop.repo.redeem_without_receipt(case.id, today=TODAY, proof_checked=True,
                                     expected_total=shop.repo.quote_redeem(shop.repo.get_loan(loan.id), TODAY).total)
    lost = open_lost(shop)
    lost.open_case(case.id)
    assert not lost.other_card.isVisible()  # no Cancel lost receipt for it
    assert lost.closed_text.text().endswith(
        "This case can't be cancelled: the item was given out without the receipt. Any correction is made in Admin.")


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


def test_redeem_without_receipt_needs_the_tick_and_the_password_then_the_old_receipt_is_shown(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    case = with_loan(shop.repo, loan)
    lost = open_lost(shop)
    lost.open_case(case.id)
    assert lost.next_card.isVisible() and lost.redeem_button.isEnabled()
    lost.redeem_button.click()
    assert lost.redeem_card.isVisible() and not lost.next_card.isVisible()
    assert lost.redeem_total_label.text() == "482,500"
    assert lost.redeem_yes.text() == "Collect 482,500 Ks and release item"
    assert lost.r_interest.chip.text() == "Rounded up 200"
    assert not lost.proof_checked_box.isChecked() and lost.redeem_note.toPlainText() == ""
    lost.redeem_password.setText(PASSWORD)
    lost.redeem_yes.click()
    assert lost.redeem_error.text() == "Tick “Proof checked on paper” once the shop has checked it."
    assert shop.repo.get_loan(loan.id).status is Status.ACTIVE
    lost.proof_checked_box.click()
    assert lost.proof_checked_box.isChecked()
    lost.redeem_password.clear()
    lost.redeem_yes.click()
    assert lost.redeem_error.text() == "Type the password to redeem."
    lost.redeem_note.setPlainText("Village head letter and ID card seen")
    lost.redeem_password.setText(PASSWORD)
    lost.redeem_yes.click()
    assert lost.done_card.isVisible() and lost.done_code.text() == "B-19 · ပုံမှန်"
    assert lost.done_collected.text() == "Collected 482,500 Ks from U Mya (LR-1)."
    texts = visible_texts(lost.done_card)
    assert s.KEEP_PAWNED in texts and "Keep the proof papers with the paper book, marked LR-1." in texts
    assert shop.repo.get_loan(loan.id).status is Status.DONE
    assert shop.repo.lost_steps(case.id)[-1].note == "Village head letter and ID card seen"
    shop.settle()
    assert (
        "Redeemed without receipt; proof checked on paper. Collected 482,500 Ks. Item B-19 · Normal released. "
        "Note: Village head letter and ID card seen"
    ) in case_texts(lost)

    shop.window.tab_bar.setCurrentIndex(0)
    c = shop.find(loan)  # the old receipt turns up
    assert c.done_notice.isHidden() and c.lost_block.isVisible()
    assert c.lost_block.title.text() == "Redeemed without the receipt on 21 Oct 2026"
    assert c.lost_block.text.text() == "Case LR-1 · Proof checked on paper."
    assert c.lost_block.instruction.text() == "This receipt is no longer valid. Keep it and tell the boss."


def test_going_back_from_the_redeem_unticks_the_proof(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    case = with_loan(shop.repo, loan)
    lost = open_lost(shop)
    lost.open_case(case.id)
    lost.redeem_button.click()
    lost.proof_checked_box.click()
    lost.redeem_note.setPlainText("Seen")
    lost.redeem_no.click()
    assert lost.next_card.isVisible() and lost.redeem_card.isHidden()
    lost.redeem_button.click()
    assert not lost.proof_checked_box.isChecked() and lost.redeem_note.toPlainText() == ""


def test_a_wrong_password_redeems_nothing(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    case = with_loan(shop.repo, loan)
    lost = open_lost(shop)
    lost.open_case(case.id)
    lost.redeem_button.click()
    lost.proof_checked_box.click()
    lost.redeem_password.setText("1234")
    lost.redeem_yes.click()
    assert lost.redeem_error.text() == "That is not the password. Try again."
    assert shop.repo.get_loan(loan.id).status is Status.ACTIVE


def test_an_old_case_shows_its_proof_with_the_id_number_partly_hidden(shop):
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="B-19", name="U Mya")
    case = old_proof_case(shop.repo, loan)
    lost = open_lost(shop)
    lost.open_case(case.id)
    shop.settle()
    texts = case_texts(lost)
    assert any(text.startswith(f"Proof recorded: ID U Mya ({HIDDEN_ID})") for text in texts)
    assert not any(ID_NUMBER in text for text in texts)
    assert lost.next_card.isVisible() and lost.edit_button.isVisible()
    lost.redeem_button.click()
    lost.proof_checked_box.click()
    lost.redeem_password.setText(PASSWORD)
    lost.redeem_yes.click()
    assert lost.done_card.isVisible()
    shop.window.tab_bar.setCurrentIndex(0)
    c = shop.find(loan)
    assert c.lost_block.text.text() == (
        f"Case LR-1 · ID: U Mya, {HIDDEN_ID} · Village head letter from U Tin Maung, Ward 5, Kamayut, "
        "dated 19 Oct 2026 · Signed in the paper book."
    )


def test_id_numbers_are_partly_hidden_without_the_password():
    assert s.hidden_id_number(ID_NUMBER) == HIDDEN_ID
    assert s.hidden_id_number("၁၂/ကမရ(နိုင်)၁၂၃၄၅၆") == "၁၂/ကမရ(နိုင်)••••၅၆"  # Myanmar digits too
    assert s.hidden_id_number(f"{ID_NUMBER} (old card)") == f"{HIDDEN_ID} (old card)"
    assert s.hidden_id_number("AB12CD") == "••••CD"  # no long number: only the last two characters


# ============================================================== History and Excel


def every_step(repo):
    """A case through every step on 21 Oct 2026, a second closed as not found."""
    clock = {"now": datetime(2026, 10, 21, 9, 0)}
    repo.now = lambda: clock["now"]

    def at(hour, minute=0):
        clock["now"] = datetime(2026, 10, 21, hour, minute)

    loan = add_loan(repo, date(2026, 9, 10))
    at(10)
    case = repo.open_lost_case(new_case(item="gold necklace"), today=TODAY)
    at(10, 5)
    repo.link_lost_case(case.id, loan.id)
    at(11)
    repo.add_lost_visit(case.id, "Asked for the village head letter", NEXT_WEEK, today=TODAY)
    at(12)
    repo.edit_lost_case(case.id, {"item_note": "gold necklace with a heart", "phone": "09 450 123 456"}, today=TODAY)
    at(14, 5)
    repo.redeem_without_receipt(case.id, today=TODAY, expected_total=482_500, proof_checked=True,
                                note="Letter from U Tin Maung seen")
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
        ("LR-1", CaseStep.OPENED), ("LR-1", CaseStep.LINKED), ("LR-1", CaseStep.VISIT), ("LR-1", CaseStep.EDITED),
        ("LR-1", CaseStep.REDEEMED), ("LR-2", CaseStep.OPENED), ("LR-2", CaseStep.NOT_FOUND),
    ]
    full = s.IdNumber.FULL
    assert s.lost_event_text(lost[0], full) == (
        "LR-1: Case opened. Remembers original amount 455,000. Come back 28 Oct 2026. Item: gold necklace."
    )
    assert lost[0].snapshot is None and lost[1].snapshot.item_code == "B-19"  # the loan from when it was linked
    assert s.lost_event_text(lost[3], full) == (
        "LR-1: Case edited: item gold necklace → gold necklace with a heart; phone – → 09 450 123 456."
    )
    assert s.lost_event_text(lost[4], full) == (
        "LR-1: Redeemed without receipt; proof checked on paper. Collected 482,500 Ks. Item B-19 · Normal released. "
        "Note: Letter from U Tin Maung seen"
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


def test_history_shows_an_old_cases_proof_with_the_full_id(shop):
    loan = add_loan(shop.repo)
    case = old_proof_case(shop.repo, loan)
    shop.repo.redeem_without_receipt(case.id, today=TODAY, expected_total=482_500, proof_checked=True)
    lost = [e for e in day_events(shop.repo, TODAY) if e.kind is EventKind.LOST]
    assert [e.step.step for e in lost] == [CaseStep.OPENED, CaseStep.LINKED, CaseStep.PROOF, CaseStep.REDEEMED]
    assert s.lost_event_text(lost[3], s.IdNumber.FULL) == (
        "LR-1: Redeemed without receipt. Collected 482,500 Ks. Item B-19 · Normal released."
    )
    history = shop.open_tab(4)
    history.filters.buttons[EventKind.LOST].click()
    shop.settle()
    assert any(f"ID U Mya ({ID_NUMBER})" in text for text in visible_texts(history.table))  # behind the password


def test_no_excel_file_has_an_id_number(shop, tmp_path):
    every_step(shop.repo)
    old = add_loan(shop.repo, code="B-30", name="U Mya Win")
    case = old_proof_case(shop.repo, old)
    shop.repo.redeem_without_receipt(case.id, today=TODAY, expected_total=482_500, proof_checked=True)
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
    assert any(cell.startswith("LR-3: Proof recorded: ID U Mya, village head letter from U Tin Maung") for cell in cells)
    assert any(cell.startswith("LR-1: Case edited: item gold necklace → gold necklace with a heart") for cell in cells)
    assert any(cell.startswith("LR-1: Redeemed without receipt; proof checked on paper.") for cell in cells)
    assert "Without the receipt · case LR-1" in cells
    assert "LR-1 · Redeemed without receipt" in cells  # the loan list's Lost receipt case column
    rows = list(load_workbook(history_path).active.iter_rows(values_only=True))
    totals = [row[12] for row in rows if row[12] is not None and isinstance(row[12], int)]
    assert totals == [482_500, 482_500]  # each redeem's money once: not again on its case step
