# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The History tab: a day-by-day diary of everything that happened, and one
loan's whole story across all days. Only reads the database.

Names, item codes and first lines are as they were at the time, so a later
Admin edit does not change the past: money transactions keep a snapshot (db
migration 3), a receipt given back uses its transaction's, and Admin changes
and lost-receipt steps are worked back from the change log.

No Qt here.
"""
from __future__ import annotations

import sqlite3
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from enum import StrEnum

from pawnshop.repo import (
    CaseStep,
    ItemType,
    LostCase,
    LostStep,
    Repo,
    Snapshot,
    Transaction,
    TxType,
    case_number,
    lost_case_from_row,
    lost_step_from_row,
    transaction_from_row,
)


class EventKind(StrEnum):
    PAWN = "pawn"  # one loan typed in at Night entry (in a loan's history)
    NIGHT_ENTRY = "night_entry"  # one Night entry save, with all its loans (in a day's history)
    REDEEM = "redeem"
    RENEW = "renew"
    PARTIAL = "partial"
    ADD_MONEY = "add_money"  # more money on the same item (spec 3.14)
    GIVEN_BACK = "given_back"
    FORFEIT = "forfeit"
    ADMIN = "admin"
    LOST = "lost"  # one step of a lost-receipt case


# The kinds in a day's history, in the order of the filter buttons.
DAY_KINDS = (
    EventKind.REDEEM, EventKind.RENEW, EventKind.PARTIAL, EventKind.ADD_MONEY, EventKind.GIVEN_BACK,
    EventKind.NIGHT_ENTRY, EventKind.FORFEIT, EventKind.ADMIN, EventKind.LOST,
)
_TRANSACTION_KINDS = {
    TxType.PAWN: EventKind.PAWN,
    TxType.REDEEM: EventKind.REDEEM,
    TxType.RENEW: EventKind.RENEW,
    TxType.PARTIAL: EventKind.PARTIAL,
    TxType.FORFEIT: EventKind.FORFEIT,
    TxType.ADD_MONEY: EventKind.ADD_MONEY,
}
_SNAPSHOT_FIELDS = (
    "customer_name", "address", "item_code", "item_type", "pawn_date", "original_amount", "special_rate",
)
# Events saved in the same second: the pawn first, then money, receipts back, Admin, lost receipts.
_SAME_SECOND_ORDER = {
    EventKind.PAWN: 0, EventKind.NIGHT_ENTRY: 0, EventKind.REDEEM: 1, EventKind.RENEW: 1,
    EventKind.PARTIAL: 1, EventKind.ADD_MONEY: 1, EventKind.FORFEIT: 1, EventKind.GIVEN_BACK: 2, EventKind.ADMIN: 3,
    EventKind.LOST: 4,
}


@dataclass(frozen=True)
class Receipt:
    """The receipt that went to the boss: No. 3 of its day."""

    day: date
    number: int


@dataclass(frozen=True)
class Change:
    """One field changed in Admin, as the change log saved it (text)."""

    what: str
    old_value: str | None
    new_value: str | None


@dataclass(frozen=True)
class Event:
    at: datetime
    kind: EventKind
    loan_id: int | None = None
    snapshot: Snapshot | None = None  # the loan as it was then (None: a settings change)
    transaction: Transaction | None = None  # money and forfeits; for a receipt given back, its renewal or partial payment
    receipt: Receipt | None = None  # renew and partial: sent to the boss; given back: the one that came back
    loans: tuple[Event, ...] = ()  # NIGHT_ENTRY: a PAWN event for each loan saved together
    changes: tuple[Change, ...] = ()  # ADMIN
    reason: str | None = None  # ADMIN and FORFEIT
    case: LostCase | None = None  # LOST; and REDEEM, when redeemed without the receipt
    step: LostStep | None = None  # LOST

    @property
    def lent(self) -> int:
        """NIGHT_ENTRY and PAWN: the money lent."""
        if self.kind is EventKind.PAWN:
            return self.snapshot.first_line_amount
        return sum(loan.lent for loan in self.loans)

    def matches(self, text: str) -> bool:
        """Its customer's name or item code contains `text` (any of the loans, for a Night
        entry save; for a lost receipt also the name the customer gave, or the case number)."""
        needle = _folded(text)
        if not needle:
            return True
        if self.kind is EventKind.NIGHT_ENTRY:
            return any(loan.matches(text) for loan in self.loans)
        if self.kind is EventKind.LOST and (
            needle in _folded(self.case.customer_name) or needle in _folded(self.case.number)
        ):
            return True
        return self.snapshot is not None and (
            needle in _folded(self.snapshot.customer_name) or needle in _folded(self.snapshot.item_code)
        )


def _folded(text: str) -> str:
    return unicodedata.normalize("NFC", text).strip().casefold()


def filter_events(events: Iterable[Event], kind: EventKind | None, text: str) -> list[Event]:
    """The events of one kind (None: all) whose name or item code contains `text`."""
    return [e for e in events if (kind is None or e.kind is kind) and e.matches(text)]


def _moment(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp)


# ------------------------------------------------------------------ reading


def day_events(repo: Repo, day: date) -> list[Event]:
    """Everything that happened on `day`, in time order.

    Payments and forfeits count on the business day they were saved for (like
    Reports); Night entry saves, receipts given back and Admin changes on the
    day they were done.
    """
    conn, key = repo.conn, day.isoformat()
    events = _transaction_events(
        conn, "t.business_date = ? AND t.type IN ('redeem', 'renew', 'partial', 'add_money', 'forfeit')", (key,)
    )
    events += _night_entry_saves(_transaction_events(conn, "t.type = 'pawn' AND date(t.created_at) = ?", (key,)))
    events += _given_back_events(conn, "date(w.given_back_at) = ?", (key,))
    events += _admin_events(conn, "date(a.at) = ?", (key,))
    events += _lost_events(conn, "date(s.at) = ?", (key,))
    return _in_time_order(events)


SEARCH_LIMIT = 200  # All days: the newest this many events


def search_all_days(repo: Repo, text: str, limit: int = SEARCH_LIMIT) -> tuple[list[Event], bool]:
    """All days: the events whose name or item code (as it was then) contains `text`,
    newest first. The same events each day's history finds. The second value is
    True when there were more than `limit`, and only the newest were returned."""
    found: list[Event] = []
    for day in _days_matching(repo, text):  # newest first
        found += reversed(filter_events(day_events(repo, day), None, text))
        if len(found) > limit:
            return found[:limit], True
    return found, False


def _days_matching(repo: Repo, text: str) -> list[date]:
    """The days that may have a matching event, newest first (each is checked again
    by filter_events, so a day too many costs time, never a wrong result)."""
    needle = _folded(text)
    if not needle:
        return []

    def hit(*values: str | None) -> bool:
        return any(value and needle in _folded(value) for value in values)

    conn, days, loans = repo.conn, set(), set()
    for row in conn.execute(
        "SELECT loan_id, type, business_date, created_at, snap_customer_name, snap_item_code FROM transactions"
    ):
        if hit(row["snap_customer_name"], row["snap_item_code"]):
            loans.add(row["loan_id"])
            days.add(row["created_at"][:10] if row["type"] == "pawn" else row["business_date"])
    for row in conn.execute(
        """
        SELECT w.given_back_at, t.snap_customer_name, t.snap_item_code
        FROM write_jobs w JOIN transactions t ON t.id = w.transaction_id
        WHERE w.given_back_at IS NOT NULL AND w.close_reason IS NULL
        """
    ):
        if hit(row["snap_customer_name"], row["snap_item_code"]):
            days.add(row["given_back_at"][:10])
    # Admin changes: of loans whose name or code matches now, at a payment, or before or after an edit.
    for row in conn.execute("SELECT id, customer_name, item_code FROM loans"):
        if hit(row["customer_name"], row["item_code"]):
            loans.add(row["id"])
    for row in conn.execute(
        "SELECT loan_id, old_value, new_value FROM audit_log WHERE what IN ('customer_name', 'item_code')"
    ):
        if hit(row["old_value"], row["new_value"]):
            loans.add(row["loan_id"])
    for row in conn.execute("SELECT loan_id, at FROM audit_log WHERE loan_id IS NOT NULL"):
        if row["loan_id"] in loans:
            days.add(row["at"][:10])
    # Lost-receipt steps: by the name the customer gave, the case number, or the case's loan.
    for row in conn.execute(
        "SELECT s.at, s.step, s.loan_id, c.id, c.customer_name FROM lost_case_steps s"
        " JOIN lost_cases c ON c.id = s.case_id"
    ):
        if row["step"] != CaseStep.MARKED and (hit(row["customer_name"], case_number(row["id"])) or row["loan_id"] in loans):
            days.add(row["at"][:10])
    return sorted((date.fromisoformat(day) for day in days), reverse=True)


def loan_events(repo: Repo, loan_id: int) -> list[Event]:
    """One loan's whole story, oldest first: pawned, every payment, receipts given back,
    Admin changes, and every step of a lost-receipt case for it."""
    conn = repo.conn
    events = _transaction_events(conn, "t.loan_id = ?", (loan_id,))
    events += _given_back_events(conn, "w.loan_id = ?", (loan_id,))
    events += _admin_events(conn, "a.loan_id = ?", (loan_id,))
    events += _lost_events(conn, "c.loan_id = ?", (loan_id,))
    return _in_time_order(events)


def _in_time_order(events: list[Event]) -> list[Event]:
    return sorted(events, key=lambda event: (event.at, _SAME_SECOND_ORDER[event.kind]))


def _transaction_events(conn: sqlite3.Connection, where: str, params: tuple) -> list[Event]:
    rows = conn.execute(
        f"""
        SELECT t.*, w.job_date, w.job_number,
               (SELECT c.id FROM lost_cases c WHERE c.transaction_id = t.id) AS lost_case_id
        FROM transactions t LEFT JOIN write_jobs w ON w.transaction_id = t.id
        WHERE {where} ORDER BY t.id
        """,
        params,
    )
    events = []
    for row in rows:
        tx = transaction_from_row(row)
        events.append(
            Event(
                at=_moment(tx.created_at),
                kind=_TRANSACTION_KINDS[tx.type],
                loan_id=tx.loan_id,
                snapshot=tx.snapshot,
                transaction=tx,
                receipt=_receipt(row),
                reason=tx.note if tx.type is TxType.FORFEIT else None,
                case=_lost_case(conn, row["lost_case_id"]) if row["lost_case_id"] else None,
            )
        )
    return events


def _lost_case(conn: sqlite3.Connection, case_id: int) -> LostCase:
    return lost_case_from_row(conn.execute("SELECT * FROM lost_cases WHERE id = ?", (case_id,)).fetchone())


def _lost_events(conn: sqlite3.Connection, where: str, params: tuple) -> list[Event]:
    """Each step of a lost-receipt case. Not the "marked" steps of the cases made from
    Admin's old Receipt lost marks: the change log has those already (an Admin event)."""
    rows = conn.execute(
        f"""
        SELECT s.* FROM lost_case_steps s JOIN lost_cases c ON c.id = s.case_id
        WHERE s.step != 'marked' AND {where} ORDER BY s.id
        """,
        params,
    ).fetchall()
    cases: dict[int, LostCase] = {}
    events = []
    for row in rows:
        step = lost_step_from_row(row)
        case = cases.get(step.case_id) or cases.setdefault(step.case_id, _lost_case(conn, step.case_id))
        redeem = None
        if step.step is CaseStep.REDEEMED and case.transaction_id is not None:
            redeem = transaction_from_row(
                conn.execute("SELECT * FROM transactions WHERE id = ?", (case.transaction_id,)).fetchone()
            )
        events.append(
            Event(
                at=_moment(step.at),
                kind=EventKind.LOST,
                loan_id=step.loan_id,
                snapshot=_loan_as_of(conn, step.loan_id, step.at),
                transaction=redeem,
                case=case,
                step=step,
            )
        )
    return events


def _receipt(row: sqlite3.Row) -> Receipt | None:
    if row["job_number"] is None:
        return None
    return Receipt(date.fromisoformat(row["job_date"]), row["job_number"])


def _night_entry_saves(pawns: list[Event]) -> list[Event]:
    """Loans saved together at Night entry: one save writes their rows one after
    another (transaction ids in a row) within a few seconds."""
    saves: list[list[Event]] = []
    for pawn in pawns:  # in id order
        last = saves[-1][-1] if saves else None
        together = (
            last is not None
            and pawn.transaction.id == last.transaction.id + 1
            and (pawn.at - last.at).total_seconds() <= 10
        )
        if together:
            saves[-1].append(pawn)
        else:
            saves.append([pawn])
    return [Event(at=group[0].at, kind=EventKind.NIGHT_ENTRY, loans=tuple(group)) for group in saves]


def _given_back_events(conn: sqlite3.Connection, where: str, params: tuple) -> list[Event]:
    """Receipts the boss wrote and staff checked (not those closed when the loan was redeemed)."""
    rows = conn.execute(
        f"""
        SELECT t.*, w.job_date, w.job_number, w.given_back_at
        FROM write_jobs w JOIN transactions t ON t.id = w.transaction_id
        WHERE w.given_back_at IS NOT NULL AND w.close_reason IS NULL AND {where}
        ORDER BY w.id
        """,
        params,
    )
    events = []
    for row in rows:
        tx = transaction_from_row(row)
        events.append(
            Event(
                at=_moment(row["given_back_at"]),
                kind=EventKind.GIVEN_BACK,
                loan_id=tx.loan_id,
                snapshot=tx.snapshot,
                transaction=tx,
                receipt=_receipt(row),
            )
        )
    return events


def _admin_events(conn: sqlite3.Connection, where: str, params: tuple) -> list[Event]:
    """Change-log rows saved together (same moment, loan and reason) become one event.

    Forfeits are left out here: they are already events of their own, with the
    same reason (Repo.forfeit_loans saves both)."""
    rows = conn.execute(
        f"""
        SELECT a.* FROM audit_log a
        WHERE {where}
          AND NOT (a.what = 'status' AND a.new_value = 'forfeited' AND EXISTS (
              SELECT 1 FROM transactions t
              WHERE t.loan_id = a.loan_id AND t.type = 'forfeit' AND t.created_at = a.at))
        ORDER BY a.id
        """,
        params,
    ).fetchall()
    groups: list[list[sqlite3.Row]] = []
    for row in rows:
        last = groups[-1][-1] if groups else None
        if last is not None and (last["at"], last["loan_id"], last["reason"]) == (row["at"], row["loan_id"], row["reason"]):
            groups[-1].append(row)
        else:
            groups.append([row])
    return [
        Event(
            at=_moment(group[0]["at"]),
            kind=EventKind.ADMIN,
            loan_id=group[0]["loan_id"],
            snapshot=_loan_as_of(conn, group[0]["loan_id"], group[0]["at"]),
            changes=tuple(Change(row["what"], row["old_value"], row["new_value"]) for row in group),
            reason=group[0]["reason"],
        )
        for group in groups
    ]


def _loan_as_of(conn: sqlite3.Connection, loan_id: int | None, stamp: str) -> Snapshot | None:
    """The loan's name, address, code and first line right after `stamp`: its values
    now, put back to before any change made later (from the change log)."""
    if loan_id is None:
        return None
    loan = conn.execute(
        f"SELECT {', '.join(_SNAPSHOT_FIELDS)} FROM loans WHERE id = ?",
        (loan_id,),
    ).fetchone()
    values = {field: loan[field] for field in _SNAPSHOT_FIELDS}
    for field in _SNAPSHOT_FIELDS:
        later = conn.execute(
            "SELECT old_value FROM audit_log WHERE loan_id = ? AND what = ? AND at > ? ORDER BY id LIMIT 1",
            (loan_id, field, stamp),
        ).fetchone()
        if later is not None:
            values[field] = later["old_value"]
    return Snapshot(
        customer_name=values["customer_name"],
        address=values["address"],
        item_code=values["item_code"],
        item_type=ItemType(values["item_type"]),
        first_line_date=date.fromisoformat(values["pawn_date"]),
        first_line_amount=int(values["original_amount"]),
        special_rate=bool(int(values["special_rate"])),
    )
