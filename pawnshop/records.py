# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""History's Table view (spec 6.8): every loan, and every pawn, redeem, renew,
partial payment and forfeit, filtered and sorted.

The database does the filtering and sorting, and the screen reads a page at a
time: each page starts just after the last row of the one before (its sort
values and id), so a page deep down costs no more than the first. Every sort
order and filter has an index (db migration 5), and each query says which way
to use them, so it stays quick with millions of rows:

- When many rows match, the list is read in its sort order and each row is
  tested (the dates and status from the index itself); a page is found soon.
- When few match, they are found first, through the dates' or status's index,
  or for a search through the name index, and then just those are sorted.

The counts say which is the case (in_order). Only reads the database. No Qt here.
"""
from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import date
from enum import StrEnum

from pawnshop.db import item_code_order, item_code_order_sql
from pawnshop.repo import (
    LOAN_FIELDS,
    ItemType,
    Loan,
    Repo,
    Status,
    Transaction,
    TxType,
    clean_text,
    like_pattern,
    loan_from_row,
    transaction_from_row,
)

PAGE = 200  # rows read at a time for the screen
EXPORT_LIMIT = 1_000_000  # Excel holds 1,048,576 rows a sheet; more needs a shorter date range
# Read in order, a page tests about PAGE × rows / matches rows; found first, all the
# matches are fetched and sorted. Testing a row from the index costs about a tenth of
# fetching one, so reading in order is quicker once matches² > WALK × rows. A search
# tests each row by fetching it, and the other way reads one narrow index for the
# whole table, so then reading in order needs matches² > WALK_SEARCH × rows.
WALK = 20
WALK_SEARCH = 2000
# The item type and the special rate are not in the sort indexes, so read in order each row
# tested is fetched: about PAGE × rows / matches fetches against the matches, so
# matches² > PAGE × rows.
WALK_ITEM_TYPE = PAGE


class RecordList(StrEnum):
    LOANS = "loans"
    PAYMENTS = "payments"


Record = Loan | Transaction


@dataclass(frozen=True)
class Column:
    """A column the list can be sorted by. `sort`: SQL terms that are never NULL (so
    the next page can start after the last row) and `value`: the same values from a
    record. Ties go by status (or type), then date, then id: the order of the
    column's index, which holds those too, so a filter on them is tested from the
    index alone (db migration 5)."""

    key: str
    sort: tuple[str, ...]
    value: Callable[[Record], tuple[object, ...]]
    newest_first: bool = False  # dates and amounts: the first click puts the newest or largest first


def _loan_column(key: str, sql: str, value: Callable[[Loan], object], newest_first: bool = False) -> Column:
    tail = [(term, read) for term, read in (
        ("loans.status", lambda loan: loan.status.value), ("loans.pawn_date", lambda loan: loan.pawn_date.isoformat()),
    ) if term != sql]
    return Column(
        key, (sql, *(term for term, _ in tail)), lambda loan: (value(loan), *(read(loan) for _, read in tail)),
        newest_first,
    )


def _payment_column(key: str, sql: str, value: Callable[[Transaction], object], newest_first: bool = False) -> Column:
    tail = [(term, read) for term, read in (
        ("t.type", lambda t: t.type.value), ("t.business_date", lambda t: t.business_date.isoformat()),
    ) if term != sql]
    return Column(
        key, (sql, *(term for term, _ in tail)), lambda t: (value(t), *(read(t) for _, read in tail)), newest_first,
    )


def lent(t: Transaction) -> int | None:
    """The money that went out: a pawn's loan, or an Add money's (spec 3.14)."""
    if t.type is TxType.PAWN:
        return t.new_amount
    return t.money_given if t.type is TxType.ADD_MONEY else None


def _amount(amount: int | None) -> int:
    return -1 if amount is None else amount


LOAN_COLUMNS = (
    _loan_column("pawn_date", "loans.pawn_date", lambda loan: loan.pawn_date.isoformat(), True),
    _loan_column(
        "item_code", item_code_order_sql("loans.item_code", "loans.pawn_date"),
        lambda loan: item_code_order(loan.item_code, loan.pawn_date),
    ),
    _loan_column("customer_name", "loans.customer_name", lambda loan: loan.customer_name),
    _loan_column("address", "loans.address", lambda loan: loan.address),
    _loan_column("description", "loans.description", lambda loan: loan.description),
    _loan_column("original_amount", "loans.original_amount", lambda loan: loan.original_amount, True),
    _loan_column("current_amount", "loans.current_amount", lambda loan: loan.current_amount, True),
    _loan_column("status", "loans.status", lambda loan: loan.status.value),
    _loan_column(
        "done_date", "COALESCE(loans.done_date, '')", lambda loan: loan.done_date.isoformat() if loan.done_date else "",
        True,
    ),
)
PAYMENT_COLUMNS = (
    _payment_column("business_date", "t.business_date", lambda t: t.business_date.isoformat(), True),
    _payment_column("type", "t.type", lambda t: t.type.value),
    _payment_column("customer_name", "t.snap_customer_name", lambda t: t.snapshot.customer_name),
    _payment_column(
        "item_code", item_code_order_sql("t.snap_item_code", "t.snap_first_line_date"),
        lambda t: item_code_order(t.snapshot.item_code, t.snapshot.first_line_date),
    ),
    _payment_column("interest", "COALESCE(t.interest_collected, -1)", lambda t: _amount(t.interest_collected), True),
    _payment_column("loan_paid", "COALESCE(t.principal_paid, -1)", lambda t: _amount(t.principal_paid), True),
    _payment_column("collected", "COALESCE(t.total_paid, -1)", lambda t: _amount(t.total_paid), True),
    _payment_column(
        "lent", "(CASE WHEN t.type = 'pawn' THEN t.new_amount WHEN t.type = 'add_money' THEN t.money_given ELSE -1 END)",
        lambda t: lent(t) if lent(t) is not None else -1, True,
    ),
)
COLUMNS = {RecordList.LOANS: LOAN_COLUMNS, RecordList.PAYMENTS: PAYMENT_COLUMNS}
# The Status buttons (loans) and the Type buttons (payments).
CHOICES = {RecordList.LOANS: tuple(Status), RecordList.PAYMENTS: tuple(TxType)}
_TABLE = {RecordList.LOANS: "loans", RecordList.PAYMENTS: "transactions"}
_FROM = {RecordList.LOANS: "loans", RecordList.PAYMENTS: "transactions t"}
_ID = {RecordList.LOANS: "loans.id", RecordList.PAYMENTS: "t.id"}
_DAY = {RecordList.LOANS: "loans.pawn_date", RecordList.PAYMENTS: "t.business_date"}
_CHOICE = {RecordList.LOANS: "loans.status", RecordList.PAYMENTS: "t.type"}
_ITEM_TYPE = {RecordList.LOANS: "loans.item_type", RecordList.PAYMENTS: "t.snap_item_type"}
# The indexes the counts and a search read alone (db migrations 5 and 6): the item type with
# the status or type; the dates with those and the names and codes; and the names with the
# codes, the status or type and the item type (each with a payment's loan where a search needs it).
_TYPE_INDEX ={RecordList.LOANS: "idx_loans_item_type", RecordList.PAYMENTS: "idx_transactions_item_type"}
_DAY_INDEX = {RecordList.LOANS: "idx_loans_day_item_type", RecordList.PAYMENTS: "idx_transactions_day_item_type"}
_SEARCH_INDEX = {RecordList.LOANS: "idx_loans_name", RecordList.PAYMENTS: "idx_transactions_name"}
_SPECIAL_INDEX = "idx_loans_special"  # only the loans with the special rate, with all these (db migration 7)
_LIKE = "LIKE ? ESCAPE '\\'"
_ALIAS = {RecordList.LOANS: "loans.", RecordList.PAYMENTS: "t."}
# A search finds a loan by its name and code now; a payment by them as they were
# then, or now for the few loans whose name or code was corrected in Admin.
_CORRECTED = (
    "SELECT id FROM loans WHERE id IN (SELECT loan_id FROM audit_log WHERE what IN ('customer_name', 'item_code'))"
    f" AND (customer_name {_LIKE} OR item_code {_LIKE})"
)


@dataclass(frozen=True)
class Filters:
    start: date | None = None  # loans: the pawn date; payments: the business day
    end: date | None = None
    choice: Status | TxType | None = None  # None: all
    text: str = ""  # part of the name or item code
    item_type: ItemType | None = None  # None: all
    special: bool = False  # only the loans with the special rate (the Loans list)

    @property
    def dates(self) -> bool:
        return self.start is not None or self.end is not None


@dataclass(frozen=True)
class Sort:
    column: int
    descending: bool


NEWEST_FIRST = Sort(0, True)


@dataclass(frozen=True)
class Row:
    record: Record
    after: tuple[object, ...]  # where the next page starts: this row's sort values and id


def in_order(repo: Repo, which: RecordList, filters: Filters, sort: Sort, shown: int) -> bool:
    """Whether to read the list in its sort order (`shown` rows match), rather than find
    the matching rows first: see WALK. Sorted by the date (or status) that is filtered
    on, the matches are together in that order anyway."""
    size = repo.conn.execute(f"SELECT MAX(id) FROM {_TABLE[which]}").fetchone()[0] or 0
    if clean_text(filters.text):
        return shown * shown > WALK_SEARCH * size
    if filters.item_type is not None or filters.special:
        return shown * shown > WALK_ITEM_TYPE * size
    lead = COLUMNS[which][sort.column].sort[0]
    if (filters.dates and lead == _DAY[which]) or (filters.choice is not None and lead == _CHOICE[which]):
        return True
    return shown * shown > WALK * size


def _one_index(which: RecordList, filters: Filters) -> str:
    """The index that alone answers a search or the counts: the dates' when there are
    dates, then the names' for a search, or else the item type's; for the special loans,
    their own. SQLite left to itself would use the index of a status or item type and
    fetch each of its rows to test it."""
    if filters.special:
        return _SPECIAL_INDEX
    if filters.dates:
        return _DAY_INDEX[which]
    return _SEARCH_INDEX[which] if clean_text(filters.text) else _TYPE_INDEX[which]


def _where(which: RecordList, filters: Filters, ordered: bool, sort: Sort) -> tuple[list[str], list[object]]:
    """The conditions and their values. Read in order (`ordered`), a filter does not use
    its index ("+"), unless the index is in the sort order too. Not read in order, a
    search finds the matching ids in one index alone (_one_index), which holds all it tests."""
    lead = COLUMNS[which][sort.column].sort[0]
    text = clean_text(filters.text)
    found_first = text and not ordered
    conditions: list[str] = []
    params: list[object] = []

    def term(column: str, *also: str) -> str:
        if found_first:  # tested inside the search
            return column.replace(_ALIAS[which], "s.")
        return column if not ordered or lead in (column, *also) else f"+{column}"

    if filters.start:
        conditions.append(f"{term(_DAY[which])} >= ?")
        params.append(filters.start.isoformat())
    if filters.end:
        conditions.append(f"{term(_DAY[which])} <= ?")
        params.append(filters.end.isoformat())
    if filters.choice is not None:  # its index is the status (or type) with the dates
        conditions.append(f"{term(_CHOICE[which], _DAY[which])} = ?")
        params.append(filters.choice.value)
    if filters.item_type is not None:
        conditions.append(f"{term(_ITEM_TYPE[which])} = ?")
        params.append(filters.item_type.value)
    if filters.special:  # written out: the special index is only used for exactly this
        conditions.append(f"{term('loans.special_rate')} = 1")
    if text:
        found = _found(which, "s." if found_first else _ALIAS[which])
        conditions.append(f"({found})")
        params += [like_pattern(text)] * found.count("?")
    if found_first:
        table = f"{_TABLE[which]} s INDEXED BY {_one_index(which, filters)}"
        return [f"{_ID[which]} IN (SELECT s.id FROM {table} WHERE {' AND '.join(conditions)})"], params
    return conditions, params


def _found(which: RecordList, alias: str) -> str:
    """A search: the name or code (`alias`: the table's, e.g. "t.")."""
    fields = ("customer_name", "item_code") if which is RecordList.LOANS else ("snap_customer_name", "snap_item_code")
    likes = [f"{alias}{field} {_LIKE}" for field in fields]
    if which is RecordList.PAYMENTS:
        likes.append(f"{alias}loan_id IN ({_CORRECTED})")
    return " OR ".join(likes)


def page(
    repo: Repo, which: RecordList, filters: Filters, sort: Sort, after: tuple[object, ...] | None = None,
    limit: int = PAGE, ordered: bool = True,
) -> list[Row]:
    """Up to `limit` rows in the sort order, starting after `after` (None: from the top).
    `ordered`: read in order (see in_order)."""
    sql, params = page_query(which, filters, sort, after, limit, ordered)
    read = loan_from_row if which is RecordList.LOANS else transaction_from_row
    records = [read(row) for row in repo.conn.execute(sql, params)]
    value = COLUMNS[which][sort.column].value
    return [Row(record, (*value(record), record.id)) for record in records]


def page_query(
    which: RecordList, filters: Filters, sort: Sort, after: tuple[object, ...] | None, limit: int, ordered: bool
) -> tuple[str, list[object]]:
    """The SQL for page(), and its values. Not read in order, the sort terms do not
    use their index ("+"): the few matching rows are sorted instead."""
    terms = [term if ordered else f"+{term}" for term in (*COLUMNS[which][sort.column].sort, _ID[which])]
    conditions, params = _where(which, filters, ordered, sort)
    order, before = ("DESC", "<") if sort.descending else ("ASC", ">")
    if after is not None:
        conditions.append(f"({', '.join(terms)}) {before} ({', '.join('?' * len(terms))})")
        params += list(after)
    fields = LOAN_FIELDS if which is RecordList.LOANS else "t.*"
    table = _FROM[which]
    if filters.special and not ordered and not clean_text(filters.text):
        table += f" INDEXED BY {_SPECIAL_INDEX}"  # the few special loans, then sorted
    sql = (
        f"SELECT {fields} FROM {table} WHERE {' AND '.join(conditions) or '1'}"
        f" ORDER BY {', '.join(f'{term} {order}' for term in terms)} LIMIT ?"
    )
    return sql, [*params, limit]


def counts_query(which: RecordList, filters: Filters) -> tuple[str, list[object]]:
    """The SQL for counts(), and its values: counted from one index alone (_one_index).
    Whatever is chosen, every status (or type) and item type are counted, so one reading
    fills both rows of buttons."""
    conditions: list[str] = []
    params: list[object] = []
    if filters.start:
        conditions.append(f"{_DAY[which]} >= ?")
        params.append(filters.start.isoformat())
    if filters.end:
        conditions.append(f"{_DAY[which]} <= ?")
        params.append(filters.end.isoformat())
    text = clean_text(filters.text)
    if text:
        found = _found(which, _ALIAS[which])
        conditions.append(f"({found})")
        params += [like_pattern(text)] * found.count("?")
    if filters.special:
        conditions.append("loans.special_rate = 1")
    table = f"{_FROM[which]} INDEXED BY {_one_index(which, filters)}"
    where = " AND ".join(conditions) or "1"
    kinds = f"{_ITEM_TYPE[which]}, {_CHOICE[which]}"
    return f"SELECT {kinds}, COUNT(*) FROM {table} WHERE {where} GROUP BY {kinds}", params


@dataclass(frozen=True)
class Counts:
    """How many rows each status (loans) or type (payments) has with each item type, with
    the dates and the search: the Status (or Type) buttons and the Item type buttons."""

    which: RecordList
    cells: dict[tuple[Status | TxType, ItemType], int]
    special_cells: dict[tuple[Status | TxType, ItemType], int] = field(default_factory=dict)  # the special loans

    def only_special(self) -> Counts:
        """The same counts for the loans with the special rate."""
        return Counts(self.which, self.special_cells)

    def by_choice(self, item_type: ItemType | None = None) -> dict[Status | TxType, int]:
        """Each status or type, among the chosen item type (None: all)."""
        return {
            choice: sum(n for (c, t), n in self.cells.items() if c is choice and item_type in (None, t))
            for choice in CHOICES[self.which]
        }

    def by_item_type(self, choice: Status | TxType | None = None) -> dict[ItemType, int]:
        """Each item type, among the chosen status or type (None: all)."""
        return {
            item_type: sum(n for (c, t), n in self.cells.items() if t is item_type and choice in (None, c))
            for item_type in ItemType
        }

    def total(self, choice: Status | TxType | None = None, item_type: ItemType | None = None) -> int:
        """The rows the list shows: those of the chosen status or type and item type."""
        return sum(n for (c, t), n in self.cells.items() if choice in (None, c) and item_type in (None, t))


def counts(repo: Repo, which: RecordList, filters: Filters) -> Counts:
    """The counts for the buttons (only the dates and the search matter here)."""
    kind = Status if which is RecordList.LOANS else TxType

    def cells(chosen: Filters) -> dict[tuple[Status | TxType, ItemType], int]:
        rows = repo.conn.execute(*counts_query(which, chosen))
        return {(kind(choice), ItemType(item_type)): n for item_type, choice, n in rows}

    special = cells(replace(filters, special=True)) if which is RecordList.LOANS else {}
    return Counts(which, cells(replace(filters, special=False)), special)


def every_row(
    repo: Repo, which: RecordList, filters: Filters, sort: Sort, ordered: bool = True, chunk: int = 5000
) -> Iterator[Record]:
    """All the rows, read a chunk at a time (Export to Excel)."""
    after = None
    while True:
        rows = page(repo, which, filters, sort, after, chunk, ordered)
        for row in rows:
            yield row.record
        if len(rows) < chunk:
            return
        after = rows[-1].after
