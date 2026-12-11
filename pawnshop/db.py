# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""SQLite connection, schema and migrations (spec section 5).

No Qt here, so the database can be tested on its own.
"""
from __future__ import annotations

import json
import re
import secrets
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path


class DatabaseTooNew(Exception):
    """The database was made by a newer version of the app."""


class NoCopyBeforeUpgrade(Exception):
    """The copy of the records that is saved before an upgrade could not be made, so the
    records were not upgraded (and are as they were)."""


def _v1_initial_schema(conn: sqlite3.Connection) -> None:
    statements = [
        """
        CREATE TABLE settings (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE loans (
            id                 INTEGER PRIMARY KEY,
            item_code          TEXT    NOT NULL,
            pawn_date          TEXT    NOT NULL,
            original_amount    INTEGER NOT NULL CHECK (original_amount > 0),
            customer_name      TEXT    NOT NULL,
            address            TEXT    NOT NULL,
            description        TEXT    NOT NULL,
            current_amount     INTEGER NOT NULL CHECK (current_amount > 0),
            current_rate       TEXT    NOT NULL,
            current_start_date TEXT    NOT NULL,
            forfeit_from_date  TEXT    NOT NULL,
            status             TEXT    NOT NULL DEFAULT 'active'
                               CHECK (status IN ('active', 'done', 'forfeited')),
            done_date          TEXT,
            lost_receipt       INTEGER NOT NULL DEFAULT 0 CHECK (lost_receipt IN (0, 1)),
            lost_receipt_note  TEXT,
            created_at         TEXT    NOT NULL,
            updated_at         TEXT    NOT NULL
        )
        """,
        "CREATE INDEX idx_loans_lookup ON loans (pawn_date, original_amount)",
        "CREATE INDEX idx_loans_item_code ON loans (item_code)",
        # A box code can only be used by one active loan at a time (spec 6.4).
        """
        CREATE UNIQUE INDEX uq_loans_active_item_code
            ON loans (item_code) WHERE status = 'active'
        """,
        """
        CREATE TABLE transactions (
            id                  INTEGER PRIMARY KEY,
            loan_id             INTEGER NOT NULL REFERENCES loans (id),
            type                TEXT    NOT NULL
                                CHECK (type IN ('pawn', 'renew', 'partial', 'redeem', 'forfeit')),
            business_date       TEXT    NOT NULL,
            created_at          TEXT    NOT NULL,
            months_owed         TEXT,
            months_paid         TEXT,
            rate_used           TEXT,
            interest_exact_x100 INTEGER,
            interest_collected  INTEGER,
            rounding_diff_x100  INTEGER,
            principal_paid      INTEGER,
            total_paid          INTEGER,
            new_amount          INTEGER,
            new_start_date      TEXT,
            note                TEXT
        )
        """,
        "CREATE INDEX idx_transactions_loan ON transactions (loan_id)",
        "CREATE INDEX idx_transactions_date ON transactions (business_date)",
        """
        CREATE TABLE write_jobs (
            id             INTEGER PRIMARY KEY,
            loan_id        INTEGER NOT NULL REFERENCES loans (id),
            transaction_id INTEGER NOT NULL UNIQUE REFERENCES transactions (id),
            job_date       TEXT    NOT NULL,
            job_number     INTEGER NOT NULL,
            line_date      TEXT    NOT NULL,
            line_amount    INTEGER NOT NULL,
            created_at     TEXT    NOT NULL,
            given_back_at  TEXT,
            UNIQUE (job_date, job_number)
        )
        """,
        "CREATE INDEX idx_write_jobs_loan ON write_jobs (loan_id)",
        """
        CREATE TABLE audit_log (
            id        INTEGER PRIMARY KEY,
            at        TEXT NOT NULL,
            loan_id   INTEGER REFERENCES loans (id),
            what      TEXT NOT NULL,
            old_value TEXT,
            new_value TEXT,
            reason    TEXT
        )
        """,
        # The change log is never edited or deleted (spec section 5).
        """
        CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log
        BEGIN SELECT RAISE(ABORT, 'audit_log rows cannot be changed'); END
        """,
        """
        CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log
        BEGIN SELECT RAISE(ABORT, 'audit_log rows cannot be deleted'); END
        """,
    ]
    for statement in statements:
        conn.execute(statement)
    conn.executemany(
        "INSERT INTO settings (key, value) VALUES (?, ?)",
        [
            ("rate_low", "3"),
            ("rate_high", "2.5"),
            ("rate_threshold", "2000000"),
            ("partial_resets_forfeit", "1"),
        ],
    )


def _v2_write_job_close_reason(conn: sqlite3.Connection) -> None:
    # Why a job was closed automatically, e.g. the loan was redeemed while the
    # receipt was still with the boss (spec 3.9). NULL when given back normally.
    conn.execute("ALTER TABLE write_jobs ADD COLUMN close_reason TEXT")


def _v3_transaction_snapshots(conn: sqlite3.Connection) -> None:
    # The loan as it was at each transaction (the History tab), so a later Admin
    # edit does not change the past. Existing rows get the value from before the
    # first edit after them in the change log, or the loan's value if none.
    snapshot = {
        "snap_customer_name": ("customer_name", "TEXT"),
        "snap_address": ("address", "TEXT"),
        "snap_item_code": ("item_code", "TEXT"),
        "snap_first_line_date": ("pawn_date", "TEXT"),
        "snap_first_line_amount": ("original_amount", "INTEGER"),
    }
    for column, (field, kind) in snapshot.items():
        conn.execute(f"ALTER TABLE transactions ADD COLUMN {column} {kind}")
        conn.execute(
            f"""
            UPDATE transactions SET {column} = COALESCE(
                CAST((SELECT a.old_value FROM audit_log a
                      WHERE a.loan_id = transactions.loan_id AND a.what = '{field}'
                        AND a.at > transactions.created_at
                      ORDER BY a.id LIMIT 1) AS {kind}),
                (SELECT l.{field} FROM loans l WHERE l.id = transactions.loan_id))
            """
        )


def _v4_lost_receipt_cases(conn: sqlite3.Connection) -> None:
    # The Lost receipts tab (spec 3.10): a case follows a customer who lost the
    # receipt, from the first visit to the end. The case number (LR-1, LR-2, ...)
    # is the id, and AUTOINCREMENT never gives a number twice. Its steps are never
    # changed or deleted, like the change log. Loans marked "Receipt lost" in Admin
    # before this become closed cases, and their two columns go.
    statements = [
        """
        CREATE TABLE lost_cases (
            id                   INTEGER PRIMARY KEY AUTOINCREMENT,
            opened_at            TEXT    NOT NULL,
            customer_name        TEXT    NOT NULL,
            address              TEXT    NOT NULL,
            phone                TEXT,
            told_original_date   TEXT,
            told_original_amount INTEGER,
            told_renew_date      TEXT,
            told_new_amount      INTEGER,
            come_back_on         TEXT,
            loan_id              INTEGER REFERENCES loans (id),
            status               TEXT    NOT NULL CHECK (status IN (
                                     'searching', 'found', 'proof',
                                     'redeemed', 'receipt_found', 'not_found', 'marked')),
            proof_id_name        TEXT,
            proof_id_number      TEXT,
            proof_village_head   TEXT,
            proof_village        TEXT,
            proof_letter_date    TEXT,
            proof_signed         INTEGER CHECK (proof_signed IN (0, 1)),
            proof_name_reason    TEXT,
            transaction_id       INTEGER REFERENCES transactions (id),
            closed_at            TEXT
        )
        """,
        # A loan is in at most one open case (the Counter blocks its receipt).
        """
        CREATE UNIQUE INDEX uq_lost_cases_open_loan
            ON lost_cases (loan_id) WHERE status IN ('found', 'proof')
        """,
        "CREATE INDEX idx_lost_cases_loan ON lost_cases (loan_id)",
        """
        CREATE TABLE lost_case_steps (
            id           INTEGER PRIMARY KEY,
            case_id      INTEGER NOT NULL REFERENCES lost_cases (id),
            at           TEXT    NOT NULL,
            step         TEXT    NOT NULL CHECK (step IN (
                             'opened', 'linked', 'visit', 'proof',
                             'redeemed', 'receipt_found', 'not_found', 'marked')),
            note         TEXT,
            come_back_on TEXT,
            loan_id      INTEGER REFERENCES loans (id)
        )
        """,
        "CREATE INDEX idx_lost_case_steps_case ON lost_case_steps (case_id)",
        """
        CREATE TRIGGER lost_case_steps_no_update BEFORE UPDATE ON lost_case_steps
        BEGIN SELECT RAISE(ABORT, 'lost_case_steps rows cannot be changed'); END
        """,
        """
        CREATE TRIGGER lost_case_steps_no_delete BEFORE DELETE ON lost_case_steps
        BEGIN SELECT RAISE(ABORT, 'lost_case_steps rows cannot be deleted'); END
        """,
    ]
    for statement in statements:
        conn.execute(statement)
    marked = conn.execute(
        "SELECT id, customer_name, address, lost_receipt_note, updated_at FROM loans"
        " WHERE lost_receipt = 1 ORDER BY id"
    ).fetchall()
    for loan in marked:
        logged = conn.execute(  # when it was marked, from the change log
            "SELECT at FROM audit_log WHERE loan_id = ? AND what = 'lost_receipt' AND new_value = '1'"
            " ORDER BY id DESC LIMIT 1",
            (loan["id"],),
        ).fetchone()
        at = logged["at"] if logged else loan["updated_at"]
        case_id = conn.execute(
            "INSERT INTO lost_cases (opened_at, customer_name, address, loan_id, status, closed_at)"
            " VALUES (?, ?, ?, ?, 'marked', ?)",
            (at, loan["customer_name"], loan["address"], loan["id"], at),
        ).lastrowid
        conn.execute(
            "INSERT INTO lost_case_steps (case_id, at, step, note, loan_id) VALUES (?, ?, 'marked', ?, ?)",
            (case_id, at, loan["lost_receipt_note"], loan["id"]),
        )
    conn.execute("ALTER TABLE loans DROP COLUMN lost_receipt")
    conn.execute("ALTER TABLE loans DROP COLUMN lost_receipt_note")


def _v5_records_indexes_and_authorship(conn: sqlite3.Connection) -> None:
    # History's Table view (spec 6.8, pawnshop/records.py) sorts and filters every
    # loan and payment in the database and reads a page at a time. Each column it
    # sorts by has an index in exactly its order: the column, then the status (or
    # type) and the date, which also break ties. So a page is read straight from an
    # index, and a filter on the dates or the status is tested in the index too, with
    # millions of rows. The date indexes hold the status or type, so the counts read
    # only the index; so does the name index, which also holds the codes (and a
    # payment's loan) for the search. Expression indexes match records.py exactly.
    # Two first-version indexes are now the first part of a new one, so they go.
    statements = [
        "DROP INDEX idx_loans_item_code",
        "DROP INDEX idx_transactions_date",
        "CREATE INDEX idx_loans_day_status ON loans (pawn_date, status)",
        "CREATE INDEX idx_loans_status_day ON loans (status, pawn_date)",
        "CREATE INDEX idx_loans_code ON loans (item_code, status, pawn_date)",
        "CREATE INDEX idx_loans_name ON loans (customer_name, status, pawn_date, item_code)",
        "CREATE INDEX idx_loans_address ON loans (address, status, pawn_date)",
        "CREATE INDEX idx_loans_description ON loans (description, status, pawn_date)",
        "CREATE INDEX idx_loans_original ON loans (original_amount, status, pawn_date)",
        "CREATE INDEX idx_loans_current ON loans (current_amount, status, pawn_date)",
        "CREATE INDEX idx_loans_done ON loans (COALESCE(done_date, ''), status, pawn_date)",
        "CREATE INDEX idx_transactions_day_type ON transactions (business_date, type)",
        "CREATE INDEX idx_transactions_type_day ON transactions (type, business_date)",
        "CREATE INDEX idx_transactions_name"
        " ON transactions (snap_customer_name, type, business_date, snap_item_code, loan_id)",
        "CREATE INDEX idx_transactions_code ON transactions (snap_item_code, type, business_date)",
        "CREATE INDEX idx_transactions_interest ON transactions (COALESCE(interest_collected, -1), type, business_date)",
        "CREATE INDEX idx_transactions_paid ON transactions (COALESCE(principal_paid, -1), type, business_date)",
        "CREATE INDEX idx_transactions_total ON transactions (COALESCE(total_paid, -1), type, business_date)",
        "CREATE INDEX idx_transactions_lent"
        " ON transactions ((CASE WHEN type = 'pawn' THEN new_amount ELSE -1 END), type, business_date)",
    ]
    for statement in statements:
        conn.execute(statement)
    # Who made the app, kept with the records (see pawnshop/about.py).
    conn.executemany(
        "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
        [("author", "Thant Thu Aung (Teddy)"), ("created_year", "2026")],
    )


def highest_item_number(conn: sqlite3.Connection, letter: str) -> int:
    """The highest number ever saved in a letter's series (spec 3.11): W-3456 → 3456, or
    0 for none. From the loans' codes and the transactions' snapshots, so a number stays
    used even if the boss later changes that loan's code."""
    pattern = f"{letter}-[0-9]*"
    rows = conn.execute(
        "SELECT item_code FROM loans WHERE item_code GLOB ?"
        " UNION SELECT snap_item_code FROM transactions WHERE snap_item_code GLOB ?",
        (pattern, pattern),
    )
    numbers = (row[0][2:] for row in rows)
    return max((int(number) for number in numbers if number.isdigit()), default=0)


def _v6_item_numbers_and_types(conn: sqlite3.Connection) -> None:
    # Night entry gives the item numbers: a yearly letter and a running number, W-1234
    # (spec 3.11). Existing loans keep their codes, and any of those in a letter's
    # series count as used. Each item has a type, kept with the transaction's snapshot.
    # The new indexes let History's table count by item type, and search, from one index
    # alone (pawnshop/records.py): a search with dates reads the dates' index, without
    # them the names'. The name indexes' tail is not part of any sort order, so the type
    # can join it. The other sort indexes stay exactly in their sort order.
    types = "CHECK (%s IN ('normal', 'small_box', 'package'))"
    conn.execute(f"ALTER TABLE loans ADD COLUMN item_type TEXT NOT NULL DEFAULT 'normal' {types % 'item_type'}")
    conn.execute(
        f"ALTER TABLE transactions ADD COLUMN snap_item_type TEXT NOT NULL DEFAULT 'normal' {types % 'snap_item_type'}"
    )
    conn.execute(
        """
        CREATE TABLE item_series (
            year INTEGER PRIMARY KEY,
            letter TEXT NOT NULL UNIQUE CHECK (length(letter) = 1 AND letter BETWEEN 'A' AND 'Z'),
            next_number INTEGER NOT NULL DEFAULT 1 CHECK (next_number >= 1)
        )
        """
    )
    for year, letter in ((2024, "Z"), (2025, "B"), (2026, "W")):
        conn.execute(
            "INSERT INTO item_series (year, letter, next_number) VALUES (?, ?, ?)",
            (year, letter, highest_item_number(conn, letter) + 1),
        )
    statements = [
        "DROP INDEX idx_loans_name",
        "CREATE INDEX idx_loans_name ON loans (customer_name, status, pawn_date, item_code, item_type)",
        "CREATE INDEX idx_loans_item_type ON loans (item_type, status, pawn_date)",
        "CREATE INDEX idx_loans_day_item_type ON loans (pawn_date, status, item_type, customer_name, item_code)",
        "DROP INDEX idx_transactions_name",
        "CREATE INDEX idx_transactions_name"
        " ON transactions (snap_customer_name, type, business_date, snap_item_code, loan_id, snap_item_type)",
        "CREATE INDEX idx_transactions_item_type ON transactions (snap_item_type, type, business_date)",
        "CREATE INDEX idx_transactions_day_item_type"
        " ON transactions (business_date, type, snap_item_type, snap_customer_name, snap_item_code, loan_id)",
    ]
    for statement in statements:
        conn.execute(statement)


def _v7_count_jobs_and_special_rate(conn: sqlite3.Connection) -> None:
    # Payments sent to be counted (spec 3.12) and the boss's special rate (spec 3.13).
    # The partial index holds only the special loans, with all the Table's filters, so
    # its filter counts and searches just those from the index alone (pawnshop/records.py).
    statements = [
        "ALTER TABLE loans ADD COLUMN special_rate INTEGER NOT NULL DEFAULT 0 CHECK (special_rate IN (0, 1))",
        """
        CREATE TABLE count_jobs (
            id INTEGER PRIMARY KEY,
            loan_id INTEGER NOT NULL REFERENCES loans (id),
            job_date TEXT NOT NULL,
            job_number INTEGER NOT NULL,
            type TEXT NOT NULL CHECK (type IN ('redeem', 'renew', 'partial')),
            months_paid TEXT,
            principal_paid INTEGER,
            new_rate TEXT,
            total INTEGER NOT NULL,
            customer_name TEXT NOT NULL,
            item_code TEXT NOT NULL,
            item_type TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'counted', 'cancelled')),
            created_at TEXT NOT NULL,
            closed_at TEXT,
            transaction_id INTEGER REFERENCES transactions (id),
            UNIQUE (job_date, job_number)
        )
        """,
        "CREATE UNIQUE INDEX idx_count_jobs_waiting ON count_jobs (loan_id) WHERE status = 'waiting'",
        "CREATE INDEX idx_loans_special ON loans (pawn_date, status, item_type, customer_name, item_code, special_rate)"
        " WHERE special_rate = 1",
    ]
    for statement in statements:
        conn.execute(statement)


_ITEM_NUMBER = re.compile(r"[A-Z]-[0-9]+")  # the new form (spec 3.11): W-1234


def item_code_order_sql(code: str, day: str) -> str:
    """The sort order of item codes (spec 6.8), as SQL. `code`: the code's column, `day`: the
    pawn date's. By the pawn year, then the number, never the letter: the letters are not in
    alphabetical order. Codes not in the new form go after them, in text order. Migration 8's
    indexes hold exactly this expression: to change it, add a migration with new indexes.

    It is text, so one index reads it in order. The number is padded with spaces, which sort
    before digits: this can't overflow, however many digits a typed code has."""
    return (
        f"(CASE WHEN {code} GLOB '[A-Z]-[0-9]*' AND substr({code}, 3) NOT GLOB '*[^0-9]*'"
        f" THEN '0' || substr({day}, 1, 4) || printf('%20s', ltrim(substr({code}, 3), '0'))"
        f" ELSE '1' || {code} END)"
    )


def item_code_order(code: str, day: date) -> str:
    """The same value as item_code_order_sql, in Python: where the next page of a list starts."""
    if _ITEM_NUMBER.fullmatch(code):
        return f"0{day.isoformat()[:4]}{code[2:].lstrip('0').rjust(20)}"
    return f"1{code}"


def _v8_item_code_order(conn: sqlite3.Connection) -> None:
    # History's table reads item codes in their sort order from these (pawnshop/records.py).
    # The plain code indexes stay: they find a code.
    loans = item_code_order_sql("item_code", "pawn_date")
    transactions = item_code_order_sql("snap_item_code", "snap_first_line_date")
    conn.execute(f"CREATE INDEX idx_loans_code_order ON loans ({loans}, status, pawn_date)")
    conn.execute(f"CREATE INDEX idx_transactions_code_order ON transactions ({transactions}, type, business_date)")


def _v9_special_rate_snapshot(conn: sqlite3.Connection) -> None:
    # Whether the loan had the special rate at each transaction. On the pawn row, with
    # rate_used, it is the rate on the pawn day: the Entry report (spec 6.5) shows it, so a
    # past day's report never changes. Existing rows, as in migration 3: the value from
    # before the first switch after them in the change log, or the loan's value if none.
    conn.execute(
        "ALTER TABLE transactions ADD COLUMN snap_special_rate INTEGER NOT NULL DEFAULT 0"
        " CHECK (snap_special_rate IN (0, 1))"
    )
    conn.execute(
        """
        UPDATE transactions SET snap_special_rate = COALESCE(
            (SELECT CAST(a.old_value AS INTEGER) FROM audit_log a
             WHERE a.loan_id = transactions.loan_id AND a.what = 'special_rate'
               AND a.at > transactions.created_at
             ORDER BY a.id LIMIT 1),
            (SELECT l.special_rate FROM loans l WHERE l.id = transactions.loan_id))
        """
    )


def _v10_lost_case_items_and_edits(conn: sqlite3.Connection) -> None:
    # Lost receipts, changed 16 Nov 2026 (spec 3.10): the shop checks the proof on paper,
    # so a case no longer records it (cases that did keep it). A case has a note of what
    # the item is, and can be edited: each edit is a step of its own. SQLite can't change
    # a CHECK, so the steps table is made again with the new step and its rows copied.
    conn.execute("ALTER TABLE lost_cases ADD COLUMN item_note TEXT")
    statements = [
        """
        CREATE TABLE lost_case_steps_v10 (
            id           INTEGER PRIMARY KEY,
            case_id      INTEGER NOT NULL REFERENCES lost_cases (id),
            at           TEXT    NOT NULL,
            step         TEXT    NOT NULL CHECK (step IN (
                             'opened', 'linked', 'visit', 'proof', 'edited',
                             'redeemed', 'receipt_found', 'not_found', 'marked')),
            note         TEXT,
            come_back_on TEXT,
            loan_id      INTEGER REFERENCES loans (id)
        )
        """,
        "INSERT INTO lost_case_steps_v10 SELECT id, case_id, at, step, note, come_back_on, loan_id FROM lost_case_steps",
        "DROP TABLE lost_case_steps",
        "ALTER TABLE lost_case_steps_v10 RENAME TO lost_case_steps",
        "CREATE INDEX idx_lost_case_steps_case ON lost_case_steps (case_id)",
        """
        CREATE TRIGGER lost_case_steps_no_update BEFORE UPDATE ON lost_case_steps
        BEGIN SELECT RAISE(ABORT, 'lost_case_steps rows cannot be changed'); END
        """,
        """
        CREATE TRIGGER lost_case_steps_no_delete BEFORE DELETE ON lost_case_steps
        BEGIN SELECT RAISE(ABORT, 'lost_case_steps rows cannot be deleted'); END
        """,
    ]
    for statement in statements:
        conn.execute(statement)


def _v11_past_year_oks(conn: sqlite3.Connection) -> None:
    # 17 Nov 2026 (spec 6.2): a payment past the 1-year date needs the boss's OK, a
    # change-log row. The payment keeps it (a payment sent to be counted too, and the
    # payment saved when it is counted), so each OK allows one payment only.
    for statement in (
        "ALTER TABLE transactions ADD COLUMN past_year_ok INTEGER REFERENCES audit_log (id)",
        "ALTER TABLE count_jobs ADD COLUMN past_year_ok INTEGER REFERENCES audit_log (id)",
        "CREATE UNIQUE INDEX uq_transactions_past_year_ok ON transactions (past_year_ok) WHERE past_year_ok IS NOT NULL",
        "CREATE UNIQUE INDEX uq_count_jobs_past_year_ok ON count_jobs (past_year_ok) WHERE past_year_ok IS NOT NULL",
    ):
        conn.execute(statement)


TX_TYPES_V11 = "CHECK (type IN ('pawn', 'renew', 'partial', 'redeem', 'forfeit'))"
TX_TYPES_V12 = "CHECK (type IN ('pawn', 'renew', 'partial', 'redeem', 'forfeit', 'add_money'))"


def _v12_add_money(conn: sqlite3.Connection) -> None:
    # 17 Nov 2026 (spec 3.14): Add money on the same item, a payment type of its own,
    # with the money given out, the new rate, and how the loan was before it (for the
    # boss's Cancel). SQLite can't change a CHECK, so the payments table is made again
    # (SQLite's own way: links between tables are off meanwhile, see migrate): the same
    # columns and every row with its id, then its indexes as they were.
    links_before = {tuple(row) for row in conn.execute("PRAGMA foreign_key_check")}
    table = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'transactions'").fetchone()[0]
    if TX_TYPES_V12 not in table:  # (a table that already allows it is not made again)
        _v12_payments_again(conn, table)
    for column in ("money_given INTEGER", "new_rate TEXT", "undo TEXT"):
        conn.execute(f"ALTER TABLE transactions ADD COLUMN {column}")
    # History's Table: Lent is an Add money's money given, too (records.PAYMENT_COLUMNS).
    conn.execute("DROP INDEX IF EXISTS idx_transactions_lent")
    conn.execute(
        "CREATE INDEX idx_transactions_lent ON transactions"
        " ((CASE WHEN type = 'pawn' THEN new_amount WHEN type = 'add_money' THEN money_given ELSE -1 END),"
        " type, business_date)"
    )
    if {tuple(row) for row in conn.execute("PRAGMA foreign_key_check")} - links_before:
        raise sqlite3.DatabaseError("a record lost the payment it points to")


def _v12_payments_again(conn: sqlite3.Connection, table: str) -> None:
    """The payments table made again with `add_money` allowed: the same columns, every row
    with its id, and its indexes as they were."""
    if table.count(TX_TYPES_V11) != 1 or not table.startswith("CREATE TABLE transactions ("):
        raise sqlite3.DatabaseError("the payments table is not as version 11 made it")
    indexes = [
        row[0] for row in conn.execute(
            "SELECT sql FROM sqlite_master WHERE type = 'index' AND tbl_name = 'transactions' AND sql IS NOT NULL"
        )
    ]
    count = conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0]
    new_table = table.replace(TX_TYPES_V11, TX_TYPES_V12).replace(
        "CREATE TABLE transactions (", "CREATE TABLE transactions_v12 (", 1
    )
    conn.execute(new_table)
    conn.execute("INSERT INTO transactions_v12 SELECT * FROM transactions")
    conn.execute("DROP TABLE transactions")
    conn.execute("ALTER TABLE transactions_v12 RENAME TO transactions")
    for index in indexes:
        conn.execute(index)
    if conn.execute("SELECT COUNT(*) FROM transactions").fetchone()[0] != count:
        raise sqlite3.DatabaseError("the payments were not all copied")


def _v13_cancelled_receipt_numbers(conn: sqlite3.Connection) -> None:
    # 17 Nov 2026 (spec 3.9, 3.14): an Add money the boss cancels is removed with its
    # receipt job, but its number is never given again that day (like Count numbers).
    conn.execute(
        """
        CREATE TABLE cancelled_receipt_numbers (
            job_date   TEXT    NOT NULL,
            job_number INTEGER NOT NULL,
            PRIMARY KEY (job_date, job_number)
        )
        """
    )


V14_REMOVED_REASON = "App upgrade: the phone web page is gone"
V14_PHONE_FIELDS = ("id", "name", "added", "token_hash", "app_key", "last_used")


def _v14_boss_ok_app_only(conn: sqlite3.Connection) -> None:
    # 18 Nov 2026 (spec 6.12, B5): the Boss OK app is the only phone way. A phone added on
    # the web page (it has no app key) is removed, with a change-log row of its own; the
    # others keep only what the app uses. The settings keep only the port; the shop
    # certificate authority goes, with its key and the laptop's certificate it made. The
    # laptop's own key stays (the app trusts it by its pin), and the app makes its
    # certificate again (pawnshop.phone.certs).
    def setting(key: str) -> str | None:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row[0] if row else None

    def put(key: str, value: str) -> None:
        conn.execute("UPDATE settings SET value = ? WHERE key = ?", (value, key))

    now = datetime.now().isoformat(sep=" ", timespec="seconds")
    saved = setting("phones")
    try:
        phones = json.loads(saved) if saved else []
    except ValueError:
        phones = None  # unreadable: left as it is (the app reads it as no phones)
    if phones:
        kept = []
        for phone in phones:
            if phone.get("app_key"):
                kept.append({key: phone.get(key) for key in V14_PHONE_FIELDS})
                continue
            conn.execute(
                "INSERT INTO audit_log (at, loan_id, what, old_value, new_value, reason)"
                " VALUES (?, NULL, 'phone', 'removed', ?, ?)",
                (now, json.dumps({"phone": phone.get("name", ""), "way": "web page"}, ensure_ascii=False),
                 V14_REMOVED_REASON),
            )
        put("phones", json.dumps(kept, ensure_ascii=False))
    settings = setting("phone_settings")
    if settings:
        try:
            port = json.loads(settings).get("port")
        except (ValueError, AttributeError):
            port = None
        put("phone_settings", json.dumps({"port": port} if isinstance(port, int) else {}))
    conn.execute("DELETE FROM settings WHERE key IN ('phone_ca', 'phone_ca_key', 'phone_laptop')")


def _v15_items_to_fetch(conn: sqlite3.Connection) -> None:
    # 19 Nov 2026 (spec 6.12): Boss OK's Items to fetch. A row for each redeemed item the
    # boss fetches, added with the redeem (while a phone is added); done by a phone, or not.
    conn.execute(
        """
        CREATE TABLE fetch_items (
            id             INTEGER PRIMARY KEY,
            transaction_id INTEGER NOT NULL UNIQUE REFERENCES transactions (id),
            business_date  TEXT    NOT NULL,
            came_out_at    TEXT    NOT NULL,
            done_at        TEXT,
            done_by        TEXT
        )
        """
    )
    conn.execute("CREATE INDEX idx_fetch_items_day ON fetch_items (business_date)")
    conn.execute("CREATE INDEX idx_fetch_items_not_done ON fetch_items (done_at) WHERE done_at IS NULL")


def _v16_items_while_counted(conn: sqlite3.Connection) -> None:
    # 19 Nov 2026 (spec 6.12, Boss OK 0.2.3): a Redeem sent to count is an item to fetch at
    # once ("counting", its count job, no payment yet); counted, the same row is "paid" (its
    # redeem); cancelled, "cancelled" (put it back). `buzz`: the order the phones are buzzed
    # in, the next number for a new item and for a cancelled count (not for paid). Made again
    # (SQLite can't drop NOT NULL); the rows so far are paid redeems, buzzed in their order.
    conn.execute(
        """
        CREATE TABLE fetch_items_v16 (
            id             INTEGER PRIMARY KEY,
            transaction_id INTEGER UNIQUE REFERENCES transactions (id),
            count_job_id   INTEGER UNIQUE REFERENCES count_jobs (id),
            business_date  TEXT    NOT NULL,
            came_out_at    TEXT    NOT NULL,
            state          TEXT    NOT NULL DEFAULT 'paid' CHECK (state IN ('counting', 'paid', 'cancelled')),
            paid_at        TEXT,
            cancelled_at   TEXT,
            buzz           INTEGER NOT NULL,
            done_at        TEXT,
            done_by        TEXT,
            CHECK (transaction_id IS NOT NULL OR count_job_id IS NOT NULL)
        )
        """
    )
    conn.execute(
        "INSERT INTO fetch_items_v16 (id, transaction_id, business_date, came_out_at, state, paid_at, buzz, done_at,"
        " done_by) SELECT id, transaction_id, business_date, came_out_at, 'paid', came_out_at, id, done_at, done_by"
        " FROM fetch_items"
    )
    conn.execute("DROP TABLE fetch_items")
    conn.execute("ALTER TABLE fetch_items_v16 RENAME TO fetch_items")
    conn.execute("CREATE INDEX idx_fetch_items_day ON fetch_items (business_date)")
    conn.execute("CREATE INDEX idx_fetch_items_not_done ON fetch_items (done_at) WHERE done_at IS NULL")
    conn.execute("CREATE UNIQUE INDEX idx_fetch_items_buzz ON fetch_items (buzz)")


def _v17_closing_summaries(conn: sqlite3.Connection) -> None:
    # 20 Nov 2026 (spec 6.12, Boss OK 0.2.4): the closing summary on the boss's phone. A row
    # for each summary made (at closing time, or as the app closed before it), with the
    # figures it said; and a row for each phone it was sent to (so it goes once to each).
    conn.execute(
        """
        CREATE TABLE closing_summaries (
            id            INTEGER PRIMARY KEY,
            business_date TEXT    NOT NULL,
            made_at       TEXT    NOT NULL,
            why           TEXT    NOT NULL CHECK (why IN ('closing_time', 'app_closing')),
            collected     INTEGER NOT NULL,
            items_out     INTEGER NOT NULL,
            with_boss     INTEGER NOT NULL,
            not_done      INTEGER NOT NULL,
            open_counts   INTEGER NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX idx_closing_summaries_day ON closing_summaries (business_date)")
    conn.execute(
        """
        CREATE TABLE closing_summary_phones (
            summary_id INTEGER NOT NULL REFERENCES closing_summaries (id),
            phone_id   TEXT    NOT NULL,
            phone      TEXT    NOT NULL,
            sent_at    TEXT    NOT NULL,
            PRIMARY KEY (summary_id, phone_id)
        )
        """
    )


def _v18_live_copy(conn: sqlite3.Connection) -> None:
    # 20 Nov 2026 (spec 6.12, Boss OK 0.3.0): the boss's phones keep a live, read-only copy of
    # the records. Every row written gets a running change number (copy_changes, by the
    # triggers install_copy_triggers makes after every upgrade); the phones fetch what is new.
    # copy_phones: how far each phone's copy is (for Admin), never copied itself.
    conn.execute(
        """
        CREATE TABLE copy_changes (
            seq    INTEGER PRIMARY KEY AUTOINCREMENT,
            tbl    TEXT    NOT NULL,
            row_id INTEGER NOT NULL,
            at     TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now', 'localtime'))
        )
        """
    )
    conn.execute("CREATE INDEX idx_copy_changes_at ON copy_changes (at)")
    conn.execute(
        """
        CREATE TABLE copy_phones (
            phone_id     TEXT    PRIMARY KEY,
            phone        TEXT    NOT NULL,
            change       INTEGER NOT NULL DEFAULT 0,
            caught_up_at TEXT,
            checked_at   TEXT,
            check_ok     INTEGER,
            full_at      TEXT
        )
        """
    )


def _v19_cancelled_payments(conn: sqlite3.Connection) -> None:
    # 24 Nov 2026 (spec 3.15): a redeem, renewal or partial payment taken today on the wrong
    # loan is cancelled with the boss's OK: kept, crossed out, with when and why; the loan is
    # as it was before (the payment keeps what it changed in `undo`).
    conn.execute("ALTER TABLE transactions ADD COLUMN cancelled_at TEXT")
    conn.execute("ALTER TABLE transactions ADD COLUMN cancel_reason TEXT")


def _v20_paper_payments(conn: sqlite3.Connection) -> None:
    # 25 Nov 2026 (Boss OK 0.3.0, stage 6): a payment taken on paper while the PC was off, entered
    # later: saved on its own day, marked with when it was entered, the boss's OK for that day (the
    # change-log row) and who gave it. No receipt job for a renewal (the boss wrote its line by hand),
    # no line on Items to fetch for a redeem (the item was given out that day).
    conn.execute("ALTER TABLE transactions ADD COLUMN paper_entered_at TEXT")
    conn.execute("ALTER TABLE transactions ADD COLUMN paper_ok INTEGER")
    conn.execute("ALTER TABLE transactions ADD COLUMN paper_ok_by TEXT")


def _v21_payment_notes(conn: sqlite3.Connection) -> None:
    # 11 Dec 2026: staff's short note on a payment, typed at the Counter (or with a paper payment).
    # A payment keeps it in transactions.note (there from version 1: a forfeit's reason); a payment
    # sent to be counted keeps it here until Counted ✓ saves the payment.
    if "note" not in {row[1] for row in conn.execute("PRAGMA table_info(count_jobs)")}:  # (a test's hand-made old copy)
        conn.execute("ALTER TABLE count_jobs ADD COLUMN note TEXT")


# MIGRATIONS[n] upgrades a database from version n to version n + 1.
# Only ever add new steps at the end; never change a step that has shipped.
MIGRATIONS: list[Callable[[sqlite3.Connection], None]] = [
    _v1_initial_schema,
    _v2_write_job_close_reason,
    _v3_transaction_snapshots,
    _v4_lost_receipt_cases,
    _v5_records_indexes_and_authorship,
    _v6_item_numbers_and_types,
    _v7_count_jobs_and_special_rate,
    _v8_item_code_order,
    _v9_special_rate_snapshot,
    _v10_lost_case_items_and_edits,
    _v11_past_year_oks,
    _v12_add_money,
    _v13_cancelled_receipt_numbers,
    _v14_boss_ok_app_only,
    _v15_items_to_fetch,
    _v16_items_while_counted,
    _v17_closing_summaries,
    _v18_live_copy,
    _v19_cancelled_payments,
    _v20_paper_payments,
    _v21_payment_notes,
]

SCHEMA_VERSION = len(MIGRATIONS)

# The boss's phones' live copy (spec 6.12, Boss OK 0.3.0). Settings that stay on this PC and
# are never copied: the secrets (the password, the phones' tokens, the laptop's key) and this
# computer's own (folders, screens, its app size, the copy's generation).
COPY_LEFT_OUT = (
    "password_hash", "password_salt", "phone_settings", "phones", "phone_laptop", "phone_laptop_key",
    "copy_generation", "copy_restored", "backup_folder", "export_folder", "last_backup_at", "last_backup_file",
    "boss_screen_on", "customer_screen_on", "customer_screen_open", "app_size", "words",
)
COPY_INTERNAL = ("copy_changes", "copy_phones")  # the copy's own bookkeeping: never copied
COPY_GENERATION = "copy_generation"  # a new one after an upgrade or a restore: the phones take a fresh full copy


def copy_tables(conn: sqlite3.Connection) -> list[str]:
    """The tables the phones copy: every one but SQLite's own and the copy's bookkeeping."""
    internal = ", ".join(f"'{name}'" for name in COPY_INTERNAL)
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        f" AND name NOT IN ({internal}) ORDER BY name"
    )
    return [row[0] for row in rows]


def has_live_copy(conn: sqlite3.Connection) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'copy_changes'"
    ).fetchone() is not None


def drop_copy_triggers(conn: sqlite3.Connection) -> None:
    for (name,) in conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'copy\\_%' ESCAPE '\\'"
    ).fetchall():
        conn.execute(f'DROP TRIGGER "{name}"')


def install_copy_triggers(conn: sqlite3.Connection) -> None:
    """Every table the phones copy gets a change number for each row written (inserted,
    changed or deleted), whatever wrote it: the Counter, Night entry, an Admin correction, a
    restore. Made again after every upgrade, so a table added later is never left out."""
    drop_copy_triggers(conn)
    left_out = ", ".join(f"'{key}'" for key in COPY_LEFT_OUT)
    for table in copy_tables(conn):
        when_new = f" WHEN NEW.key NOT IN ({left_out})" if table == "settings" else ""
        when_old = f" WHEN OLD.key NOT IN ({left_out})" if table == "settings" else ""
        conn.execute(
            f'CREATE TRIGGER "copy_{table}_insert" AFTER INSERT ON "{table}"{when_new} BEGIN'
            f" INSERT INTO copy_changes (tbl, row_id) VALUES ('{table}', NEW.rowid); END"
        )
        conn.execute(
            f'CREATE TRIGGER "copy_{table}_update" AFTER UPDATE ON "{table}"{when_new} BEGIN'
            f" INSERT INTO copy_changes (tbl, row_id) VALUES ('{table}', NEW.rowid);"
            f" INSERT INTO copy_changes (tbl, row_id) SELECT '{table}', OLD.rowid WHERE OLD.rowid <> NEW.rowid; END"
        )
        conn.execute(
            f'CREATE TRIGGER "copy_{table}_delete" AFTER DELETE ON "{table}"{when_old} BEGIN'
            f" INSERT INTO copy_changes (tbl, row_id) VALUES ('{table}', OLD.rowid); END"
        )


def copy_triggers_current(conn: sqlite3.Connection) -> bool:
    """The settings' triggers leave out every one of COPY_LEFT_OUT: false for a database whose
    triggers were made before a setting was added to it (Words, 11 Dec 2026)."""
    left_out = ", ".join(f"'{key}'" for key in COPY_LEFT_OUT)
    found = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'copy\\_settings\\_%' ESCAPE '\\'"
    ).fetchall()
    return all(left_out in sql for (sql,) in found)


def new_copy_generation(conn: sqlite3.Connection) -> None:
    """The records were upgraded or replaced: the phones' copies no longer follow these change
    numbers, so each takes a fresh full copy (and what Admin knew of them is forgotten)."""
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        (COPY_GENERATION, secrets.token_hex(8)),
    )
    conn.execute("DELETE FROM copy_phones")


def refresh_live_copy(conn: sqlite3.Connection) -> None:
    """After an upgrade or a restore: the triggers made again, and a new generation."""
    if not has_live_copy(conn):
        return
    with transaction(conn):
        install_copy_triggers(conn)
        new_copy_generation(conn)


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """All the statements inside are saved together, or not at all."""
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")


def schema_version(conn: sqlite3.Connection) -> int:
    has_settings = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'settings'"
    ).fetchone()
    if not has_settings:
        return 0
    row = conn.execute("SELECT value FROM settings WHERE key = 'schema_version'").fetchone()
    return int(row[0]) if row else 0


def migrate(conn: sqlite3.Connection, upto: int | None = None) -> None:
    """Bring the records up to this app's version (`upto`: only that far; a phone's copy of an
    older version is restored at its own version first, then brought up, Boss OK 0.3.0)."""
    version = schema_version(conn)
    if version > SCHEMA_VERSION:
        raise DatabaseTooNew(
            f"database is version {version}, this app only knows up to {SCHEMA_VERSION}"
        )
    upto = SCHEMA_VERSION if upto is None else upto
    if version >= upto:
        return
    upgraded = False
    drop_copy_triggers(conn)  # made again once the steps are done (a step may remake a table)
    # Links between tables are not enforced while a step changes the tables (a table
    # made again: SQLite's own way), only checked by the step; on again afterwards.
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        for step in range(version, upto):
            with transaction(conn):
                MIGRATIONS[step](conn)
                conn.execute(
                    "INSERT INTO settings (key, value) VALUES ('schema_version', ?)"
                    " ON CONFLICT (key) DO UPDATE SET value = excluded.value",
                    (str(step + 1),),
                )
            upgraded = True
    finally:
        conn.execute("PRAGMA foreign_keys = ON")
    if upgraded:
        refresh_live_copy(conn)  # the phones' copies: the triggers on every table, and a fresh start


def connect(path: Path, now: Callable[[], datetime] = datetime.now) -> sqlite3.Connection:
    """Open (or create) the database at `path` and bring it up to date. Before records
    from an older version are upgraded, a copy of them is saved in the backups folder
    (spec 8); if it can't be, they are not upgraded (NoCopyBeforeUpgrade)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    # isolation_level=None: no hidden transactions; we use transaction() instead.
    conn = sqlite3.connect(path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA recursive_triggers = ON")  # a REPLACE that deletes a row gets its change number too
    try:
        version = schema_version(conn)
        if 0 < version < SCHEMA_VERSION:
            from pawnshop import backup  # here: backup itself uses this module

            try:
                backup.before_upgrade_copy(conn, path, version, now())
            except (OSError, sqlite3.Error) as error:
                raise NoCopyBeforeUpgrade(f"no copy of {path} could be saved: {error}") from error
        migrate(conn)
        if has_live_copy(conn) and not copy_triggers_current(conn):
            # A setting about this computer added since the triggers were made: never copied.
            # The rows the phones have stay as they are, so no fresh copy is needed.
            with transaction(conn):
                install_copy_triggers(conn)
    except BaseException:
        conn.close()
        raise
    return conn
