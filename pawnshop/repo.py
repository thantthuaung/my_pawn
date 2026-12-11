# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Reads and writes for loans, transactions, write jobs, settings and the change log.

Every money action runs in one database transaction (spec section 5): the loan
update, the transaction row and the write job are saved together or not at
all. Amounts are always recalculated here from the saved loan using calc.py,
and must match the total the screen showed the customer.

No Qt here. The screens wrap this and send the Qt signals.
"""
from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, replace
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from enum import StrEnum

from pawnshop import calc
from pawnshop.db import highest_item_number, transaction

SAMPLE_MARKER = "sample_data"  # setting that marks a sample (test) database
GO_LIVE = "go_live_date"  # the first day the shop used the app (spec 10.6)
SHOP_NAME = "shop_name"  # who this copy is licensed to (About)
SPECIAL_RATE = "special_rate"  # the change log's name for the boss's switch (spec 3.13)
LATE_ENTRY = "late_entry"  # the change log's name for a late receipt typed in at Night entry (spec 6.4)
PAST_FORFEIT_PAYMENT = "past_forfeit_payment"  # the boss allowed a payment past the 1-year date (spec 6.2)
PAYMENT_NOTE = "payment_note"  # Admin corrected a payment's note (11 Dec 2026): old and new note
ADD_MONEY_CANCELLED = "add_money_cancelled"  # the boss cancelled an Add money before writing its line (spec 3.14)
# A redeem, renewal or partial payment taken today on the wrong loan, cancelled with the boss's OK (spec 3.15):
# old_value the payment's type, new_value JSON (the payment, the money given back, its receipt line).
PAYMENT_CANCELLED = "payment_cancelled"
CANCELLABLE = ("redeem", "renew", "partial")  # TxType values: Add money has its own Cancel (spec 3.14)
CANT_CANCEL_LOST = "it was redeemed without the receipt (a lost-receipt case): any correction is made in Admin"
CANT_CANCEL_OLD = "it was taken before this version of the app could cancel payments: any correction is made in Admin"
CANT_CANCEL_CHANGED = "the loan changed after it, so it can't be cancelled here: any correction is made in Admin"
CANT_CANCEL_TWICE = "it is cancelled already"
CANT_CANCEL_NOT_LATEST = "only the loan's newest payment of today can be cancelled"
# Payments taken on paper while the PC was off, entered later (Boss OK 0.3.0 stage 6, 25 Nov 2026)
PAPER_DAY = "paper_day"  # the change log: the boss's OK to enter a day's paper payments (old_value: the day)
PAPER_PAYMENT = "paper_payment"  # the change log: one paper payment entered (old_value: its type)
PAPER_MISMATCH = "paper_mismatch"  # one that didn't match the day's total: what was typed (never the total)
PAPER_RETRY = "paper_retry"  # the boss's OK for one more try, after PAPER_TRIES that didn't match
PAPER_TRIES = 3  # mismatches for one item in a day, then each try needs the boss's OK
RATE_KEYS = ("rate_low", "rate_high", "rate_threshold")
# A cancelled renewal or partial payment whose line the boss hadn't written: its receipt job closes with this
CANCELLED_BEFORE_WRITTEN = "Payment cancelled before the boss wrote this line"
LARGE_AMOUNT = "large_amount"  # Night entry asks before adding a loan above it (spec 6.4)
DEFAULT_LARGE_AMOUNT = 20_000_000
AUTHORSHIP = ("author", "created_year")  # who made the app (db migration 5); never changed
# The boss's phones (spec 6.12): kept in the database, so every backup carries them. JSON
# (the settings, the phones) and PEM texts (the laptop's key and certificate).
PHONE_SETTINGS, PHONES = "phone_settings", "phones"
PHONE_PEMS = {"laptop": "phone_laptop", "laptop_key": "phone_laptop_key"}
PHONE_KEYS = (PHONE_SETTINGS, PHONES, *PHONE_PEMS.values())
PHONE_LOG = "phone"  # the change log's name for phone sign-in rows (old_value: what happened; new_value: JSON)
# The boss's OKs: how each request ended (Admin → Change log → Boss's OKs only; the app's recent OKs).
PHONE_OKS = ("approved", "refused", "expired", "cancelled", "check_failed")
FETCH_LOG = "fetch"  # the change log's name for Boss OK's Items to fetch: done, put_back or not_done (spec 6.12)
# Boss OK's closing summary (spec 6.12, 0.2.4): when it goes ("HH:MM", Admin → Boss's phones; 6:00 pm until set),
# and the change log's name for one sent to a phone (old_value "sent"; new_value: JSON, its figures).
CLOSING_TIME = "closing_time"
DEFAULT_CLOSING_TIME = time(18, 0)
# Boss OK 0.3.0: when the shop opens ("HH:MM", Admin, next to the closing time; 9:00 AM until set): between
# it and the closing time, a phone's copy older than 15 minutes shows amber while the laptop isn't connected.
OPENING_TIME = "opening_time"
DEFAULT_OPENING_TIME = time(9, 0)
SUMMARY_LOG = "closing_summary"
SUMMARY_AT_CLOSING_TIME, SUMMARY_APP_CLOSING = "closing_time", "app_closing"  # why it was made
COPY_LOG = "copy"  # the change log's name for the phones' live copies (Boss OK 0.3.0): full, differed, deleted
_PROTECTED_SETTINGS = {
    "password_hash", "password_salt", "schema_version", SAMPLE_MARKER, GO_LIVE, SHOP_NAME, *AUTHORSHIP, *PHONE_KEYS,
    CLOSING_TIME, OPENING_TIME,
}
BOSS_SCREEN_ON, CUSTOMER_SCREEN_ON = "boss_screen_on", "customer_screen_on"  # which screen shows them
CUSTOMER_SCREEN_OPEN = "customer_screen_open"  # "1" while it is open, so it opens again on start
APP_SIZE = "app_size"  # how large the main window is drawn (spec 6.11): one of APP_SIZES
APP_SIZE_FIT = "fit"
APP_SIZES = (APP_SIZE_FIT, "100", "90", "80", "75", "67")  # Fit to screen (when not set), then whole percents (75 and 67: 11 Dec 2026)
WORDS = "words"  # Admin → Screens → Words (11 Dec 2026): the shop's Burmese words, or English everywhere
WORDS_BURMESE, WORDS_ENGLISH = "burmese", "english"
WORDS_CHOICES = (WORDS_BURMESE, WORDS_ENGLISH)  # Burmese when not set
# About this computer, not Admin changes, so saved without a change-log row.
REMEMBERED_SETTINGS = {
    "export_folder", "last_backup_at", "last_backup_file", BOSS_SCREEN_ON, CUSTOMER_SCREEN_ON, CUSTOMER_SCREEN_OPEN,
    APP_SIZE, WORDS,
}
# A restore brings back the records, but these stay as they were on this computer.
KEPT_ON_RESTORE = ("password_hash", "password_salt", "backup_folder", SAMPLE_MARKER, *sorted(REMEMBERED_SETTINGS))


class Status(StrEnum):
    ACTIVE = "active"
    DONE = "done"
    FORFEITED = "forfeited"


class TxType(StrEnum):
    PAWN = "pawn"
    RENEW = "renew"
    PARTIAL = "partial"
    REDEEM = "redeem"
    FORFEIT = "forfeit"
    ADD_MONEY = "add_money"  # more money on the same item (spec 3.14)


class ItemType(StrEnum):
    """What kind of item it is (spec 3.11): a label shown with the item code."""

    NORMAL = "normal"
    SMALL_BOX = "small_box"
    PACKAGE = "package"


class CaseStatus(StrEnum):
    """Where a lost-receipt case is (spec 3.10)."""

    SEARCHING = "searching"  # no loan linked yet
    FOUND = "found"  # loan linked, waiting for the proof
    PROOF = "proof"  # proof recorded, ready to redeem
    REDEEMED = "redeemed"  # closed: redeemed without the receipt
    RECEIPT_FOUND = "receipt_found"  # closed: the customer found the receipt
    NOT_FOUND = "not_found"  # closed: no matching loan
    MARKED = "marked"  # closed: marked "Receipt lost" in Admin, before cases (db migration 4)


class CountStatus(StrEnum):
    """Where a payment sent to be counted is (spec 3.12)."""

    WAITING = "waiting"
    COUNTED = "counted"  # saved as a payment
    CANCELLED = "cancelled"  # dropped: nothing saved


OPEN_CASES = (CaseStatus.SEARCHING, CaseStatus.FOUND, CaseStatus.PROOF)
BLOCKING_CASES = (CaseStatus.FOUND, CaseStatus.PROOF)  # the Counter blocks the loan's receipt


def case_number(case_id: int) -> str:
    """LR-12: what staff write on the paper book and the customer is told."""
    return f"LR-{case_id}"


class CaseStep(StrEnum):
    OPENED = "opened"  # note: what they remembered and the item, as JSON (cases from 16 Nov 2026)
    LINKED = "linked"  # the loan was found
    VISIT = "visit"
    PROOF = "proof"  # recorded by cases before 16 Nov 2026; the proof is checked on paper now
    EDITED = "edited"  # note: each changed detail, before and after, as JSON
    REDEEMED = "redeemed"
    RECEIPT_FOUND = "receipt_found"
    NOT_FOUND = "not_found"
    MARKED = "marked"


# ------------------------------------------------------------------ errors


class RepoError(Exception):
    """Base class. The screens turn these into friendly messages."""


class NotFound(RepoError):
    pass


class NotActive(RepoError):
    """The loan is done or forfeited, so there is nothing to collect."""


class QuoteChanged(RepoError):
    """The amount to collect changed since the screen showed it."""


class ItemCodeInUse(RepoError):
    """A saved item code is never used again (spec 3.11)."""

    def __init__(self, item_code: str):
        super().__init__(f"item code {item_code} is already used by another loan")
        self.item_code = item_code


class NoYearLetter(RepoError):
    """The year has no letter yet, so it can't give item numbers (spec 3.11)."""

    def __init__(self, year: int):
        super().__init__(f"{year} has no letter yet")
        self.year = year


class ItemNumberOutOfOrder(RepoError):
    """Numbers are continuous: this one is not the next (spec 3.11)."""

    def __init__(self, item_code: str, expected: str):
        super().__init__(f"{item_code} is not the next number; the next is {expected}")
        self.item_code = item_code
        self.expected = expected


class ItemNumberNotGiven(RepoError):
    """Admin: a code in a year's series that the series hasn't reached yet."""

    def __init__(self, item_code: str, next_code: str):
        super().__init__(f"{item_code} hasn't been given yet; the next number is {next_code}")
        self.item_code = item_code
        self.next_code = next_code


class LetterTaken(RepoError):
    """A letter belongs to one year only."""

    def __init__(self, letter: str, year: int):
        super().__init__(f"{letter} is already the letter for {year}")
        self.letter = letter
        self.year = year


class LetterInUse(RepoError):
    """A year's letter can't change once a number has been saved with it."""

    def __init__(self, letter: str, year: int):
        super().__init__(f"{letter} has been used for {year}, so it can't change")
        self.letter = letter
        self.year = year


class NextNumberUsed(RepoError):
    """The next number can't be one already used."""

    def __init__(self, item_code: str, lowest: str):
        super().__init__(f"{item_code} is already used; the next number must be {lowest} or higher")
        self.item_code = item_code
        self.lowest = lowest


class InvalidInput(RepoError):
    pass


class ReceiptWithBoss(RepoError):
    """Renew and partial payment wait until the boss gives the receipt back (spec 3.9)."""

    def __init__(self, job: WriteJob):
        super().__init__(f"receipt No. {job.job_number} is still with the boss")
        self.job = job


class BeforeGoLive(RepoError):
    """A receipt from before the app started: it stays in the paper book (spec 10.6)."""

    def __init__(self, item_code: str, go_live: date):
        super().__init__(f"{item_code} is from before the app started on {go_live}")
        self.item_code = item_code
        self.go_live = go_live


class NotAsWritten(RepoError):
    """A payment taken on paper doesn't match that day's total. The total is never told (25 Nov 2026:
    else a wrong amount typed once would give the right one); the change log has what was typed."""

    def __init__(self, item_code: str, day: date, tries: int):
        self.item_code, self.day, self.tries = item_code, day, tries
        super().__init__(f"this doesn't match {item_code}'s total on {day}")


class PaperNeedsOk(RepoError):
    """PAPER_TRIES paper payments for this item didn't match today: another try needs the boss's OK."""

    def __init__(self, item_code: str, tries: int):
        self.item_code, self.tries = item_code, tries
        super().__init__(f"{tries} tries for {item_code} didn't match: another needs the boss's OK")


class PaperOutOfOrder(RepoError):
    """Paper payments for one loan go in date order: none before its newest saved payment."""

    def __init__(self, item_code: str, newest: date, day: date):
        self.item_code, self.newest, self.day = item_code, newest, day
        super().__init__(f"{item_code} already has a payment on {newest}, after {day}")


class ReportedLost(RepoError):
    """The receipt was reported lost: the Counter takes no money for it (spec 3.10)."""

    def __init__(self, case_id: int):
        super().__init__(f"the receipt was reported lost (case {case_number(case_id)})")
        self.case_id = case_id


class PastForfeitDate(RepoError):
    """Past its 1-year date: each payment needs the boss's OK first, given for that loan
    and not used by another payment (spec 6.2)."""

    def __init__(self, item_code: str, since: date, problem: str = "the boss allows the payment first"):
        super().__init__(f"{item_code} is past its 1-year date (since {since}): {problem}")
        self.item_code = item_code
        self.since = since


class PaidAhead(RepoError):
    """Paid ahead: no money is added until that date (spec 3.14)."""

    def __init__(self, item_code: str, until: date):
        super().__init__(f"{item_code} is paid until {until}")
        self.item_code = item_code
        self.until = until


class WaitingToBeCounted(RepoError):
    """The loan's money is being counted, so its figures can't change (spec 3.12)."""

    def __init__(self, number: int):
        super().__init__(f"it is waiting to be counted (Count {number})")
        self.number = number


class LineState(StrEnum):
    WRITTEN = "written"
    WAITING = "waiting"  # with the boss
    NOT_WRITTEN = "not_written"  # job closed before the boss wrote it (loan redeemed)
    CROSSED_OUT = "crossed_out"  # its payment was cancelled after the boss wrote it: he crosses it out (spec 3.15)


# ------------------------------------------------------------ data classes


@dataclass(frozen=True)
class NewLoan:
    """One loan typed in at Night entry."""

    pawn_date: date
    item_code: str
    customer_name: str
    address: str
    original_amount: int
    description: str
    item_type: ItemType = ItemType.NORMAL
    special_rate: bool = False  # the boss's switch (spec 3.13)
    # A late receipt (spec 6.4): the Night entry day it was typed in on, after the boss changed
    # the date to the receipt's own, earlier day. None: an ordinary line, typed in on its day.
    late_entry_day: date | None = None


@dataclass(frozen=True)
class ItemSeries:
    """One year's item numbers (spec 3.11): its letter and the next number to give."""

    year: int
    letter: str
    next_number: int


def item_code(letter: str, number: int) -> str:
    """W-1234"""
    return f"{letter}-{number}"


def series_number(code: str, letter: str) -> int | None:
    """The number in a code of this letter's series (W-1234 → 1234), or None if it isn't one."""
    match = re.fullmatch(rf"{letter}-(\d+)", code)
    return int(match[1]) if match else None


@dataclass(frozen=True)
class Loan:
    id: int
    item_code: str
    item_type: ItemType
    pawn_date: date
    original_amount: int
    customer_name: str
    address: str
    description: str
    current_amount: int
    current_rate: Decimal
    current_start_date: date
    forfeit_from_date: date
    status: Status
    done_date: date | None
    created_at: str
    updated_at: str
    has_open_job: bool  # receipt is with the boss
    lost_case: int | None  # the newest lost-receipt case linked to the loan, if any
    lost_case_status: CaseStatus | None
    special_rate: bool  # the boss's switch is on (spec 3.13)
    count_number: int | None  # "Count 3" while its money is being counted (spec 3.12)

    @property
    def forfeit_date(self) -> date:
        return calc.forfeit_date(self.forfeit_from_date)

    @property
    def forfeitable_from(self) -> date:
        """The day after the forfeit date (spec 10.5)."""
        return calc.can_forfeit_from(self.forfeit_from_date)

    @property
    def reported_lost(self) -> bool:
        """An open case has this loan: the Counter blocks its receipt."""
        return self.lost_case_status in BLOCKING_CASES

    @property
    def lost_case_number(self) -> str | None:
        return None if self.lost_case is None else case_number(self.lost_case)

    @property
    def redeemed_without_receipt(self) -> bool:
        """Closed through a case, so the old receipt is no longer valid."""
        return self.lost_case_status is CaseStatus.REDEEMED


@dataclass(frozen=True)
class Snapshot:
    """The loan as it was when a transaction was saved; later Admin edits don't change it."""

    customer_name: str
    address: str
    item_code: str
    first_line_date: date  # the first line on the receipt: pawn date
    first_line_amount: int  # ... and original amount
    item_type: ItemType = ItemType.NORMAL
    special_rate: bool = False  # the boss's switch (spec 3.13); on the pawn row: on the pawn day


@dataclass(frozen=True)
class Transaction:
    id: int
    loan_id: int
    type: TxType
    business_date: date
    created_at: str
    months_owed: Decimal | None
    months_paid: Decimal | None
    rate_used: Decimal | None
    interest_exact_x100: int | None
    interest_collected: int | None
    rounding_diff_x100: int | None
    principal_paid: int | None
    total_paid: int | None
    new_amount: int | None
    new_start_date: date | None
    note: str | None
    snapshot: Snapshot
    money_given: int | None = None  # Add money: the money the boss gives the customer
    new_rate: Decimal | None = None  # Add money: the loan's rate from then on
    cancelled_at: str | None = None  # cancelled on the wrong loan (spec 3.15): kept, crossed out
    cancel_reason: str | None = None
    paper_entered_at: str | None = None  # taken on paper while the PC was off: entered then (stage 6)
    paper_ok: int | None = None  # ... with the boss's OK for its day (the change-log row)
    paper_ok_by: str | None = None  # ... given on his phone, or with the password on the PC

    @property
    def cancelled(self) -> bool:
        return self.cancelled_at is not None

    @property
    def on_paper(self) -> bool:
        return self.paper_entered_at is not None

    @property
    def interest_exact(self) -> Decimal | None:
        return None if self.interest_exact_x100 is None else calc.from_x100(self.interest_exact_x100)

    @property
    def rounding_diff(self) -> Decimal | None:
        return None if self.rounding_diff_x100 is None else calc.from_x100(self.rounding_diff_x100)


@dataclass(frozen=True)
class WriteJob:
    """A receipt waiting for the boss to write a new line (spec 3.9)."""

    id: int
    loan_id: int
    transaction_id: int
    job_date: date
    job_number: int
    line_date: date
    line_amount: int
    created_at: str
    given_back_at: str | None
    close_reason: str | None  # set when closed automatically, not given back by the boss
    type: TxType  # renew or partial
    customer_name: str
    item_code: str
    item_type: ItemType
    first_line_date: date  # the first line on the paper: pawn date
    first_line_amount: int  # ... and original amount
    money_given: int | None = None  # Add money: what the boss gives the customer with the line
    collected: int | None = None  # what was collected at the Counter (Add money: the interest, or 0)


@dataclass(frozen=True)
class CancelledPayment:
    """What a cancelled payment undid (spec 3.15): the money to give back, the receipt to give
    back, and what is left for the boss: the item back in its box, a written line crossed out."""

    transaction: Transaction
    customer_name: str
    item_code: str
    item_type: ItemType
    give_back: int  # all of it: interest and any part of the loan paid
    line_written: bool  # a renewal or partial payment whose new line the boss had written already
    put_back: bool  # a redeem whose item came out: back in its box (Boss OK: Put back)


@dataclass(frozen=True)
class CancelledAddMoney:
    """What the boss's Cancel undid (spec 3.14): the interest, if any, goes back to the customer."""

    customer_name: str
    item_code: str
    item_type: ItemType
    money_given: int
    interest: int


@dataclass(frozen=True)
class CountJob:
    """A payment sent to be counted (spec 3.12). No payment is saved until it is counted."""

    id: int
    loan_id: int
    job_date: date  # the business day: the payment is saved on this day
    job_number: int  # "Count 3"
    type: TxType  # redeem, renew or partial
    months_paid: Decimal | None  # renew
    principal_paid: int | None  # partial
    new_rate: Decimal | None  # partial: the rate picked when it was sent
    total: int
    customer_name: str
    item_code: str
    item_type: ItemType
    status: CountStatus
    created_at: str
    closed_at: str | None
    transaction_id: int | None  # the payment, once counted
    past_year_ok: int | None = None  # the boss's OK it was sent with (past the 1-year date)
    note: str | None = None  # staff's note, for the payment (11 Dec 2026)


@dataclass(frozen=True)
class WaitingLine:
    """All the Customer screen is ever given of a counting job (spec 6.10)."""

    customer_name: str
    total: int


@dataclass(frozen=True)
class ReceiptLine:
    line_date: date
    amount: int
    type: TxType  # pawn, renew or partial
    state: LineState


@dataclass(frozen=True)
class ActionResult:
    transaction: Transaction
    write_job: WriteJob | None  # None for redeem
    closed_jobs: tuple[WriteJob, ...] = ()  # redeem: jobs closed while with the boss


FETCH_COUNTING, FETCH_PAID, FETCH_CANCELLED = "counting", "paid", "cancelled"  # an item to fetch's state (0.2.3)


@dataclass(frozen=True)
class FetchItem:
    """A redeemed item for the boss to fetch (Boss OK's Items to fetch, spec 6.12): the
    redeem's own snapshot of the item and customer, and whether a phone marked it done.
    0.2.3: a Redeem sent to count is one at once, "counting" (its count job's figures, no
    payment yet), then "paid" when counted, or "cancelled": put it back."""

    id: int
    loan_id: int
    item_code: str
    item_type: ItemType
    description: str
    customer_name: str
    address: str
    total_paid: int  # counting or cancelled: what was to be paid
    principal_paid: int
    interest: int
    business_date: date
    came_out_at: str  # when it showed: Collect, or Send to count
    done_at: str | None
    done_by: str | None
    state: str = FETCH_PAID
    paid_at: str | None = None
    cancelled_at: str | None = None
    count_number: int | None = None  # "Count 3", when it was sent to count

    @property
    def done(self) -> bool:
        return self.done_at is not None


@dataclass(frozen=True)
class ClosingFigures:
    """What Boss OK's closing summary says (spec 6.12, 0.2.4)."""

    collected: int  # Reports → Counter report → Total collected, for the day (the same code)
    items_out: int  # items given back to customers that day: its redeems, of every kind
    with_boss: int  # receipts for the boss to write, not given back yet (from any day)
    not_done: int  # Items to fetch not marked Done yet (as the list shows them: the day's, and earlier ones)
    open_counts: int  # Send to count, not counted or cancelled yet (from any day)


@dataclass(frozen=True)
class ClosingSummary:
    """A closing summary made: for which day, when, why (closing time, or the app closing
    before it), and what it said."""

    id: int
    business_date: date
    made_at: str
    why: str
    figures: ClosingFigures


@dataclass(frozen=True)
class PhoneCopy:
    """How far a phone's live copy is (Boss OK 0.3.0), as Admin shows it."""

    phone_id: str
    phone: str
    change: int  # the newest change number it has
    caught_up_at: str | None  # when it last had the PC's newest
    checked_at: str | None  # its last full check, and whether it agreed
    check_ok: bool | None
    full_at: str | None  # its last fresh full copy


@dataclass(frozen=True)
class Payment:
    """One row of the Reports payments table."""

    transaction: Transaction
    customer_name: str
    item_code: str
    item_type: ItemType


@dataclass(frozen=True)
class Entry:
    """One loan of the Reports Entry report (spec 6.5)."""

    loan: Loan
    rate: Decimal  # on the pawn day: a later partial payment, switch or rate setting doesn't change it
    special_rate: bool  # on the pawn day
    late: bool = False  # typed in late, on a later day (its change log row, spec 6.4)


@dataclass(frozen=True)
class AuditEntry:
    id: int
    at: str
    loan_id: int | None
    item_code: str | None
    item_type: ItemType | None
    customer_name: str | None
    what: str
    old_value: str | None
    new_value: str | None
    reason: str | None


@dataclass(frozen=True)
class Told:
    """What a customer who lost the receipt remembers of it; any part may be unknown."""

    original_date: date | None = None
    original_amount: int | None = None
    renew_date: date | None = None
    new_amount: int | None = None  # after a partial payment

    def is_empty(self) -> bool:
        return all(value is None for value in vars(self).values())


@dataclass(frozen=True)
class NewLostCase:
    customer_name: str
    address: str
    phone: str | None
    told: Told
    come_back_on: date
    loan_id: int | None = None  # the loan, if staff found it at once
    item_note: str | None = None  # what item it is, in the customer's words ("gold chain")


@dataclass(frozen=True)
class Proof:
    """Checked from the ID card and the village head's letter (spec 3.10)."""

    id_name: str  # the full name, as on the ID card
    id_number: str
    village_head: str
    village: str  # village or ward
    letter_date: date
    signed: bool  # the customer signed in the paper book
    name_reason: str | None = None  # why the ID name is not the loan's name


@dataclass(frozen=True)
class LostCase:
    id: int
    opened_at: str
    customer_name: str  # as the customer gave it
    address: str
    phone: str | None
    told: Told
    come_back_on: date | None
    loan_id: int | None
    status: CaseStatus
    proof: Proof | None  # only cases from before 16 Nov 2026 recorded it
    transaction_id: int | None  # the redeem without the receipt
    closed_at: str | None
    item_note: str | None = None  # what item it is, in the customer's words

    @property
    def number(self) -> str:
        return case_number(self.id)

    @property
    def is_open(self) -> bool:
        return self.status in OPEN_CASES

    def due(self, today: date) -> bool:
        """Open, and the customer was to come back today or earlier."""
        return self.is_open and self.come_back_on is not None and self.come_back_on <= today


@dataclass(frozen=True)
class LostStep:
    """One step of a case: opened, loan linked, a visit, proof, and how it ended."""

    id: int
    case_id: int
    at: str
    step: CaseStep
    note: str | None  # a visit: what staff wrote; marked: the old Admin note
    come_back_on: date | None  # opened and visit
    loan_id: int | None  # the case's loan at the time


# ------------------------------------------------- converting to the database


def clean_text(value: str) -> str:
    """Trim spaces and keep Burmese (and all) text in one Unicode form (NFC)."""
    return unicodedata.normalize("NFC", value).strip()


def _has_phones(saved: str | None) -> bool:
    """The saved phone list (PHONES) has a phone in it."""
    try:
        return bool(saved and json.loads(saved))
    except ValueError:
        return False


def _decimal_text(value: Decimal) -> str:
    """Decimal('2.50') -> '2.5'. Decimal('3') -> '3'."""
    return f"{value.normalize():f}"


def _text(field: str, value: object) -> str:
    if not isinstance(value, str) or not clean_text(value):
        raise InvalidInput(f"{field} is required")
    return clean_text(value)


def _code(field: str, value: object) -> str:
    return _text(field, value).upper()


def _item_type(field: str, value: object) -> str:
    try:
        return ItemType(value).value
    except ValueError:
        raise InvalidInput(f"{field} must be one of {', '.join(ItemType)}") from None


NOTE_LONGEST = 120  # a payment's note (11 Dec 2026): one short line


def _note(value: object) -> str | None:
    """Staff's note on a payment (the Counter's Note box): one line, NOTE_LONGEST at most, or None."""
    text = _optional_text("note", value)
    if text is None:
        return None
    text = " ".join(text.split())
    if len(text) > NOTE_LONGEST:
        raise InvalidInput(f"a note is {NOTE_LONGEST} letters at most")
    return text or None


def _optional_text(field: str, value: object) -> str | None:
    if value is None:
        return None
    if not isinstance(value, str):
        raise InvalidInput(f"{field} must be text")
    return clean_text(value) or None


def _date(field: str, value: object) -> str:
    if type(value) is not date:
        raise InvalidInput(f"{field} must be a date")
    return value.isoformat()


def _optional_date(field: str, value: object) -> str | None:
    return None if value is None else _date(field, value)


def _kyat(field: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise InvalidInput(f"{field} must be whole kyat, more than 0")
    return value


def _rate(field: str, value: object) -> str:
    if not isinstance(value, Decimal) or not value.is_finite() or value <= 0:
        raise InvalidInput(f"{field} must be a Decimal percent, more than 0")
    return _decimal_text(value)


def _status(field: str, value: object) -> str:
    try:
        return Status(value).value
    except ValueError:
        raise InvalidInput(f"{field} must be one of {', '.join(Status)}") from None


# Every loan column that can be written, with its converter.
_LOAN_FIELDS: dict[str, Callable[[str, object], object]] = {
    "item_code": _code,
    "item_type": _item_type,
    "pawn_date": _date,
    "original_amount": _kyat,
    "customer_name": _text,
    "address": _text,
    "description": _text,
    "current_amount": _kyat,
    "current_rate": _rate,
    "current_start_date": _date,
    "forfeit_from_date": _date,
    "status": _status,
    "done_date": _optional_date,
}


def _loan_before(loan: Loan) -> dict[str, object]:
    """What a payment changes on its loan, as it was: a Cancel puts it back (spec 3.14, 3.15)."""
    return {
        "current_amount": loan.current_amount,
        "current_rate": _decimal_text(loan.current_rate),
        "current_start_date": loan.current_start_date.isoformat(),
        "forfeit_from_date": loan.forfeit_from_date.isoformat(),
    }


def _loan_back(before: dict) -> dict[str, object]:
    return _convert({
        "current_amount": before["current_amount"],
        "current_rate": Decimal(before["current_rate"]),
        "current_start_date": date.fromisoformat(before["current_start_date"]),
        "forfeit_from_date": date.fromisoformat(before["forfeit_from_date"]),
    })


def _convert(changes: dict[str, object]) -> dict[str, object]:
    unknown = set(changes) - set(_LOAN_FIELDS)
    if unknown:
        raise InvalidInput(f"unknown loan fields: {', '.join(sorted(unknown))}")
    return {field: _LOAN_FIELDS[field](field, value) for field, value in changes.items()}


# ---------------------------------------------- converting from the database


def _opt_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _opt_decimal(value: str | None) -> Decimal | None:
    return Decimal(value) if value is not None else None


def like_pattern(text: str) -> str:
    escaped = text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


# What loan_from_row reads: the loan and a few facts about it from other tables.
LOAN_FIELDS = """
    loans.*,
    EXISTS (SELECT 1 FROM write_jobs w
            WHERE w.loan_id = loans.id AND w.given_back_at IS NULL) AS has_open_job,
    (SELECT c.id FROM lost_cases c WHERE c.loan_id = loans.id ORDER BY c.id DESC LIMIT 1) AS lost_case,
    (SELECT c.status FROM lost_cases c WHERE c.loan_id = loans.id ORDER BY c.id DESC LIMIT 1)
        AS lost_case_status,
    (SELECT c.job_number FROM count_jobs c WHERE c.loan_id = loans.id AND c.status = 'waiting') AS count_number
"""
LOAN_SELECT = f"SELECT {LOAN_FIELDS} FROM loans"

_JOB_SELECT = """
    SELECT w.*, t.type, t.money_given, t.total_paid AS collected,
           l.customer_name, l.item_code, l.item_type, l.pawn_date, l.original_amount
    FROM write_jobs w
    JOIN transactions t ON t.id = w.transaction_id
    JOIN loans l ON l.id = w.loan_id
"""


def loan_from_row(row: sqlite3.Row) -> Loan:
    return Loan(
        id=row["id"],
        item_code=row["item_code"],
        item_type=ItemType(row["item_type"]),
        pawn_date=date.fromisoformat(row["pawn_date"]),
        original_amount=row["original_amount"],
        customer_name=row["customer_name"],
        address=row["address"],
        description=row["description"],
        current_amount=row["current_amount"],
        current_rate=Decimal(row["current_rate"]),
        current_start_date=date.fromisoformat(row["current_start_date"]),
        forfeit_from_date=date.fromisoformat(row["forfeit_from_date"]),
        status=Status(row["status"]),
        done_date=_opt_date(row["done_date"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        has_open_job=bool(row["has_open_job"]),
        lost_case=row["lost_case"],
        lost_case_status=CaseStatus(row["lost_case_status"]) if row["lost_case_status"] else None,
        special_rate=bool(row["special_rate"]),
        count_number=row["count_number"],
    )


def lost_case_from_row(row: sqlite3.Row) -> LostCase:
    proof = None
    if row["proof_id_name"] is not None:
        proof = Proof(
            id_name=row["proof_id_name"],
            id_number=row["proof_id_number"],
            village_head=row["proof_village_head"],
            village=row["proof_village"],
            letter_date=date.fromisoformat(row["proof_letter_date"]),
            signed=bool(row["proof_signed"]),
            name_reason=row["proof_name_reason"],
        )
    return LostCase(
        id=row["id"],
        opened_at=row["opened_at"],
        customer_name=row["customer_name"],
        address=row["address"],
        phone=row["phone"],
        told=Told(
            original_date=_opt_date(row["told_original_date"]),
            original_amount=row["told_original_amount"],
            renew_date=_opt_date(row["told_renew_date"]),
            new_amount=row["told_new_amount"],
        ),
        come_back_on=_opt_date(row["come_back_on"]),
        loan_id=row["loan_id"],
        status=CaseStatus(row["status"]),
        proof=proof,
        transaction_id=row["transaction_id"],
        closed_at=row["closed_at"],
        item_note=row["item_note"],
    )


def lost_step_from_row(row: sqlite3.Row) -> LostStep:
    return LostStep(
        id=row["id"],
        case_id=row["case_id"],
        at=row["at"],
        step=CaseStep(row["step"]),
        note=row["note"],
        come_back_on=_opt_date(row["come_back_on"]),
        loan_id=row["loan_id"],
    )


def transaction_from_row(row: sqlite3.Row) -> Transaction:
    return Transaction(
        id=row["id"],
        loan_id=row["loan_id"],
        type=TxType(row["type"]),
        business_date=date.fromisoformat(row["business_date"]),
        created_at=row["created_at"],
        months_owed=_opt_decimal(row["months_owed"]),
        months_paid=_opt_decimal(row["months_paid"]),
        rate_used=_opt_decimal(row["rate_used"]),
        interest_exact_x100=row["interest_exact_x100"],
        interest_collected=row["interest_collected"],
        rounding_diff_x100=row["rounding_diff_x100"],
        principal_paid=row["principal_paid"],
        total_paid=row["total_paid"],
        new_amount=row["new_amount"],
        new_start_date=_opt_date(row["new_start_date"]),
        note=row["note"],
        money_given=row["money_given"],
        new_rate=_opt_decimal(row["new_rate"]),
        cancelled_at=row["cancelled_at"],
        cancel_reason=row["cancel_reason"],
        paper_entered_at=row["paper_entered_at"],
        paper_ok=row["paper_ok"],
        paper_ok_by=row["paper_ok_by"],
        snapshot=Snapshot(
            customer_name=row["snap_customer_name"],
            address=row["snap_address"],
            item_code=row["snap_item_code"],
            item_type=ItemType(row["snap_item_type"]),
            first_line_date=date.fromisoformat(row["snap_first_line_date"]),
            first_line_amount=row["snap_first_line_amount"],
            special_rate=bool(row["snap_special_rate"]),
        ),
    )


def _write_job(row: sqlite3.Row) -> WriteJob:
    return WriteJob(
        id=row["id"],
        loan_id=row["loan_id"],
        transaction_id=row["transaction_id"],
        job_date=date.fromisoformat(row["job_date"]),
        job_number=row["job_number"],
        line_date=date.fromisoformat(row["line_date"]),
        line_amount=row["line_amount"],
        created_at=row["created_at"],
        given_back_at=row["given_back_at"],
        close_reason=row["close_reason"],
        type=TxType(row["type"]),
        customer_name=row["customer_name"],
        item_code=row["item_code"],
        item_type=ItemType(row["item_type"]),
        first_line_date=date.fromisoformat(row["pawn_date"]),
        first_line_amount=row["original_amount"],
        money_given=row["money_given"],
        collected=row["collected"],
    )


def _count_job(row: sqlite3.Row) -> CountJob:
    return CountJob(
        id=row["id"],
        loan_id=row["loan_id"],
        job_date=date.fromisoformat(row["job_date"]),
        job_number=row["job_number"],
        type=TxType(row["type"]),
        months_paid=_opt_decimal(row["months_paid"]),
        principal_paid=row["principal_paid"],
        new_rate=_opt_decimal(row["new_rate"]),
        total=row["total"],
        customer_name=row["customer_name"],
        item_code=row["item_code"],
        item_type=ItemType(row["item_type"]),
        status=CountStatus(row["status"]),
        created_at=row["created_at"],
        closed_at=row["closed_at"],
        transaction_id=row["transaction_id"],
        past_year_ok=row["past_year_ok"],
        note=row["note"],
    )


def _check_total(actual: int, expected: int) -> None:
    if actual != expected:
        raise QuoteChanged(f"the total is now {actual}, but the screen showed {expected}")


def _check_not_reported_lost(loan: Loan) -> None:
    if loan.reported_lost:
        raise ReportedLost(loan.lost_case)


def _check_not_waiting(loan: Loan) -> None:
    if loan.count_number is not None:
        raise WaitingToBeCounted(loan.count_number)


def _optional_kyat(field: str, value: object) -> int | None:
    return None if value is None else _kyat(field, value)


def _no_later_than(field: str, value: date | None, today: date) -> None:
    if value is not None and value > today:
        raise InvalidInput(f"{field} can't be after today")


def _come_back(day: object, today: date) -> str:
    value = _date("come_back_on", day)
    if day < today:
        raise InvalidInput("the come-back date can't be before today")
    return value


def _told_date(field: str) -> Callable[[object, date], str | None]:
    def check(value: object, today: date) -> str | None:
        if value is not None and type(value) is date and value > today:
            raise InvalidInput(f"{field} can't be after today")
        return _optional_date(field, value)
    return check


# What a case's edit can change (Repo.edit_lost_case): each checks the new value and
# gives it as it is kept in the database.
TOLD_FIELDS = ("told_original_date", "told_original_amount", "told_renew_date", "told_new_amount")
CASE_FIELDS: dict[str, Callable[[object, date], object]] = {
    "customer_name": lambda value, today: _text("customer_name", value),
    "address": lambda value, today: _text("address", value),
    "phone": lambda value, today: _optional_text("phone", value),
    "item_note": lambda value, today: _optional_text("item_note", value),
    "told_original_date": _told_date("the original date"),
    "told_original_amount": lambda value, today: _optional_kyat("original_amount", value),
    "told_renew_date": _told_date("the renew date"),
    "told_new_amount": lambda value, today: _optional_kyat("new_amount", value),
    "come_back_on": lambda value, today: _date("come_back_on", value),
}


# -------------------------------------------------------------------- Repo


class Repo:
    def __init__(self, conn: sqlite3.Connection, now: Callable[[], datetime] = datetime.now):
        self.conn = conn
        self.now = now  # replaceable clock, for tests and sample data

    def _stamp(self) -> str:
        return self.now().isoformat(sep=" ", timespec="seconds")

    # ------------------------------------------------------------ settings

    def get_setting(self, key: str) -> str | None:
        row = self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

    def app_size(self) -> str:
        """Admin → Screens → App size (spec 6.11): Fit to screen when not set (or not readable)."""
        value = self.get_setting(APP_SIZE)
        return value if value in APP_SIZES else APP_SIZE_FIT

    def words(self) -> str:
        """Admin → Screens → Words: Burmese when not set (or not readable)."""
        value = self.get_setting(WORDS)
        return value if value in WORDS_CHOICES else WORDS_BURMESE

    def _put_setting(self, key: str, value: str) -> None:
        self.conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?)"
            " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    def _put_setting_logged(self, key: str, value: str, reason: str | None) -> bool:
        old = self.get_setting(key)
        if old == value:
            return False
        self._put_setting(key, value)
        self._audit(None, key, old, value, reason)
        return True

    def set_setting(self, key: str, value: str, reason: str | None = None) -> None:
        """Change a setting and log it. Not for the password (phase 6)."""
        if key in _PROTECTED_SETTINGS:
            raise InvalidInput(f"{key} cannot be set here")
        with transaction(self.conn):
            self._put_setting_logged(key, value, reason)

    def remember(self, key: str, value: str) -> None:
        """Keep a value for next time, e.g. the folder Reports exported to. Not logged."""
        if key not in REMEMBERED_SETTINGS:
            raise InvalidInput(f"{key} cannot be set here")
        if key == APP_SIZE and value not in APP_SIZES:
            raise InvalidInput(f"the app size must be one of {', '.join(APP_SIZES)}")
        if key == WORDS and value not in WORDS_CHOICES:
            raise InvalidInput(f"the words must be one of {', '.join(WORDS_CHOICES)}")
        with transaction(self.conn):
            self._put_setting(key, value)

    # ------------------------------------------------------------ password

    def password(self) -> tuple[str, str] | None:
        """(hash, salt) of the one password (spec 6.1), or None before the owner sets it."""
        stored, salt = self.get_setting("password_hash"), self.get_setting("password_salt")
        return (stored, salt) if stored and salt else None

    def set_password(self, stored_hash: str, salt: str, reason: str) -> None:
        """Save a new password hash (security.hash_password). The change log says
        that it changed and why, never the password or its hash."""
        with transaction(self.conn):
            self._put_setting("password_hash", stored_hash)
            self._put_setting("password_salt", salt)
            self._audit(None, "password", None, None, reason)

    # ------------------------------------------------------------ restore

    def settings_kept_on_restore(self) -> dict[str, str | None]:
        """This computer's settings, and its phone sign-in (after_restore decides about those)."""
        return {key: self.get_setting(key) for key in (*KEPT_ON_RESTORE, *PHONE_KEYS)}

    def after_restore(
        self, kept: dict[str, str | None], source: str, reason: str, series: Iterable[ItemSeries] = (),
        what: str = "restore",
    ) -> None:
        """Put back this computer's settings (settings_kept_on_restore) and log the restore.
        `series`: the item numbers from before it. They never go backwards, because the
        items numbered since the backup still have their numbers on them (spec 3.11).

        The boss's phones (spec 6.12): this computer's stay if it has any phone, so a phone
        removed since the backup stays removed. On a computer with none (a new laptop), the
        backup's phones, the laptop's key and the settings come with it, if it has any."""
        take_backups_phones = self.has_phones() and not _has_phones(kept.get(PHONES))
        with transaction(self.conn):
            for key, value in kept.items():
                if key in PHONE_KEYS and take_backups_phones:
                    continue
                if value is None:
                    self.conn.execute("DELETE FROM settings WHERE key = ?", (key,))
                else:
                    self._put_setting(key, value)
            for old in series:
                now = self._series(old.year)
                self.conn.execute(
                    "INSERT OR REPLACE INTO item_series (year, letter, next_number) VALUES (?, ?, ?)",
                    (old.year, old.letter, max(old.next_number, now.next_number if now else 1)),
                )
            self._audit(None, what, None, source, reason)  # "restore_phone": from a phone's copy (Boss OK 0.3.0)

    # ------------------------------------------------------------ the boss's phones

    def phone_value(self, key: str) -> str | None:
        """The boss's phones' settings, phones, or the laptop's key or certificate (PHONE_KEYS), as saved."""
        if key not in PHONE_KEYS:
            raise InvalidInput(f"{key} is not a phone sign-in setting")
        return self.get_setting(key)

    def put_phone_value(self, key: str, value: str) -> None:
        """Saved without a change-log row of its own: phone sign-in logs what happened (log_phone)."""
        if key not in PHONE_KEYS:
            raise InvalidInput(f"{key} is not a phone sign-in setting")
        with transaction(self.conn):
            self._put_setting(key, value)

    def has_phones(self) -> bool:
        """Has the boss added a phone? Until then the password is typed on the PC, as before."""
        return _has_phones(self.get_setting(PHONES))

    # ------------------------------------------------------------ Boss OK's Items to fetch (spec 6.12)

    # The redeem's own snapshot once paid; while counting (or cancelled), the count job's and the loan's
    _FETCH_SELECT = (
        "SELECT f.id, f.business_date, f.came_out_at, f.done_at, f.done_by, f.state, f.paid_at, f.cancelled_at,"
        " COALESCE(t.loan_id, c.loan_id) AS loan_id, COALESCE(t.snap_item_code, c.item_code) AS snap_item_code,"
        " COALESCE(t.snap_item_type, c.item_type) AS snap_item_type,"
        " COALESCE(t.snap_customer_name, c.customer_name) AS snap_customer_name,"
        " COALESCE(t.snap_address, l.address) AS snap_address, COALESCE(t.total_paid, c.total) AS total_paid,"
        " COALESCE(t.principal_paid, l.current_amount) AS principal_paid, t.interest_collected, c.job_number,"
        " l.description"
        " FROM fetch_items f LEFT JOIN transactions t ON t.id = f.transaction_id"
        " LEFT JOIN count_jobs c ON c.id = f.count_job_id JOIN loans l ON l.id = COALESCE(t.loan_id, c.loan_id)"
    )

    @staticmethod
    def _fetch_item(row: sqlite3.Row) -> FetchItem:
        total, principal = row["total_paid"] or 0, row["principal_paid"] or 0
        interest = row["interest_collected"] if row["interest_collected"] is not None else max(0, total - principal)
        return FetchItem(
            row["id"], row["loan_id"], row["snap_item_code"], ItemType(row["snap_item_type"]), row["description"],
            row["snap_customer_name"], row["snap_address"], total, principal, interest,
            date.fromisoformat(row["business_date"]), row["came_out_at"], row["done_at"], row["done_by"],
            row["state"], row["paid_at"], row["cancelled_at"], row["job_number"],
        )

    def _add_fetch_item(self, day: date, *, transaction_id: int | None = None, count_job_id: int | None = None) -> None:
        """Inside a transaction: a new line, buzzed next; paid (a redeem) or counting (a count job)."""
        now = self._stamp()
        state = FETCH_COUNTING if transaction_id is None else FETCH_PAID
        self.conn.execute(
            "INSERT INTO fetch_items (transaction_id, count_job_id, business_date, came_out_at, state, paid_at, buzz)"
            " VALUES (?, ?, ?, ?, ?, ?, (SELECT COALESCE(MAX(buzz), 0) + 1 FROM fetch_items))",
            (transaction_id, count_job_id, day.isoformat(), now, state, now if state == FETCH_PAID else None),
        )

    def fetch_items(self, today: date) -> list[FetchItem]:
        """The list on the boss's phone: today's items, and any from earlier not done yet,
        those first. Newest first in each."""
        rows = self.conn.execute(
            f"{self._FETCH_SELECT} WHERE f.business_date >= ? OR f.done_at IS NULL"
            " ORDER BY CASE WHEN f.business_date < ? THEN 0 ELSE 1 END, f.id DESC",
            (today.isoformat(), today.isoformat()),
        )
        return [self._fetch_item(row) for row in rows]

    def fetch_item(self, item_id: int) -> FetchItem:
        row = self.conn.execute(f"{self._FETCH_SELECT} WHERE f.id = ?", (item_id,)).fetchone()
        if row is None:
            raise NotFound(f"item to fetch {item_id} not found")
        return self._fetch_item(row)

    def fetch_items_after(self, buzz: int) -> list[FetchItem]:
        """What the phones buzz for since `buzz` (latest_fetch_buzz): each new item, and each
        count cancelled, oldest first; not an item turning paid."""
        rows = self.conn.execute(f"{self._FETCH_SELECT} WHERE f.buzz > ? ORDER BY f.buzz", (buzz,))
        return [self._fetch_item(row) for row in rows]

    def latest_fetch_buzz(self) -> int:
        """The newest buzz's number: a new item, or a count cancelled, gets the next one."""
        return self.conn.execute("SELECT COALESCE(MAX(buzz), 0) FROM fetch_items").fetchone()[0]

    def set_fetch_done(self, item_id: int, done: bool, phone: str) -> bool:
        """A phone marks an item fetched (or put back, its count cancelled; or not, after a
        mistake), in the change log. In any state. False if it already was."""
        with transaction(self.conn):
            item = self.fetch_item(item_id)
            if item.done == bool(done):
                return False
            self.conn.execute(
                "UPDATE fetch_items SET done_at = ?, done_by = ? WHERE id = ?",
                (self._stamp() if done else None, phone if done else None, item_id),
            )
            details = {"code": item.item_code, "type": item.item_type.value, "phone": phone}
            event = ("put_back" if item.state == FETCH_CANCELLED else "done") if done else "not_done"
            self._audit(item.loan_id, FETCH_LOG, event, json.dumps(details, ensure_ascii=False), None)
        return True

    # ------------------------------------------------------------ Boss OK's closing summary (spec 6.12, 0.2.4)

    def closing_time(self) -> time:
        """When the closing summary goes (Admin → Boss's phones): 6:00 pm until it is set."""
        value = self.get_setting(CLOSING_TIME)
        try:
            return time.fromisoformat(value) if value else DEFAULT_CLOSING_TIME
        except ValueError:
            return DEFAULT_CLOSING_TIME

    def set_closing_time(self, at: time, reason: str) -> bool:
        """Set it in Admin (hours and minutes), logged. False if it did not change."""
        at = at.replace(second=0, microsecond=0)
        with transaction(self.conn):
            old = self.closing_time()
            if at == old:
                return False
            self._put_setting(CLOSING_TIME, at.strftime("%H:%M"))
            self._audit(None, CLOSING_TIME, old.strftime("%H:%M"), at.strftime("%H:%M"), reason)  # from 6:00 PM, unset
        return True

    def opening_time(self) -> time:
        """When the shop opens (Admin → Boss's phones, next to the closing time): 9:00 AM until it is set."""
        value = self.get_setting(OPENING_TIME)
        try:
            return time.fromisoformat(value) if value else DEFAULT_OPENING_TIME
        except ValueError:
            return DEFAULT_OPENING_TIME

    def set_opening_time(self, at: time, reason: str) -> bool:
        """Set it in Admin (hours and minutes), logged. False if it did not change."""
        at = at.replace(second=0, microsecond=0)
        with transaction(self.conn):
            old = self.opening_time()
            if at == old:
                return False
            self._put_setting(OPENING_TIME, at.strftime("%H:%M"))
            self._audit(None, OPENING_TIME, old.strftime("%H:%M"), at.strftime("%H:%M"), reason)  # from 9:00 AM, unset
        return True

    def add_closing_summary(self, day: date, why: str, figures: ClosingFigures) -> ClosingSummary:
        """A closing summary for `day`, made now: the phones are sent it (the newest of the day)."""
        if why not in (SUMMARY_AT_CLOSING_TIME, SUMMARY_APP_CLOSING):
            raise InvalidInput(f"a closing summary is made at closing time or as the app closes, not {why!r}")
        with transaction(self.conn):
            cur = self.conn.execute(
                "INSERT INTO closing_summaries (business_date, made_at, why, collected, items_out, with_boss, not_done,"
                " open_counts) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (day.isoformat(), self._stamp(), why, figures.collected, figures.items_out, figures.with_boss,
                 figures.not_done, figures.open_counts),
            )
        return self.closing_summary(cur.lastrowid)

    @staticmethod
    def _closing_summary(row: sqlite3.Row) -> ClosingSummary:
        return ClosingSummary(row["id"], date.fromisoformat(row["business_date"]), row["made_at"], row["why"],
                              ClosingFigures(row["collected"], row["items_out"], row["with_boss"], row["not_done"],
                                             row["open_counts"]))

    def closing_summary(self, summary_id: int) -> ClosingSummary:
        row = self.conn.execute("SELECT * FROM closing_summaries WHERE id = ?", (summary_id,)).fetchone()
        if row is None:
            raise NotFound(f"closing summary {summary_id} not found")
        return self._closing_summary(row)

    def latest_closing_summary(self, day: date) -> ClosingSummary | None:
        """The day's newest closing summary, if one was made."""
        row = self.conn.execute(
            "SELECT * FROM closing_summaries WHERE business_date = ? ORDER BY id DESC LIMIT 1", (day.isoformat(),)
        ).fetchone()
        return None if row is None else self._closing_summary(row)

    def closing_summary_sent(self, summary_id: int, phone_id: str, phone: str, at: str | None = None) -> bool:
        """A phone has it (at `at`; None: now): once for each phone, with a change-log row at
        that time (History shows it, with the phone). False if that phone had it already."""
        stamp = at or self._stamp()
        with transaction(self.conn):
            summary = self.closing_summary(summary_id)
            cur = self.conn.execute(
                "INSERT OR IGNORE INTO closing_summary_phones (summary_id, phone_id, phone, sent_at) VALUES (?, ?, ?, ?)",
                (summary_id, phone_id, phone, stamp),
            )
            if cur.rowcount == 0:
                return False
            details = {"phone": phone, "day": summary.business_date.isoformat(), "made_at": summary.made_at,
                       "why": summary.why, **asdict(summary.figures)}
            self.conn.execute(
                "INSERT INTO audit_log (at, loan_id, what, old_value, new_value, reason) VALUES (?, NULL, ?, 'sent', ?, NULL)",
                (stamp, SUMMARY_LOG, json.dumps(details, ensure_ascii=False)),
            )
        return True

    def closing_summary_phones(self, summary_id: int) -> list[tuple[str, str]]:
        """Which phones a summary went to, and when: [(phone, sent_at)], first first."""
        rows = self.conn.execute(
            "SELECT phone, sent_at FROM closing_summary_phones WHERE summary_id = ? ORDER BY sent_at, phone",
            (summary_id,),
        )
        return [(row["phone"], row["sent_at"]) for row in rows]

    # ------------------------------------------------------------ the phones' live copies (Boss OK 0.3.0)

    def _phone_copy(self, phone_id: str) -> PhoneCopy | None:
        row = self.conn.execute("SELECT * FROM copy_phones WHERE phone_id = ?", (phone_id,)).fetchone()
        if row is None:
            return None
        ok = None if row["check_ok"] is None else bool(row["check_ok"])
        return PhoneCopy(row["phone_id"], row["phone"], row["change"], row["caught_up_at"], row["checked_at"], ok,
                         row["full_at"])

    def phone_copies(self) -> dict[str, PhoneCopy]:
        """Each phone's copy, by its id (a phone with none yet: not there)."""
        rows = self.conn.execute("SELECT phone_id FROM copy_phones").fetchall()
        return {row[0]: self._phone_copy(row[0]) for row in rows}

    def copy_phone_at(self, phone_id: str, phone: str, change: int, latest: int) -> None:
        """A phone says which change number its copy has. Written only when that moves on,
        or when it has just caught up with the PC's newest (not on every question)."""
        with transaction(self.conn):
            known = self._phone_copy(phone_id)
            caught = known.caught_up_at if known else None
            if change == latest and (known is None or known.change != change or caught is None):
                caught = self._stamp()
            if known is not None and (known.change, known.caught_up_at, known.phone) == (change, caught, phone):
                return
            self.conn.execute(
                "INSERT INTO copy_phones (phone_id, phone, change, caught_up_at) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (phone_id) DO UPDATE SET phone = excluded.phone, change = excluded.change,"
                " caught_up_at = excluded.caught_up_at",
                (phone_id, phone, change, caught),
            )

    def copy_phone_checked(self, phone_id: str, phone: str, change: int, agreed: bool) -> None:
        """A phone's full check at `change`: agreed, or not (then it takes a fresh full copy; logged)."""
        with transaction(self.conn):
            self.conn.execute(
                "INSERT INTO copy_phones (phone_id, phone, change, checked_at, check_ok) VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT (phone_id) DO UPDATE SET phone = excluded.phone, checked_at = excluded.checked_at,"
                " check_ok = excluded.check_ok",
                (phone_id, phone, change, self._stamp(), int(agreed)),
            )
            if not agreed:
                self._audit(None, COPY_LOG, "differed", json.dumps({"phone": phone, "change": change},
                                                                   ensure_ascii=False), None)

    def copy_phone_full(self, phone_id: str, phone: str, change: int, reason: str) -> None:
        """A fresh full copy went to a phone (at `change`): in History, with why."""
        with transaction(self.conn):
            self.conn.execute(
                "INSERT INTO copy_phones (phone_id, phone, change, full_at) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (phone_id) DO UPDATE SET phone = excluded.phone, full_at = excluded.full_at",
                (phone_id, phone, change, self._stamp()),
            )
            self._audit(None, COPY_LOG, "full", json.dumps({"phone": phone, "change": change, "reason": reason},
                                                           ensure_ascii=False), None)

    def copy_phone_forget(self, phone_id: str) -> None:
        """A phone removed in Admin: what the PC knew of its copy goes (its copy goes on the phone)."""
        with transaction(self.conn):
            self.conn.execute("DELETE FROM copy_phones WHERE phone_id = ?", (phone_id,))

    def copy_phone_newer(self, phone: str, details: dict) -> None:
        """A phone came with newer records than this PC (restored from an older backup): its
        copy was kept on the phone. In History; Admin shows it on that phone's line."""
        with transaction(self.conn):
            self._audit(None, COPY_LOG, "newer", json.dumps({"phone": phone, **details}, ensure_ascii=False), None)

    def copy_phone_deleted(self, phone: str, on: str, reason: str) -> None:
        """A phone says it deleted its copy (90 days without reaching the laptop): in History."""
        with transaction(self.conn):
            self._audit(None, COPY_LOG, "deleted", json.dumps({"phone": phone, "on": on, "reason": reason},
                                                              ensure_ascii=False), None)

    def copy_newer_notes(self) -> dict[str, dict]:
        """The phones that came with newer records than this PC since its last restore: their
        newest note, by the phone's name (Admin shows it on that phone's line)."""
        restored = self.conn.execute("SELECT MAX(id) FROM audit_log WHERE what = 'restore'").fetchone()[0] or 0
        notes = {}
        for row in self.conn.execute(
            "SELECT new_value FROM audit_log WHERE what = ? AND old_value = 'newer' AND id > ? ORDER BY id",
            (COPY_LOG, restored),
        ):
            details = json.loads(row["new_value"] or "{}")
            notes[details.get("phone", "")] = details
        return notes

    def loan_by_item_code(self, code: str) -> Loan | None:
        """The loan with this item number (any capitals), for Boss OK's Look up."""
        row = self.conn.execute("SELECT id FROM loans WHERE item_code = ? COLLATE NOCASE", (code.strip(),)).fetchone()
        return None if row is None else self.get_loan(row["id"])

    def log_phone(self, event: str, details: dict, loan_id: int | None = None) -> None:
        """One change-log row of the boss's phone sign-in: what happened (approved, refused,
        expired, cancelled, wrong_password, added, removed, …) and its details."""
        with transaction(self.conn):
            self._audit(loan_id, PHONE_LOG, event, json.dumps(details, ensure_ascii=False), None)

    # ------------------------------------------------------------ go-live

    def go_live_date(self) -> date | None:
        """The first day the shop used the app, or None before Admin sets it (spec 10.6)."""
        value = self.get_setting(GO_LIVE)
        return date.fromisoformat(value) if value else None

    def earliest_pawn_date(self) -> date | None:
        row = self.conn.execute("SELECT MIN(pawn_date) FROM loans").fetchone()
        return date.fromisoformat(row[0]) if row[0] else None

    def set_go_live_date(self, day: date, *, today: date, reason: str) -> bool:
        """Set it in Admin, logged. Not after today, nor after a loan already in the app
        (receipts from before it stay in the paper book). False if it did not change."""
        _date("go_live_date", day)
        if day > today:
            raise InvalidInput("the go-live date can't be after today")
        with transaction(self.conn):
            earliest = self.earliest_pawn_date()
            if earliest is not None and day > earliest:
                raise InvalidInput(f"the app already has a loan from {earliest}")
            return self._put_setting_logged(GO_LIVE, day.isoformat(), reason)

    # ------------------------------------------------------------ item numbers (spec 3.11)

    def item_series(self) -> list[ItemSeries]:
        """Every year with a letter, newest first."""
        rows = self.conn.execute("SELECT year, letter, next_number FROM item_series ORDER BY year DESC")
        return [ItemSeries(row["year"], row["letter"], row["next_number"]) for row in rows]

    def _series(self, year: int) -> ItemSeries | None:
        row = self.conn.execute(
            "SELECT year, letter, next_number FROM item_series WHERE year = ?", (year,)
        ).fetchone()
        return ItemSeries(row["year"], row["letter"], row["next_number"]) if row else None

    def year_letter(self, year: int) -> str | None:
        series = self._series(year)
        return series.letter if series else None

    def item_code_used(self, code: str, other_than_loan: int = 0) -> bool:
        """A loan has this code, or had it when it was saved: a saved number is never
        used again, even if that loan's code was changed later."""
        return self.conn.execute(
            "SELECT EXISTS (SELECT 1 FROM loans WHERE item_code = ? AND id != ?)"
            " OR EXISTS (SELECT 1 FROM transactions WHERE snap_item_code = ? AND loan_id != ?)",
            (code, other_than_loan, code, other_than_loan),
        ).fetchone()[0] == 1

    def next_item_number(self, year: int, after: int = 0) -> int:
        """The next number to give in `year`'s series: the first free one past `after`
        (the last one in tonight's list). A number already on a loan is skipped."""
        series = self._require_series(year)
        number = max(series.next_number, after + 1)
        while self.item_code_used(item_code(series.letter, number)):
            number += 1
        return number

    def next_item_code(self, year: int) -> str:
        return item_code(self._require_series(year).letter, self.next_item_number(year))

    def _require_series(self, year: int) -> ItemSeries:
        series = self._series(year)
        if series is None:
            raise NoYearLetter(year)
        return series

    def highest_item_number(self, year: int) -> int:
        """The highest number saved in `year`'s series, or 0 for none."""
        return highest_item_number(self.conn, self._require_series(year).letter)

    def set_year_letter(self, year: int, letter: str, reason: str) -> bool:
        """Set a year's letter in Admin, logged. One letter, A to Z, for one year only; it
        can't change once a number has been saved with it. False if it did not change."""
        letter = letter.strip().upper() if isinstance(letter, str) else ""
        if not re.fullmatch(r"[A-Z]", letter):
            raise InvalidInput("a year's letter is one letter, A to Z")
        if isinstance(year, bool) or not isinstance(year, int) or not 2000 <= year <= 2100:
            raise InvalidInput("type the year, e.g. 2027")
        with transaction(self.conn):
            old = self._series(year)
            if old is not None and old.letter == letter:
                return False
            taken = self.conn.execute("SELECT year FROM item_series WHERE letter = ?", (letter,)).fetchone()
            if taken is not None:
                raise LetterTaken(letter, taken["year"])
            if old is not None and highest_item_number(self.conn, old.letter) > 0:
                raise LetterInUse(old.letter, year)
            self.conn.execute(
                "INSERT OR REPLACE INTO item_series (year, letter, next_number) VALUES (?, ?, ?)",
                (year, letter, max(old.next_number if old else 1, highest_item_number(self.conn, letter) + 1)),
            )
            self._audit(None, "year_letter", f"{year}: {old.letter}" if old else None, f"{year}: {letter}", reason)
        return True

    def set_next_item_number(self, year: int, number: int, reason: str) -> bool:
        """Set the next number in Admin, logged, so the app carries on from the paper book.
        It can't be one already used. False if it did not change."""
        if isinstance(number, bool) or not isinstance(number, int) or number < 1:
            raise InvalidInput("the next number must be a whole number, 1 or more")
        with transaction(self.conn):
            series = self._require_series(year)
            highest = highest_item_number(self.conn, series.letter)
            if number <= highest:
                raise NextNumberUsed(item_code(series.letter, number), item_code(series.letter, highest + 1))
            if number == series.next_number:
                return False
            self.conn.execute("UPDATE item_series SET next_number = ? WHERE year = ?", (number, year))
            self._audit(
                None, "next_item_number", item_code(series.letter, series.next_number),
                item_code(series.letter, number), reason,
            )
        return True

    def _take_item_number(self, code: str, pawn_date: str) -> None:
        """Night entry's numbers are saved in order: a code in the series of its year must
        be the next one, and the series moves on. Any code used before is refused."""
        if self.item_code_used(code):
            raise ItemCodeInUse(code)
        year = date.fromisoformat(pawn_date).year
        series = self._series(year)
        number = series_number(code, series.letter) if series else None
        if number is None:  # not a number of its year: a code kept from before (spec 3.11)
            return
        expected = self.next_item_number(year)
        if number != expected:
            raise ItemNumberOutOfOrder(code, item_code(series.letter, expected))
        self.conn.execute("UPDATE item_series SET next_number = ? WHERE year = ?", (number + 1, year))

    def _check_code_given(self, code: str) -> None:
        """Admin: a code in a series must be one the series has already passed, or the
        series would give it again later."""
        for series in self.item_series():
            number = series_number(code, series.letter)
            if number is not None and number >= series.next_number:
                raise ItemNumberNotGiven(code, item_code(series.letter, self.next_item_number(series.year)))

    # ------------------------------------------------------------ about

    def shop_name(self) -> str | None:
        """The shop this copy is licensed to, or None before Admin sets it."""
        return self.get_setting(SHOP_NAME)

    def set_shop_name(self, name: str, reason: str) -> bool:
        """Set it in Admin, logged. False if it did not change."""
        name = _text(SHOP_NAME, name)
        with transaction(self.conn):
            return self._put_setting_logged(SHOP_NAME, name, reason)

    def authorship(self) -> dict[str, str | None]:
        """{"author": "Thant Thu Aung (Teddy)", "created_year": "2026"}"""
        return {key: self.get_setting(key) for key in AUTHORSHIP}

    def _check_after_go_live(self, item_code: str, pawn_date: str) -> None:
        go_live = self.go_live_date()
        if go_live is not None and date.fromisoformat(pawn_date) < go_live:
            raise BeforeGoLive(item_code, go_live)

    def rate_settings(self) -> calc.RateSettings:
        return calc.RateSettings(
            rate_low=Decimal(self.get_setting("rate_low")),
            rate_high=Decimal(self.get_setting("rate_high")),
            threshold=int(self.get_setting("rate_threshold")),
        )

    def set_rates(
        self, rate_low: Decimal, rate_high: Decimal, threshold: int, reason: str | None = None
    ) -> int:
        """Change the rate settings. Only new loans and new partial payments use them."""
        values = {
            "rate_low": _rate("rate_low", rate_low),
            "rate_high": _rate("rate_high", rate_high),
            "rate_threshold": str(_kyat("rate_threshold", threshold)),
        }
        with transaction(self.conn):
            changed = [self._put_setting_logged(k, v, reason) for k, v in values.items()]
        return sum(changed)

    def large_amount(self) -> int:
        """Night entry asks before adding a loan above this (spec 6.4)."""
        value = self.get_setting(LARGE_AMOUNT)
        return int(value) if value else DEFAULT_LARGE_AMOUNT

    def set_large_amount(self, amount: int, reason: str) -> bool:
        """Admin → Large amounts, logged. False if it did not change."""
        value = str(_kyat(LARGE_AMOUNT, amount))
        with transaction(self.conn):
            old = self.get_setting(LARGE_AMOUNT) or str(DEFAULT_LARGE_AMOUNT)
            if old == value:
                return False
            self._put_setting(LARGE_AMOUNT, value)
            self._audit(None, LARGE_AMOUNT, old, value, reason)
        return True

    def partial_resets_forfeit(self) -> bool:
        return self.get_setting("partial_resets_forfeit") == "1"

    def mark_as_sample(self) -> None:
        """Only for scripts/seed_sample_data.py."""
        with transaction(self.conn):
            self._put_setting(SAMPLE_MARKER, "1")

    def is_sample(self) -> bool:
        return self.get_setting(SAMPLE_MARKER) == "1"

    # -------------------------------------------------------- reading loans

    def get_loan(self, loan_id: int) -> Loan:
        row = self.conn.execute(LOAN_SELECT + " WHERE loans.id = ?", (loan_id,)).fetchone()
        if row is None:
            raise NotFound(f"loan {loan_id} not found")
        return loan_from_row(row)

    def _loans(self, where: str = "", params: tuple = (), order: str = "loans.id") -> list[Loan]:
        sql = LOAN_SELECT + (f" WHERE {where}" if where else "") + f" ORDER BY {order}"
        return [loan_from_row(row) for row in self.conn.execute(sql, params)]

    def find_loans(self, pawn_date: date, original_amount: int | None = None) -> list[Loan]:
        """Counter search: exact first line of the receipt, any status; with no amount, every
        loan from that day (both read the date-and-amount index). In the order entered."""
        if original_amount is None:
            return self._loans("pawn_date = ?", (pawn_date.isoformat(),))
        return self._loans(
            "pawn_date = ? AND original_amount = ?", (pawn_date.isoformat(), original_amount)
        )

    def search_loans(self, text: str) -> list[Loan]:
        """Admin search by name, address or item code. Newest first."""
        text = clean_text(text)
        if not text:
            return []
        pattern = like_pattern(text)
        return self._loans(
            "customer_name LIKE ? ESCAPE '\\' OR address LIKE ? ESCAPE '\\'"
            " OR item_code LIKE ? ESCAPE '\\'",
            (pattern, pattern, pattern),
            order="loans.id DESC",
        )

    def active_loans(self) -> list[Loan]:
        return self._loans("status = 'active'")

    def all_loans(self) -> list[Loan]:
        return self._loans()

    def loans_pawned_on(self, day: date) -> list[Loan]:
        return self._loans(
            "loans.id IN (SELECT loan_id FROM transactions"
            " WHERE type = 'pawn' AND business_date = ?)",
            (day.isoformat(),),
        )

    def entries_on(self, day: date) -> list[Entry]:
        """Reports' Entry report: the loans pawned on `day`, each with its rate and special
        rate as they were on the pawn day, from its pawn row (spec 6.5)."""
        loans = self._loans("loans.pawn_date = ?", (day.isoformat(),))
        pawned = {
            row["loan_id"]: row
            for row in self.conn.execute(
                "SELECT loan_id, rate_used, snap_special_rate FROM transactions WHERE type = 'pawn'"
                " AND loan_id IN (SELECT id FROM loans WHERE pawn_date = ?)",
                (day.isoformat(),),
            )
        }
        late = {
            row[0]
            for row in self.conn.execute(
                "SELECT loan_id FROM audit_log WHERE what = ? AND loan_id IN (SELECT id FROM loans WHERE pawn_date = ?)",
                (LATE_ENTRY, day.isoformat()),
            )
        }
        entries = []
        for loan in loans:
            row = pawned.get(loan.id)
            if row is None or row["rate_used"] is None:  # never from this app: Night entry saves both
                entries.append(Entry(loan, loan.current_rate, loan.special_rate, loan.id in late))
            else:
                entries.append(Entry(loan, Decimal(row["rate_used"]), bool(row["snap_special_rate"]), loan.id in late))
        return entries

    def loans_past_forfeit(self, today: date) -> list[Loan]:
        """Active loans past their forfeit date, so they can be forfeited (spec 10.5)."""
        loans = [
            loan for loan in self.active_loans() if calc.can_forfeit(loan.forfeit_from_date, today)
        ]
        return sorted(loans, key=lambda loan: (loan.forfeit_date, loan.id))

    def loans_forfeit_soon(self, today: date, within_days: int = 30) -> list[Loan]:
        """Active loans that cannot be forfeited yet but can within `within_days`
        (a forfeit date of today: from tomorrow)."""
        last = today + timedelta(days=within_days)
        loans = [loan for loan in self.active_loans() if today < loan.forfeitable_from <= last]
        return sorted(loans, key=lambda loan: (loan.forfeit_date, loan.id))

    # ------------------------------------------------- reading transactions

    def get_transaction(self, transaction_id: int) -> Transaction:
        row = self.conn.execute(
            "SELECT * FROM transactions WHERE id = ?", (transaction_id,)
        ).fetchone()
        if row is None:
            raise NotFound(f"transaction {transaction_id} not found")
        return transaction_from_row(row)

    def transactions_for_loan(self, loan_id: int) -> list[Transaction]:
        rows = self.conn.execute(
            "SELECT * FROM transactions WHERE loan_id = ? ORDER BY id", (loan_id,)
        )
        return [transaction_from_row(row) for row in rows]

    def payments_on(self, day: date) -> list[Payment]:
        """Redeem, renew and partial payments on one business day."""
        rows = self.conn.execute(
            """
            SELECT t.*, l.customer_name, l.item_code, l.item_type
            FROM transactions t JOIN loans l ON l.id = t.loan_id
            WHERE t.business_date = ? AND t.type IN ('redeem', 'renew', 'partial', 'add_money')
            ORDER BY t.id
            """,
            (day.isoformat(),),
        )
        return [
            Payment(transaction_from_row(r), r["customer_name"], r["item_code"], ItemType(r["item_type"]))
            for r in rows
        ]

    def receipt_lines(self, loan_id: int) -> list[ReceiptLine]:
        """Every line that should be on the paper receipt, oldest first."""
        loan = self.get_loan(loan_id)
        lines = [ReceiptLine(loan.pawn_date, loan.original_amount, TxType.PAWN, LineState.WRITTEN)]
        rows = self.conn.execute(
            """
            SELECT t.type, t.new_start_date, t.new_amount, t.cancelled_at,
                   w.id AS job_id, w.given_back_at, w.close_reason
            FROM transactions t LEFT JOIN write_jobs w ON w.transaction_id = t.id
            WHERE t.loan_id = ? AND t.type IN ('renew', 'partial', 'add_money')
            ORDER BY t.id
            """,
            (loan_id,),
        )
        for row in rows:
            if row["cancelled_at"] is not None:  # spec 3.15: never written, or written and crossed out
                if (row["close_reason"] or "").startswith(CANCELLED_BEFORE_WRITTEN):
                    continue
                state = LineState.CROSSED_OUT
            elif row["job_id"] is not None and row["given_back_at"] is None:
                state = LineState.WAITING
            elif row["close_reason"] is not None:
                state = LineState.NOT_WRITTEN
            else:
                state = LineState.WRITTEN
            lines.append(
                ReceiptLine(
                    line_date=date.fromisoformat(row["new_start_date"]),
                    amount=row["new_amount"],
                    type=TxType(row["type"]),
                    state=state,
                )
            )
        return lines

    # ----------------------------------------------------------- night entry

    def add_loans(
        self, new_loans: Iterable[NewLoan], night_reason: str | None = None, late_reason: str | None = None,
    ) -> list[Loan]:
        """Save tonight's loans in one database transaction, each with a pawn row.
        `night_reason`: the change log's reason for a loan with the special rate on.
        A late receipt goes in the change log too (the day typed in → the receipt's date),
        with `late_reason`."""
        new_loans = list(new_loans)
        for new in new_loans:
            if new.late_entry_day is not None and new.late_entry_day <= new.pawn_date:
                raise InvalidInput(f"{new.item_code}: a late receipt's date must be before the day it is typed in")
        cleaned = [
            _convert(
                {
                    "pawn_date": n.pawn_date,
                    "item_code": n.item_code,
                    "item_type": n.item_type,
                    "customer_name": n.customer_name,
                    "address": n.address,
                    "original_amount": n.original_amount,
                    "description": n.description,
                }
            )
            for n in new_loans
        ]
        if not cleaned:
            raise InvalidInput("there are no loans to save")
        for loan in cleaned:
            self._check_after_go_live(loan["item_code"], loan["pawn_date"])
        codes = [c["item_code"] for c in cleaned]
        for code in codes:
            if codes.count(code) > 1:
                raise ItemCodeInUse(code)

        ids = []
        with transaction(self.conn):
            settings = self.rate_settings()
            for loan, new in zip(cleaned, new_loans):
                self._take_item_number(loan["item_code"], loan["pawn_date"])
                special = bool(new.special_rate)
                rate = calc.loan_rate(loan["original_amount"], settings, special)
                cur = self.conn.execute(
                    """
                    INSERT INTO loans (item_code, item_type, pawn_date, original_amount, customer_name,
                        address, description, current_amount, current_rate, special_rate,
                        current_start_date, forfeit_from_date, status, created_at, updated_at)
                    VALUES (:item_code, :item_type, :pawn_date, :original_amount, :customer_name,
                        :address, :description, :original_amount, :rate, :special,
                        :pawn_date, :pawn_date, 'active', :stamp, :stamp)
                    """,
                    {**loan, "rate": _decimal_text(rate), "special": int(special), "stamp": self._stamp()},
                )
                if special:
                    self._audit(cur.lastrowid, SPECIAL_RATE, "0", "1", night_reason)
                if new.late_entry_day is not None:
                    self._audit(cur.lastrowid, LATE_ENTRY, new.late_entry_day.isoformat(), loan["pawn_date"], late_reason)
                self._insert_transaction(
                    cur.lastrowid,
                    TxType.PAWN,
                    date.fromisoformat(loan["pawn_date"]),
                    rate_used=rate,
                    new_amount=loan["original_amount"],
                    new_start_date=date.fromisoformat(loan["pawn_date"]),
                )
                ids.append(cur.lastrowid)
        return [self.get_loan(i) for i in ids]

    # ---------------------------------------------------------------- quotes
    # The Counter screen shows these; the actions below recalculate the same.

    def quote_redeem(self, loan: Loan, today: date) -> calc.RedeemQuote:
        return calc.quote_redeem(loan.current_amount, loan.current_rate, loan.current_start_date, today)

    def quote_renew(self, loan: Loan, today: date, months_paid: Decimal | int) -> calc.RenewQuote:
        try:
            return calc.quote_renew(
                loan.current_amount, loan.current_rate, loan.current_start_date, today, months_paid
            )
        except ValueError as error:
            raise InvalidInput(str(error)) from error

    def quote_partial(
        self, loan: Loan, today: date, principal_paid: int, settings: calc.RateSettings | None = None
    ) -> calc.PartialQuote:
        """`settings`: the rate settings for the new amount's rate (a paper payment: those of its day)."""
        try:
            return calc.quote_partial(
                loan.current_amount,
                loan.current_rate,
                loan.current_start_date,
                today,
                principal_paid,
                settings or self.rate_settings(),
                loan.special_rate,
            )
        except ValueError as error:
            raise InvalidInput(str(error)) from error

    def quote_add_money(self, loan: Loan, today: date, added: int, pay_now: bool) -> calc.AddMoneyQuote:
        if calc.is_paid_ahead(loan.current_start_date, today):
            raise PaidAhead(loan.item_code, loan.current_start_date)
        try:
            return calc.quote_add_money(
                loan.current_amount,
                loan.current_rate,
                loan.current_start_date,
                today,
                added,
                pay_now,
                self.rate_settings(),
                loan.special_rate,
            )
        except (ValueError, TypeError) as error:
            raise InvalidInput(str(error)) from error

    # --------------------------------------------------------- money actions

    def _active_loan(self, loan_id: int) -> Loan:
        loan = self.get_loan(loan_id)
        if loan.status is not Status.ACTIVE:
            raise NotActive(f"loan {loan_id} is {loan.status}")
        return loan

    def _check_receipt_not_with_boss(self, loan_id: int) -> None:
        open_jobs = self.open_jobs_for_loan(loan_id)
        if open_jobs:
            raise ReceiptWithBoss(open_jobs[0])

    def redeem(
        self, loan_id: int, *, today: date, expected_total: int, past_year_ok: int | None = None,
        note: str | None = None,
    ) -> ActionResult:
        """Collect everything. The loan becomes Done. No write job.

        Allowed while the receipt is with the boss (the screen warns first);
        the loan's open write jobs are then closed, with the reason saved.
        Not for a receipt reported lost: that goes through its case.
        Past the 1-year date, only with the boss's OK (`past_year_ok`, spec 6.2).
        """
        note = _note(note)
        with transaction(self.conn):
            loan = self._payable_loan(loan_id)
            ok = self._check_past_year(loan, today, past_year_ok)
            tx_id, closed_ids = self._redeem(loan, today, expected_total, ok)
            self._set_note(tx_id, note)
        return self._redeem_result(tx_id, closed_ids)

    def _set_note(self, tx_id: int, note: str | None) -> None:
        """Inside a transaction: staff's note on the payment just saved (11 Dec 2026)."""
        if note:
            self.conn.execute("UPDATE transactions SET note = ? WHERE id = ?", (note, tx_id))

    def _payable_loan(self, loan_id: int) -> Loan:
        """An active loan the Counter can take money for."""
        loan = self._active_loan(loan_id)
        _check_not_reported_lost(loan)
        _check_not_waiting(loan)
        return loan

    def _check_past_year(self, loan: Loan, today: date, ok: int | None) -> int | None:
        """A loan past its 1-year date takes a payment only with the boss's OK for it
        (spec 6.2): a change-log row for this loan that no other payment has used. Gives
        the OK to keep with the payment, or None when the loan needs none."""
        if not calc.can_forfeit(loan.forfeit_from_date, today):
            return None
        since = loan.forfeitable_from
        if ok is None:
            raise PastForfeitDate(loan.item_code, since)
        row = self.conn.execute("SELECT loan_id, what FROM audit_log WHERE id = ?", (ok,)).fetchone()
        if row is None or row["what"] != PAST_FORFEIT_PAYMENT or row["loan_id"] != loan.id:
            raise PastForfeitDate(loan.item_code, since, "that is not the boss's OK for this loan")
        used = self.conn.execute(
            "SELECT 1 FROM transactions WHERE past_year_ok = ? UNION ALL SELECT 1 FROM count_jobs WHERE past_year_ok = ?",
            (ok, ok),
        ).fetchone()
        if used:
            raise PastForfeitDate(loan.item_code, since, "the boss's OK was for a payment already taken")
        return ok

    def _redeem(
        self, loan: Loan, today: date, expected_total: int, past_year_ok: int | None = None,
        count_job: int | None = None, fetch: bool = True,
    ) -> tuple[int, list[int]]:
        """Inside a transaction: (the redeem's id, the write jobs it closed). `count_job`: the
        count it was sent to; its item to fetch turns paid, in the same place in the list. `fetch`:
        False for one taken on paper (the item was given out that day: no line, no buzz)."""
        quote = self.quote_redeem(loan, today)
        _check_total(quote.total, expected_total)
        closed_ids = [job.id for job in self.open_jobs_for_loan(loan.id)]
        tx_id = self._insert_transaction(
            loan.id,
            TxType.REDEEM,
            today,
            months_owed=quote.owed.months,
            months_paid=quote.owed.months,
            interest=quote.interest,
            principal_paid=loan.current_amount,
            total_paid=quote.total,
            past_year_ok=past_year_ok,
            undo=json.dumps({"jobs": closed_ids}),  # spec 3.15: a cancel opens them again
        )
        self._write_loan(loan.id, _convert({"status": Status.DONE, "done_date": today}))
        # Boss OK's Items to fetch: the line from Send to count turns paid; else a new one, only while a phone is added
        paid = count_job is not None and self.conn.execute(
            "UPDATE fetch_items SET transaction_id = ?, state = ?, paid_at = ? WHERE count_job_id = ?",
            (tx_id, FETCH_PAID, self._stamp(), count_job),
        ).rowcount > 0
        if not paid and fetch and _has_phones(self.get_setting(PHONES)):
            self._add_fetch_item(today, transaction_id=tx_id)
        self.conn.execute(
            "UPDATE write_jobs SET given_back_at = ?, close_reason = ?"
            " WHERE loan_id = ? AND given_back_at IS NULL",
            (
                self._stamp(),
                f"Loan redeemed (transaction {tx_id}) before the boss wrote this line",
                loan.id,
            ),
        )
        return tx_id, closed_ids

    def _redeem_result(self, tx_id: int, closed_ids: list[int]) -> ActionResult:
        closed = tuple(self.get_write_job(job_id) for job_id in closed_ids)
        return ActionResult(self.get_transaction(tx_id), None, closed)

    def renew(
        self, loan_id: int, *, today: date, months_paid: Decimal | int, expected_total: int,
        past_year_ok: int | None = None, note: str | None = None,
    ) -> ActionResult:
        """Interest only. New start date, and a write job for the boss."""
        note = _note(note)
        with transaction(self.conn):
            loan = self._payable_loan(loan_id)
            ok = self._check_past_year(loan, today, past_year_ok)
            tx_id, job_id = self._renew(loan, today, months_paid, expected_total, ok)
            self._set_note(tx_id, note)
        return ActionResult(self.get_transaction(tx_id), self.get_write_job(job_id))

    def _renew(
        self, loan: Loan, today: date, months_paid: Decimal | int, expected_total: int, past_year_ok: int | None = None,
        job: bool = True,
    ) -> tuple[int, int | None]:
        """Inside a transaction: (the renewal's id, its write job's). `job`: False for one taken on
        paper (the boss wrote its line by hand that day)."""
        self._check_receipt_not_with_boss(loan.id)
        quote = self.quote_renew(loan, today, months_paid)
        _check_total(quote.total, expected_total)
        tx_id = self._insert_transaction(
            loan.id,
            TxType.RENEW,
            today,
            months_owed=quote.owed.months,
            months_paid=quote.months_paid,
            interest=quote.interest,
            principal_paid=0,
            total_paid=quote.total,
            new_amount=loan.current_amount,
            new_start_date=quote.new_start,
            past_year_ok=past_year_ok,
            undo=json.dumps(_loan_before(loan)),  # spec 3.15: a cancel puts it back
        )
        self._write_loan(
            loan.id,
            _convert(
                {
                    "current_start_date": quote.new_start,
                    "forfeit_from_date": quote.new_start,  # renewals always move it
                }
            ),
        )
        if not job:
            return tx_id, None
        return tx_id, self._insert_write_job(loan.id, tx_id, today, quote.new_start, loan.current_amount)

    def partial_payment(
        self, loan_id: int, *, today: date, principal_paid: int, expected_total: int, past_year_ok: int | None = None,
        note: str | None = None,
    ) -> ActionResult:
        """All interest owed plus part of the loan. New amount and rate, and a write job."""
        note = _note(note)
        with transaction(self.conn):
            loan = self._payable_loan(loan_id)
            ok = self._check_past_year(loan, today, past_year_ok)
            tx_id, job_id = self._partial(loan, today, principal_paid, expected_total, past_year_ok=ok)
            self._set_note(tx_id, note)
        return ActionResult(self.get_transaction(tx_id), self.get_write_job(job_id))

    def _partial(
        self, loan: Loan, today: date, principal_paid: int, expected_total: int, new_rate: Decimal | None = None,
        past_year_ok: int | None = None, job: bool = True,
    ) -> tuple[int, int | None]:
        """Inside a transaction: (the partial payment's id, its write job's). `new_rate`:
        the rate picked when it was sent to be counted, even if the settings changed since."""
        self._check_receipt_not_with_boss(loan.id)
        quote = self.quote_partial(loan, today, principal_paid)
        if new_rate is not None:
            quote = replace(quote, new_rate=new_rate)
        _check_total(quote.total, expected_total)
        tx_id = self._insert_transaction(
            loan.id,
            TxType.PARTIAL,
            today,
            months_owed=quote.owed.months,
            months_paid=quote.owed.months,
            interest=quote.interest,
            principal_paid=quote.principal_paid,
            total_paid=quote.total,
            new_amount=quote.new_amount,
            new_start_date=quote.new_start,
            past_year_ok=past_year_ok,
            undo=json.dumps(_loan_before(loan)),  # spec 3.15: a cancel puts it back
        )
        changes: dict[str, object] = {
            "current_amount": quote.new_amount,
            "current_rate": quote.new_rate,
            "current_start_date": quote.new_start,
        }
        if self.partial_resets_forfeit():  # spec 10.1
            changes["forfeit_from_date"] = quote.new_start
        self._write_loan(loan.id, _convert(changes))
        if not job:  # taken on paper: the boss wrote its line by hand that day
            return tx_id, None
        return tx_id, self._insert_write_job(loan.id, tx_id, today, quote.new_start, quote.new_amount)

    def add_money(
        self, loan_id: int, *, today: date, added: int, pay_now: bool, expected_total: int,
        past_year_ok: int | None = None, note: str | None = None,
    ) -> ActionResult:
        """More money on the same item (spec 3.14): the interest now (`pay_now`) or later,
        a new amount and rate, and a write job: the boss writes the new line and gives
        the money. Checked like a renewal: not while the receipt is with the boss, and
        past the 1-year date only with the boss's OK; never while paid ahead."""
        note = _note(note)
        with transaction(self.conn):
            loan = self._payable_loan(loan_id)
            ok = self._check_past_year(loan, today, past_year_ok)
            self._check_receipt_not_with_boss(loan.id)
            quote = self.quote_add_money(loan, today, added, pay_now)
            _check_total(quote.total, expected_total)
            undo = _loan_before(loan)  # the loan before, for the boss's Cancel
            paid = quote.interest is not None
            tx_id = self._insert_transaction(
                loan.id,
                TxType.ADD_MONEY,
                today,
                months_owed=quote.owed.months if paid else None,
                months_paid=quote.owed.months if paid else None,
                interest=quote.interest,
                total_paid=quote.total,
                new_amount=quote.new_amount,
                new_start_date=quote.new_start,
                past_year_ok=ok,
                money_given=quote.money_given,
                new_rate=quote.new_rate,
                undo=json.dumps(undo),
            )
            changes: dict[str, object] = {
                "current_amount": quote.new_amount,
                "current_rate": quote.new_rate,
                "current_start_date": quote.new_start,
            }
            if paid:  # the new line is today's: the 1-year date follows it
                changes["forfeit_from_date"] = quote.new_start
            self._write_loan(loan.id, _convert(changes))
            job_id = self._insert_write_job(loan.id, tx_id, today, quote.new_start, quote.new_amount)
            self._set_note(tx_id, note)
        return ActionResult(self.get_transaction(tx_id), self.get_write_job(job_id))

    def set_payment_note(self, transaction_id: int, note: str | None, reason: str) -> bool:
        """Admin: a payment's note corrected (staff can't change it once saved). In the change log,
        before and after, with why. Not a forfeit's (its note is its reason). True if it changed."""
        reason, note = _text("reason", reason), _note(note)
        with transaction(self.conn):
            t = self.get_transaction(transaction_id)
            if t.type not in (TxType.REDEEM, TxType.RENEW, TxType.PARTIAL, TxType.ADD_MONEY):
                raise InvalidInput("only a payment's note can be changed")
            if (t.note or None) == note:
                return False
            self.conn.execute("UPDATE transactions SET note = ? WHERE id = ?", (note, t.id))
            self._audit(t.loan_id, PAYMENT_NOTE, t.note, note, reason)
        return True

    def cancel_add_money(self, job_id: int, reason: str) -> CancelledAddMoney:
        """The boss cancels an Add money before writing its line (the screen asks for the
        password): the payment and its receipt job are removed, as if it never happened,
        and the loan is as it was before. One change-log row says so. Not once the loan
        changed since (another payment, Admin, the special rate)."""
        with transaction(self.conn):
            job = self.get_write_job(job_id)
            if job.type is not TxType.ADD_MONEY:
                raise InvalidInput(f"receipt No. {job.job_number} is not an Add money")
            if job.given_back_at is not None:
                raise InvalidInput(f"receipt No. {job.job_number} was already given back")
            row = self.conn.execute("SELECT * FROM transactions WHERE id = ?", (job.transaction_id,)).fetchone()
            tx = transaction_from_row(row)
            loan = self._active_loan(job.loan_id)
            _check_not_waiting(loan)
            latest = self.conn.execute("SELECT MAX(id) FROM transactions WHERE loan_id = ?", (loan.id,)).fetchone()[0]
            if (latest, loan.current_amount, loan.current_start_date, loan.current_rate) != (
                tx.id, tx.new_amount, tx.new_start_date, tx.new_rate
            ):
                raise InvalidInput(f"{loan.item_code} changed after the Add money, so it can't be cancelled")
            self._write_loan(loan.id, _loan_back(json.loads(row["undo"])))
            self.conn.execute("DELETE FROM write_jobs WHERE id = ?", (job.id,))
            self.conn.execute(  # its number is never given again that day
                "INSERT INTO cancelled_receipt_numbers (job_date, job_number) VALUES (?, ?)",
                (job.job_date.isoformat(), job.job_number),
            )
            self.conn.execute("DELETE FROM transactions WHERE id = ?", (tx.id,))
            interest = tx.total_paid or 0
            self._audit(loan.id, ADD_MONEY_CANCELLED, tx.money_given, interest or None, _text("reason", reason))
        return CancelledAddMoney(loan.customer_name, loan.item_code, loan.item_type, tx.money_given, interest)

    # ------------------------------------- a payment on the wrong loan (spec 3.15)

    def _latest_payment(self, loan_id: int) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM transactions WHERE loan_id = ? AND cancelled_at IS NULL ORDER BY id DESC LIMIT 1", (loan_id,)
        ).fetchone()

    def cancellable_payment(self, loan_id: int, today: date) -> tuple[Transaction | None, str | None]:
        """The loan's payment that can be cancelled now (spec 3.15): its newest, if it is a
        redeem, renewal or partial payment of today. (None, why): today's newest can't be.
        (None, None): it has none today."""
        try:
            return self._cancellable(self.get_loan(loan_id), today), None
        except InvalidInput as error:
            return None, str(error)

    def _cancellable(self, loan: Loan, today: date) -> Transaction | None:
        row = self._latest_payment(loan.id)
        if row is None:
            return None
        tx = transaction_from_row(row)
        # A payment of today; one taken on paper, on the day it was entered (stage 6)
        day = date.fromisoformat(tx.paper_entered_at[:10]) if tx.on_paper else tx.business_date
        if tx.type.value not in CANCELLABLE or day != today:
            return None
        if self.conn.execute("SELECT 1 FROM lost_cases WHERE transaction_id = ?", (tx.id,)).fetchone():
            raise InvalidInput(CANT_CANCEL_LOST)
        if tx.type is TxType.REDEEM:
            if loan.status is not Status.DONE or loan.done_date != tx.business_date:
                raise InvalidInput(CANT_CANCEL_CHANGED)
        else:
            if row["undo"] is None:
                raise InvalidInput(CANT_CANCEL_OLD)
            if (loan.status, loan.current_amount, loan.current_start_date) != (Status.ACTIVE, tx.new_amount, tx.new_start_date):
                raise InvalidInput(CANT_CANCEL_CHANGED)
            _check_not_waiting(loan)
        return tx

    def cancel_payment(self, transaction_id: int, *, today: date, reason: str) -> CancelledPayment:
        """A redeem, renewal or partial payment of today taken on the wrong loan (the screen asks
        the boss first): the loan is exactly as it was before; the payment stays, crossed out,
        with when and why; the money goes back to the customer. A redeem's item goes back in
        its box (Boss OK's line: Put back), and the receipt jobs it closed are open again. A
        renewal's or partial payment's receipt job closes if the boss hadn't written its line;
        if he had, he crosses the line out. One change-log row."""
        reason = _text("reason", reason)
        with transaction(self.conn):
            row = self.conn.execute("SELECT * FROM transactions WHERE id = ?", (transaction_id,)).fetchone()
            if row is None:
                raise NotFound(f"transaction {transaction_id} not found")
            tx = transaction_from_row(row)
            if tx.cancelled:
                raise InvalidInput(CANT_CANCEL_TWICE)
            loan = self.get_loan(tx.loan_id)
            latest = self._cancellable(loan, today)
            if latest is None or latest.id != tx.id:
                raise InvalidInput(CANT_CANCEL_NOT_LATEST)
            stamp = self._stamp()
            undo = json.loads(row["undo"]) if row["undo"] else {}
            line_written = put_back = False
            if tx.type is TxType.REDEEM:
                self._write_loan(loan.id, _convert({"status": Status.ACTIVE, "done_date": None}))
                self.conn.execute(  # the receipt jobs the redeem closed: open again
                    "UPDATE write_jobs SET given_back_at = NULL, close_reason = NULL"
                    " WHERE loan_id = ? AND close_reason LIKE ?",
                    (loan.id, f"Loan redeemed (transaction {tx.id})%"),
                )
                put_back = self.conn.execute(  # Boss OK: red, "put it back", buzzed again; not done any more
                    "UPDATE fetch_items SET state = ?, cancelled_at = ?, done_at = NULL, done_by = NULL,"
                    " buzz = (SELECT MAX(buzz) + 1 FROM fetch_items) WHERE transaction_id = ?",
                    (FETCH_CANCELLED, stamp, tx.id),
                ).rowcount > 0
            else:
                self._write_loan(loan.id, _loan_back(undo))
                job = self.conn.execute(
                    "SELECT id, given_back_at FROM write_jobs WHERE transaction_id = ?", (tx.id,)
                ).fetchone()
                if job is not None and job["given_back_at"] is None:
                    self.conn.execute(
                        "UPDATE write_jobs SET given_back_at = ?, close_reason = ? WHERE id = ?",
                        (stamp, f"{CANCELLED_BEFORE_WRITTEN}: {reason}", job["id"]),
                    )
                else:  # taken on paper: the boss wrote its line by hand, so he crosses it out
                    line_written = job is not None or tx.on_paper
            self.conn.execute(
                "UPDATE transactions SET cancelled_at = ?, cancel_reason = ? WHERE id = ?", (stamp, reason, tx.id)
            )
            details = {"transaction": tx.id, "total": tx.total_paid or 0, "line_written": line_written,
                       "put_back": put_back}
            self._audit(loan.id, PAYMENT_CANCELLED, tx.type.value, json.dumps(details), reason)
        return CancelledPayment(self.get_transaction(tx.id), loan.customer_name, loan.item_code, loan.item_type,
                                tx.total_paid or 0, line_written, put_back)

    # ------------------------------------- payments taken on paper (Boss OK 0.3.0 stage 6)

    def allow_paper_day(self, day: date, *, today: date, by: str) -> int:
        """The boss's OK to enter the payments taken on paper on `day` (while the PC was off): the
        change log, with who gave it (`by`: on his phone, or the password on the PC). Gives the OK's
        id, which each of that day's paper payments entered today carries."""
        if day > today:
            raise InvalidInput(f"{day} is after today")
        with transaction(self.conn):
            return self._audit(None, PAPER_DAY, day.isoformat(), json.dumps({"by": _text("by", by)}),
                               "Payments taken on paper, entered later")

    def rate_settings_on(self, day: date) -> tuple[calc.RateSettings, date | None, bool]:
        """The rate settings in force at the end of `day` (25 Nov 2026), from the change log: each changed
        since then is put back to its value before its first change after that day. Also the first
        day they changed since (None: not since), and whether the log said every old value (if not,
        today's settings, and the screen warns)."""
        values = {key: self.get_setting(key) for key in RATE_KEYS}
        after = (day + timedelta(days=1)).isoformat()
        changed_on, known = None, True
        for key in RATE_KEYS:
            row = self.conn.execute(
                "SELECT old_value, at FROM audit_log WHERE what = ? AND at >= ? ORDER BY id LIMIT 1", (key, after)
            ).fetchone()
            if row is None:
                continue
            changed = date.fromisoformat(row["at"][:10])
            changed_on = changed if changed_on is None else min(changed_on, changed)
            if row["old_value"] is None:
                known = False
            else:
                values[key] = row["old_value"]
        if not known:
            return self.rate_settings(), changed_on, False
        return calc.RateSettings(rate_low=Decimal(values["rate_low"]), rate_high=Decimal(values["rate_high"]),
                                 threshold=int(values["rate_threshold"])), changed_on, True

    def paper_total(self, loan_id: int, tx_type: TxType, day: date, *, months_paid: Decimal | int | None = None,
                    principal_paid: int | None = None) -> int:
        """A paper payment's total on its day (for the boss's phone only, when he is asked for another try)."""
        loan = self.get_loan(loan_id)
        if tx_type is TxType.REDEEM:
            return self.quote_redeem(loan, day).total
        if tx_type is TxType.RENEW:
            if months_paid is None:
                raise InvalidInput("type the months paid")
            return self.quote_renew(loan, day, months_paid).total
        if tx_type is TxType.PARTIAL:
            if principal_paid is None:
                raise InvalidInput("type the loan paid off")
            return self.quote_partial(loan, day, principal_paid, self.rate_settings_on(day)[0]).total
        raise InvalidInput("a payment taken on paper is a redeem, a renewal or a partial payment")

    def paper_mismatches(self, loan_id: int, today: date) -> int:
        """Paper payments for this loan that didn't match, typed today."""
        return self.conn.execute(
            "SELECT COUNT(*) FROM audit_log WHERE loan_id = ? AND what = ? AND substr(at, 1, 10) = ?",
            (loan_id, PAPER_MISMATCH, today.isoformat()),
        ).fetchone()[0]

    def _paper_retry_needed(self, loan_id: int, today: date) -> bool:
        """PAPER_TRIES didn't match today, and the boss gave no OK since the last one that didn't."""
        if self.paper_mismatches(loan_id, today) < PAPER_TRIES:
            return False
        last = {row["what"]: row["id"] for row in self.conn.execute(
            "SELECT what, MAX(id) AS id FROM audit_log WHERE loan_id = ? AND what IN (?, ?) AND substr(at, 1, 10) = ?"
            " GROUP BY what", (loan_id, PAPER_MISMATCH, PAPER_RETRY, today.isoformat()))}
        return last.get(PAPER_RETRY, 0) < last[PAPER_MISMATCH]

    def allow_paper_retry(self, loan_id: int, *, day: date, today: date, by: str) -> int:
        """The boss's OK for one more try at this loan's paper payment of `day`, after PAPER_TRIES didn't
        match (his phone showed him the difference): the change log, with who gave it."""
        loan = self.get_loan(loan_id)
        with transaction(self.conn):
            return self._audit(loan.id, PAPER_RETRY, day.isoformat(), json.dumps({"by": _text("by", by)}),
                               f"{PAPER_TRIES} tries didn't match")

    def _paper_ok(self, ok: int | None, day: date, today: date) -> str:
        """The boss's OK for `day`'s paper payments, given today: who gave it."""
        row = None if ok is None else self.conn.execute(
            "SELECT what, old_value, new_value, at FROM audit_log WHERE id = ?", (ok,)).fetchone()
        if row is None or row["what"] != PAPER_DAY or row["old_value"] != day.isoformat() or row["at"][:10] != today.isoformat():
            raise InvalidInput(f"a payment taken on paper on {day} needs the boss's OK for that day, given today")
        return json.loads(row["new_value"] or "{}").get("by", "")

    def paper_payment(
        self, loan_id: int, tx_type: TxType, *, day: date, today: date, written_total: int, ok: int | None,
        months_paid: Decimal | int | None = None, principal_paid: int | None = None, past_year_ok: int | None = None,
        note: str | None = None,
    ) -> ActionResult:
        """A payment taken on paper on `day` while the PC was off, entered later (stage 6): worked
        out with that day's rules and checked against the amount written on the sheet; saved on that
        day, marked with when it was entered and the boss's OK for that day (`ok`, allow_paper_day).
        In date order for each loan: never before its newest saved payment, never after today. A
        redeem adds no line to Items to fetch (the item was given out that day); a renewal or partial
        payment, no receipt job (the boss wrote its line by hand); a partial payment's new rate is from
        the rate settings of that day. The change log has it. One that doesn't match is in the change
        log with what was typed (never the total); after PAPER_TRIES for one item in a day, each try
        needs the boss's OK (allow_paper_retry)."""
        if written_total <= 0:
            raise InvalidInput("type the amount written on the sheet")
        note = _note(note)
        mismatch = None
        with transaction(self.conn):
            if day > today:
                raise InvalidInput(f"{day} is after today")
            by = self._paper_ok(ok, day, today)
            loan = self._payable_loan(loan_id)
            newest = self.conn.execute(
                "SELECT MAX(business_date) FROM transactions WHERE loan_id = ? AND cancelled_at IS NULL", (loan.id,)
            ).fetchone()[0]
            if newest is not None and day < date.fromisoformat(newest):
                raise PaperOutOfOrder(loan.item_code, date.fromisoformat(newest), day)
            if self._paper_retry_needed(loan.id, today):
                raise PaperNeedsOk(loan.item_code, self.paper_mismatches(loan.id, today))
            total = self.paper_total(loan.id, tx_type, day, months_paid=months_paid, principal_paid=principal_paid)
            if written_total != total:
                mismatch = loan  # nothing saved; the change log has what was typed (below, kept)
            else:
                year_ok = self._check_past_year(loan, day, past_year_ok)  # that day's rules: past its 1-year date then
                if tx_type is TxType.REDEEM:
                    tx_id, closed = self._redeem(loan, day, total, year_ok, fetch=False)
                elif tx_type is TxType.RENEW:
                    tx_id, _ = self._renew(loan, day, months_paid, total, year_ok, job=False)
                    closed = []
                else:
                    rate = self.quote_partial(loan, day, principal_paid, self.rate_settings_on(day)[0]).new_rate
                    tx_id, _ = self._partial(loan, day, principal_paid, total, new_rate=rate, past_year_ok=year_ok,
                                             job=False)
                    closed = []
                self.conn.execute(
                    "UPDATE transactions SET paper_entered_at = ?, paper_ok = ?, paper_ok_by = ? WHERE id = ?",
                    (self._stamp(), ok, by, tx_id),
                )
                self._set_note(tx_id, note)
                self._audit(loan.id, PAPER_PAYMENT, tx_type.value,
                            json.dumps({"day": day.isoformat(), "total": total, "transaction": tx_id, "ok": ok}), None)
        if mismatch is not None:
            typed = {"day": day.isoformat(), "typed": written_total}
            if months_paid is not None and tx_type is TxType.RENEW:
                typed["months"] = _decimal_text(Decimal(months_paid))
            if principal_paid is not None and tx_type is TxType.PARTIAL:
                typed["paid_off"] = principal_paid
            with transaction(self.conn):
                self._audit(mismatch.id, PAPER_MISMATCH, tx_type.value, json.dumps(typed), None)
            raise NotAsWritten(mismatch.item_code, day, self.paper_mismatches(mismatch.id, today))
        return self._redeem_result(tx_id, closed) if tx_type is TxType.REDEEM else ActionResult(self.get_transaction(tx_id), None)

    def paper_payments_on(self, day: date) -> list[Transaction]:
        """The payments taken on paper on `day` entered so far (not cancelled), as entered."""
        rows = self.conn.execute(
            "SELECT * FROM transactions WHERE business_date = ? AND paper_entered_at IS NOT NULL"
            " AND cancelled_at IS NULL ORDER BY id",
            (day.isoformat(),),
        )
        return [transaction_from_row(row) for row in rows]

    # ------------------------------------------------- money to count (spec 3.12)

    def send_to_count(
        self,
        loan_id: int,
        action: TxType,
        *,
        today: date,
        expected_total: int,
        months_paid: Decimal | int | None = None,
        principal_paid: int | None = None,
        past_year_ok: int | None = None,
        note: str | None = None,
    ) -> CountJob:
        """Saves no payment: a job with its number and the exact amount, for someone to
        count. Checked as Collect would be, so what is sent can be saved when counted;
        the boss's OK past the 1-year date goes with it, and counting uses it; staff's note too."""
        note = _note(note)
        with transaction(self.conn):
            loan = self._payable_loan(loan_id)
            ok = self._check_past_year(loan, today, past_year_ok)
            new_rate = None
            if action is TxType.REDEEM:
                total = self.quote_redeem(loan, today).total
            elif action is TxType.RENEW:
                self._check_receipt_not_with_boss(loan.id)
                quote = self.quote_renew(loan, today, months_paid)
                total, months_paid = quote.total, quote.months_paid
            elif action is TxType.PARTIAL:
                self._check_receipt_not_with_boss(loan.id)
                quote = self.quote_partial(loan, today, principal_paid)
                total, new_rate = quote.total, quote.new_rate
            else:
                raise InvalidInput(f"{action} can't be sent to be counted")
            _check_total(total, expected_total)
            number = self.conn.execute(
                "SELECT COALESCE(MAX(job_number), 0) + 1 FROM count_jobs WHERE job_date = ?", (today.isoformat(),)
            ).fetchone()[0]
            job_id = self.conn.execute(
                """
                INSERT INTO count_jobs (loan_id, job_date, job_number, type, months_paid, principal_paid,
                    new_rate, total, customer_name, item_code, item_type, created_at, past_year_ok, note)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    loan.id,
                    today.isoformat(),
                    number,
                    action.value,
                    None if action is not TxType.RENEW else _decimal_text(months_paid),
                    None if action is not TxType.PARTIAL else principal_paid,
                    None if new_rate is None else _decimal_text(new_rate),
                    total,
                    loan.customer_name,
                    loan.item_code,
                    loan.item_type.value,
                    self._stamp(),
                    ok,
                    note,
                ),
            ).lastrowid
            # Boss OK 0.2.3: a Redeem's item to fetch shows at once, "counting"
            if action is TxType.REDEEM and _has_phones(self.get_setting(PHONES)):
                self._add_fetch_item(today, count_job_id=job_id)
        return self.get_count_job(job_id)

    def get_count_job(self, job_id: int) -> CountJob:
        row = self.conn.execute("SELECT * FROM count_jobs WHERE id = ?", (job_id,)).fetchone()
        if row is None:
            raise NotFound(f"counting job {job_id} not found")
        return _count_job(row)

    def waiting_count_jobs(self) -> list[CountJob]:
        """The money still to count, oldest first, from any day."""
        rows = self.conn.execute(
            "SELECT * FROM count_jobs INDEXED BY idx_count_jobs_waiting"
            " WHERE status = 'waiting' ORDER BY job_date, job_number"
        )
        return [_count_job(row) for row in rows]

    def waiting_lines(self) -> list[WaitingLine]:
        """For the Customer screen, oldest first: only the names and the amounts."""
        rows = self.conn.execute(
            "SELECT customer_name, total FROM count_jobs INDEXED BY idx_count_jobs_waiting"
            " WHERE status = 'waiting' ORDER BY job_date, job_number"
        )
        return [WaitingLine(row["customer_name"], row["total"]) for row in rows]

    def _waiting_count_job(self, job_id: int) -> CountJob:
        job = self.get_count_job(job_id)
        if job.status is not CountStatus.WAITING:
            raise InvalidInput(f"Count {job.job_number} is already closed")
        return job

    def count_job_counted(self, job_id: int) -> ActionResult:
        """The money is counted: save the payment exactly as Collect would have, with the
        figures fixed when it was sent, on the day it was sent."""
        with transaction(self.conn):
            job = self._waiting_count_job(job_id)
            loan = self._active_loan(job.loan_id)
            write_job_id, closed_ids = None, []
            # The 1-year date was checked when it was sent: the job keeps the boss's OK.
            ok = job.past_year_ok
            if job.type is TxType.REDEEM:
                tx_id, closed_ids = self._redeem(loan, job.job_date, job.total, ok, count_job=job.id)
            elif job.type is TxType.RENEW:
                tx_id, write_job_id = self._renew(loan, job.job_date, job.months_paid, job.total, ok)
            else:
                tx_id, write_job_id = self._partial(
                    loan, job.job_date, job.principal_paid, job.total, job.new_rate, past_year_ok=ok
                )
            self._set_note(tx_id, job.note)
            self.conn.execute(
                "UPDATE count_jobs SET status = 'counted', closed_at = ?, transaction_id = ? WHERE id = ?",
                (self._stamp(), tx_id, job.id),
            )
        write_job = None if write_job_id is None else self.get_write_job(write_job_id)
        closed = tuple(self.get_write_job(closed_id) for closed_id in closed_ids)
        return ActionResult(self.get_transaction(tx_id), write_job, closed)

    def cancel_count_job(self, job_id: int) -> CountJob:
        """Drop it: nothing is saved. Its number is not given again that day."""
        with transaction(self.conn):
            self._waiting_count_job(job_id)
            self.conn.execute(
                "UPDATE count_jobs SET status = 'cancelled', closed_at = ? WHERE id = ?", (self._stamp(), job_id)
            )
            # Boss OK 0.2.3: its item to fetch turns red, "put it back", buzzed again; not done
            # any more, even if it was fetched: Put back is what is left to do
            self.conn.execute(
                "UPDATE fetch_items SET state = ?, cancelled_at = ?, done_at = NULL, done_by = NULL,"
                " buzz = (SELECT MAX(buzz) + 1 FROM fetch_items) WHERE count_job_id = ?",
                (FETCH_CANCELLED, self._stamp(), job_id),
            )
        return self.get_count_job(job_id)

    # --------------------------------------------------- special rate (spec 3.13)

    def set_special_rate(self, loan_id: int, on: bool, reason: str | None = None) -> bool:
        """The boss's switch (the screen asks for the password), logged. On: the lower rate
        setting whatever the amount. Off: the rate is picked again from the amount.
        False if it did not change."""
        with transaction(self.conn):
            loan = self._active_loan(loan_id)
            _check_not_waiting(loan)  # the figures of what is being counted can't change
            if loan.special_rate == bool(on):
                return False
            rate = calc.loan_rate(loan.current_amount, self.rate_settings(), bool(on))
            self._write_loan(loan.id, {"special_rate": int(bool(on)), "current_rate": _decimal_text(rate)})
            self._audit(loan.id, SPECIAL_RATE, int(loan.special_rate), int(bool(on)), reason)
            if rate != loan.current_rate:
                self._audit(loan.id, "current_rate", _decimal_text(loan.current_rate), _decimal_text(rate), reason)
        return True

    def _insert_transaction(
        self,
        loan_id: int,
        tx_type: TxType,
        business_date: date,
        *,
        months_owed: Decimal | None = None,
        months_paid: Decimal | None = None,
        rate_used: Decimal | None = None,
        interest: calc.Interest | None = None,
        principal_paid: int | None = None,
        total_paid: int | None = None,
        new_amount: int | None = None,
        new_start_date: date | None = None,
        note: str | None = None,
        past_year_ok: int | None = None,
        money_given: int | None = None,
        new_rate: Decimal | None = None,
        undo: str | None = None,
    ) -> int:
        exact_x100 = collected = diff_x100 = None
        if interest is not None:
            rate_used = interest.rate
            exact_x100 = calc.to_x100(interest.exact)
            collected = interest.collected
            # Saved so that exact + difference always equals collected.
            diff_x100 = collected * 100 - exact_x100
        loan = self.conn.execute(  # the snapshot: the loan as it is now, before this changes it
            "SELECT customer_name, address, item_code, item_type, pawn_date, original_amount, special_rate"
            " FROM loans WHERE id = ?",
            (loan_id,),
        ).fetchone()
        cur = self.conn.execute(
            """
            INSERT INTO transactions (loan_id, type, business_date, created_at,
                months_owed, months_paid, rate_used, interest_exact_x100,
                interest_collected, rounding_diff_x100, principal_paid, total_paid,
                new_amount, new_start_date, note, snap_customer_name, snap_address,
                snap_item_code, snap_item_type, snap_first_line_date, snap_first_line_amount,
                snap_special_rate, past_year_ok, money_given, new_rate, undo)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                loan_id,
                tx_type.value,
                business_date.isoformat(),
                self._stamp(),
                None if months_owed is None else _decimal_text(months_owed),
                None if months_paid is None else _decimal_text(months_paid),
                None if rate_used is None else _decimal_text(rate_used),
                exact_x100,
                collected,
                diff_x100,
                principal_paid,
                total_paid,
                new_amount,
                None if new_start_date is None else new_start_date.isoformat(),
                note,
                *loan,
                past_year_ok,
                money_given,
                None if new_rate is None else _decimal_text(new_rate),
                undo,
            ),
        )
        return cur.lastrowid

    def _write_loan(self, loan_id: int, values: dict[str, object]) -> None:
        """Write already converted values. Column names come from this file only."""
        assignments = ", ".join(f"{field} = ?" for field in values)
        self.conn.execute(
            f"UPDATE loans SET {assignments}, updated_at = ? WHERE id = ?",
            (*values.values(), self._stamp(), loan_id),
        )

    # ------------------------------------------------------------ write jobs

    def _insert_write_job(
        self, loan_id: int, transaction_id: int, today: date, line_date: date, line_amount: int
    ) -> int:
        # Running number per day, never reused: given-back jobs still count, and so do the
        # numbers of Add money the boss cancelled (their jobs are gone).
        number = self.conn.execute(
            """
            SELECT COALESCE(MAX(job_number), 0) + 1 FROM (
                SELECT job_number FROM write_jobs WHERE job_date = ?
                UNION ALL SELECT job_number FROM cancelled_receipt_numbers WHERE job_date = ?
            )
            """,
            (today.isoformat(), today.isoformat()),
        ).fetchone()[0]
        cur = self.conn.execute(
            """
            INSERT INTO write_jobs (loan_id, transaction_id, job_date, job_number,
                line_date, line_amount, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                loan_id,
                transaction_id,
                today.isoformat(),
                number,
                line_date.isoformat(),
                line_amount,
                self._stamp(),
            ),
        )
        return cur.lastrowid

    def get_write_job(self, job_id: int) -> WriteJob:
        row = self.conn.execute(_JOB_SELECT + " WHERE w.id = ?", (job_id,)).fetchone()
        if row is None:
            raise NotFound(f"write job {job_id} not found")
        return _write_job(row)

    def open_write_jobs(self) -> list[WriteJob]:
        """Receipts for the boss to write, oldest first, from any day."""
        rows = self.conn.execute(
            _JOB_SELECT + " WHERE w.given_back_at IS NULL ORDER BY w.job_date, w.job_number"
        )
        return [_write_job(row) for row in rows]

    def open_jobs_for_loan(self, loan_id: int) -> list[WriteJob]:
        rows = self.conn.execute(
            _JOB_SELECT + " WHERE w.loan_id = ? AND w.given_back_at IS NULL"
            " ORDER BY w.job_date, w.job_number",
            (loan_id,),
        )
        return [_write_job(row) for row in rows]

    def give_back(self, job_id: int) -> WriteJob:
        """The boss wrote the line and staff checked the paper."""
        with transaction(self.conn):
            job = self.get_write_job(job_id)
            if job.given_back_at is not None:
                raise InvalidInput(f"write job {job_id} was already given back")
            self.conn.execute(
                "UPDATE write_jobs SET given_back_at = ? WHERE id = ?", (self._stamp(), job_id)
            )
        return self.get_write_job(job_id)

    # ----------------------------------------------------------------- admin

    def _audit(
        self,
        loan_id: int | None,
        what: str,
        old: object,
        new: object,
        reason: str | None,
    ) -> int:
        """One change-log row; gives its id."""
        return self.conn.execute(
            "INSERT INTO audit_log (at, loan_id, what, old_value, new_value, reason)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (
                self._stamp(),
                loan_id,
                what,
                None if old is None else str(old),
                None if new is None else str(new),
                reason,
            ),
        ).lastrowid

    def update_loan(self, loan_id: int, changes: dict[str, object], reason: str) -> int:
        """Admin edit. Every changed field becomes one change-log row.

        Returns how many fields actually changed.
        """
        reason = clean_text(reason) if isinstance(reason, str) else ""
        if not reason:
            raise InvalidInput("a reason is required")
        new_values = _convert(changes)
        with transaction(self.conn):
            row = self.conn.execute("SELECT * FROM loans WHERE id = ?", (loan_id,)).fetchone()
            if row is None:
                raise NotFound(f"loan {loan_id} not found")
            changed = {f: v for f, v in new_values.items() if v != row[f]}
            if not changed:
                return 0
            _check_not_waiting(self.get_loan(loan_id))
            if "pawn_date" in changed:
                self._check_after_go_live(changed.get("item_code", row["item_code"]), changed["pawn_date"])
            code = changed.get("item_code", row["item_code"])
            status = changed.get("status", row["status"])
            if "item_code" in changed:
                if self.item_code_used(code, other_than_loan=loan_id):
                    raise ItemCodeInUse(code)
                self._check_code_given(code)
            if status == Status.ACTIVE and ("item_code" in changed or "status" in changed):
                other = self.conn.execute(
                    "SELECT 1 FROM loans WHERE item_code = ? AND status = 'active' AND id != ?",
                    (code, loan_id),
                ).fetchone()
                if other:
                    raise ItemCodeInUse(code)
            self._write_loan(loan_id, changed)
            for field, value in changed.items():
                self._audit(loan_id, field, row[field], value, reason)
        return len(changed)

    def forfeit_loans(
        self, loan_ids: Iterable[int], *, today: date, reason: str = "Past the 1-year date"
    ) -> int:
        """Mark active loans that are past their forfeit date as Forfeited."""
        ids = list(dict.fromkeys(loan_ids))
        if not ids:
            raise InvalidInput("no loans chosen")
        with transaction(self.conn):
            for loan_id in ids:
                loan = self._active_loan(loan_id)
                _check_not_waiting(loan)
                if not calc.can_forfeit(loan.forfeit_from_date, today):
                    raise InvalidInput(
                        f"{loan.item_code} cannot be forfeited until {loan.forfeitable_from}"
                    )
                self._insert_transaction(loan_id, TxType.FORFEIT, today, note=reason)
                self._write_loan(loan_id, _convert({"status": Status.FORFEITED}))
                self._audit(loan_id, "status", loan.status.value, Status.FORFEITED.value, reason)
        return len(ids)

    # --------------------------------------------- lost receipts (spec 3.10)

    def next_lost_case_number(self) -> int:
        """The number the next case gets (New case shows it before saving)."""
        row = self.conn.execute("SELECT seq FROM sqlite_sequence WHERE name = 'lost_cases'").fetchone()
        return (row["seq"] if row else 0) + 1

    def get_lost_case(self, case_id: int) -> LostCase:
        row = self.conn.execute("SELECT * FROM lost_cases WHERE id = ?", (case_id,)).fetchone()
        if row is None:
            raise NotFound(f"lost-receipt case {case_id} not found")
        return lost_case_from_row(row)

    def lost_cases(self) -> list[LostCase]:
        """Every case, newest first."""
        return [lost_case_from_row(row) for row in self.conn.execute("SELECT * FROM lost_cases ORDER BY id DESC")]

    def lost_cases_due(self, today: date) -> list[LostCase]:
        """Open cases whose customer was to come back today or earlier."""
        return [case for case in self.lost_cases() if case.due(today)]

    def lost_steps(self, case_id: int) -> list[LostStep]:
        rows = self.conn.execute("SELECT * FROM lost_case_steps WHERE case_id = ? ORDER BY id", (case_id,))
        return [lost_step_from_row(row) for row in rows]

    def later_lines(self) -> dict[int, list[tuple[date, int]]]:
        """Each loan's lines after the first (renewals, partial payments, money added):
        loan id -> [(date, amount)]."""
        lines: dict[int, list[tuple[date, int]]] = {}
        rows = self.conn.execute(
            "SELECT loan_id, new_start_date, new_amount FROM transactions"
            " WHERE type IN ('renew', 'partial', 'add_money') AND cancelled_at IS NULL ORDER BY id"
        )
        for row in rows:
            lines.setdefault(row["loan_id"], []).append((date.fromisoformat(row["new_start_date"]), row["new_amount"]))
        return lines

    def open_lost_case(self, new: NewLostCase, *, today: date) -> LostCase:
        """Staff start a case, only when the shop wants to follow it (spec 3.10). With its
        loan, the Counter blocks the receipt at once."""
        told = new.told
        values = (
            _text("customer_name", new.customer_name),
            _text("address", new.address),
            _optional_text("phone", new.phone),
            _optional_date("original_date", told.original_date),
            _optional_kyat("original_amount", told.original_amount),
            _optional_date("renew_date", told.renew_date),
            _optional_kyat("new_amount", told.new_amount),
            _optional_text("item_note", new.item_note),
        )
        _no_later_than("the original date", told.original_date, today)
        _no_later_than("the renew date", told.renew_date, today)
        come_back = _come_back(new.come_back_on, today)
        # What they said when the case was opened, as History shows it however it is edited later.
        opened = {"told": dict(zip(TOLD_FIELDS, values[3:7])), "item": values[7]}
        with transaction(self.conn):
            case_id = self.conn.execute(
                """
                INSERT INTO lost_cases (opened_at, customer_name, address, phone, told_original_date,
                    told_original_amount, told_renew_date, told_new_amount, item_note, come_back_on, status)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'searching')
                """,
                (self._stamp(), *values, come_back),
            ).lastrowid
            self._lost_step(case_id, CaseStep.OPENED, note=json.dumps(opened, ensure_ascii=False), come_back_on=come_back)
            if new.loan_id is not None:
                self._link(case_id, new.loan_id)
        return self.get_lost_case(case_id)

    def link_lost_case(self, case_id: int, loan_id: int) -> LostCase:
        """The loan was found: the Counter blocks its receipt from now on."""
        with transaction(self.conn):
            self._link(case_id, loan_id)
        return self.get_lost_case(case_id)

    def _link(self, case_id: int, loan_id: int) -> None:
        case = self._open_case(case_id)
        if case.status is not CaseStatus.SEARCHING:
            raise InvalidInput(f"{case.number} already has its loan")
        loan = self._payable_loan(loan_id)  # not in another open case, not being counted
        self.conn.execute("UPDATE lost_cases SET loan_id = ?, status = 'found' WHERE id = ?", (loan.id, case_id))
        self._lost_step(case_id, CaseStep.LINKED)

    def add_lost_visit(self, case_id: int, note: str, come_back_on: date, *, today: date) -> LostCase:
        """The customer came back: what happened, and when to come again."""
        note = _text("note", note)
        come_back = _come_back(come_back_on, today)
        with transaction(self.conn):
            self._open_case(case_id)
            self.conn.execute("UPDATE lost_cases SET come_back_on = ? WHERE id = ?", (come_back, case_id))
            self._lost_step(case_id, CaseStep.VISIT, note=note, come_back_on=come_back)
        return self.get_lost_case(case_id)

    def edit_lost_case(self, case_id: int, changes: dict[str, object], *, today: date) -> LostCase:
        """Staff correct an open case: the name, address, phone, item note, what the customer
        remembers, or the come-back date (CASE_FIELDS). The changed details go in the
        case's history as one step, each before and after. Nothing changed: no step."""
        unknown = set(changes) - set(CASE_FIELDS)
        if unknown:
            raise InvalidInput(f"a case has no {', '.join(sorted(unknown))}")
        values = {field: CASE_FIELDS[field](value, today) for field, value in changes.items()}
        with transaction(self.conn):
            self._open_case(case_id)
            row = self.conn.execute("SELECT * FROM lost_cases WHERE id = ?", (case_id,)).fetchone()
            changed = {field: [row[field], value] for field, value in values.items() if row[field] != value}
            if not changed:
                return self.get_lost_case(case_id)
            if "come_back_on" in changed and changed["come_back_on"][1] < today.isoformat():
                raise InvalidInput("the come-back date can't be before today")
            assignments = ", ".join(f"{field} = ?" for field in changed)
            self.conn.execute(
                f"UPDATE lost_cases SET {assignments} WHERE id = ?", (*(new for _, new in changed.values()), case_id)
            )
            self._lost_step(
                case_id, CaseStep.EDITED, note=json.dumps(changed, ensure_ascii=False),
                come_back_on=changed["come_back_on"][1] if "come_back_on" in changed else None,
            )
        return self.get_lost_case(case_id)

    def redeem_without_receipt(
        self, case_id: int, *, today: date, expected_total: int, proof_checked: bool, note: str | None = None,
    ) -> ActionResult:
        """The normal redeem, saved with the case, which closes as Redeemed. The shop checks
        the proof on paper; staff tick that it was (required), and may add a note. Only
        ever a redeem: no renewal or partial payment without the receipt."""
        if proof_checked is not True:
            raise InvalidInput("tick that the proof was checked on paper first")
        note = _optional_text("note", note)
        with transaction(self.conn):
            case = self._open_case(case_id)
            if case.loan_id is None:
                raise InvalidInput(f"{case.number} has no loan yet")
            loan = self._active_loan(case.loan_id)
            tx_id, closed_ids = self._redeem(loan, today, expected_total)
            self.conn.execute(
                "UPDATE lost_cases SET status = 'redeemed', transaction_id = ?, closed_at = ? WHERE id = ?",
                (tx_id, self._stamp(), case_id),
            )
            self._lost_step(case_id, CaseStep.REDEEMED, note=note)
        return self._redeem_result(tx_id, closed_ids)

    def allow_past_forfeit_payment(self, loan_id: int, *, today: date, reason: str) -> int:
        """The boss allows one payment on an active loan past its 1-year date (spec 6.2),
        in the change log: the day it was past from, and `reason`. Gives the OK's id, which
        that one payment carries (redeem, renew, partial_payment, send_to_count)."""
        loan = self._active_loan(loan_id)
        if not calc.can_forfeit(loan.forfeit_from_date, today):
            raise InvalidInput(f"{loan.item_code} is not past its 1-year date")
        with transaction(self.conn):
            return self._audit(
                loan.id, PAST_FORFEIT_PAYMENT, loan.forfeitable_from.isoformat(), None, _text("reason", reason)
            )

    def close_lost_case(self, case_id: int, outcome: CaseStatus, note: str | None = None) -> LostCase:
        """Receipt found: the lost receipt is cancelled (the screen asks the boss: his OK lifts
        the Counter's block; `note`, why: "Receipt found"), or Not found (the password; only
        while no loan is linked). The loan itself never changed: it is exactly as before."""
        note = _optional_text("note", note)
        steps = {CaseStatus.RECEIPT_FOUND: CaseStep.RECEIPT_FOUND, CaseStatus.NOT_FOUND: CaseStep.NOT_FOUND}
        if outcome not in steps:
            raise InvalidInput("a case closes as receipt found or not found")
        with transaction(self.conn):
            case = self._open_case(case_id)
            if outcome is CaseStatus.NOT_FOUND and case.loan_id is not None:
                raise InvalidInput(f"{case.number} has a loan, so it can't close as not found")
            self.conn.execute(
                "UPDATE lost_cases SET status = ?, closed_at = ? WHERE id = ?",
                (outcome.value, self._stamp(), case_id),
            )
            self._lost_step(case_id, steps[outcome], note=note)
        return self.get_lost_case(case_id)

    def _open_case(self, case_id: int) -> LostCase:
        case = self.get_lost_case(case_id)
        if not case.is_open:
            raise InvalidInput(f"{case.number} is closed")
        return case

    def _lost_step(self, case_id: int, step: CaseStep, note: str | None = None, come_back_on: str | None = None) -> None:
        """One more step, with the case's loan as it is now."""
        loan_id = self.conn.execute("SELECT loan_id FROM lost_cases WHERE id = ?", (case_id,)).fetchone()["loan_id"]
        self.conn.execute(
            "INSERT INTO lost_case_steps (case_id, at, step, note, come_back_on, loan_id) VALUES (?, ?, ?, ?, ?, ?)",
            (case_id, self._stamp(), step.value, note, come_back_on, loan_id),
        )

    def audit_entries(self, boss_oks_only: bool = False, limit: int | None = None) -> list[AuditEntry]:
        """The change log, newest first. `boss_oks_only`: only how each of the boss's
        requests ended (PHONE_OKS)."""
        where, params = "", []
        if boss_oks_only:
            where = f"WHERE a.what = ? AND a.old_value IN ({', '.join('?' * len(PHONE_OKS))})"
            params = [PHONE_LOG, *PHONE_OKS]
        rows = self.conn.execute(
            f"""
            SELECT a.*, l.item_code, l.item_type, l.customer_name
            FROM audit_log a LEFT JOIN loans l ON l.id = a.loan_id
            {where}
            ORDER BY a.id DESC
            {"LIMIT ?" if limit is not None else ""}
            """,
            [*params, *([limit] if limit is not None else [])],
        )
        return [
            AuditEntry(
                id=r["id"],
                at=r["at"],
                loan_id=r["loan_id"],
                item_code=r["item_code"],
                item_type=ItemType(r["item_type"]) if r["item_type"] else None,
                customer_name=r["customer_name"],
                what=r["what"],
                old_value=r["old_value"],
                new_value=r["new_value"],
                reason=r["reason"],
            )
            for r in rows
        ]
