# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The app keeps the boss's phones in its own database (spec 6.12): the settings, the
phones and the laptop's key and certificate in the settings table, so every backup
carries them, and what happens in the change log.

On a connection of its own: the phone link answers in threads of its own, and
the app's main connection is only for the main thread. SQLite lets both write, one at a
time (each waits up to 10 seconds for the other).
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from collections.abc import Callable
from datetime import date, datetime, timedelta
from pathlib import Path

from pawnshop import calc, closing, live_copy, security
from pawnshop.repo import (
    FETCH_CANCELLED, FETCH_PAID, PHONE_PEMS, PHONE_SETTINGS, PHONES, SUMMARY_APP_CLOSING, FetchItem, Loan, NotFound, Repo,
    Status,
)
from pawnshop.ui import strings as s

# Signin's events as the change log names them; None: not a row of its own (the request
# itself is logged once it ends; a new password is logged as the password change).
EVENTS: dict[str, str | None] = {
    "request": None,
    "approved": "approved",
    "refused": "refused",
    "expired": "expired",
    "cancelled": "cancelled",
    "approve refused": "check_failed",
    "wrong password": "wrong_password",
    "password refused: waiting": "waiting",
    "add a phone: QR shown": None,
    "add a phone: refused": "add_failed",
    "phone added": "added",
    "phone removed": "removed",
    "phone kind": "kind",
    "restore code new": "restore_code_new",  # 24 Nov 2026: never the code itself
    "restore code set": "restore_code_set",
    "restore code not taken": "restore_code_lost",
    "restore code wrong": "restore_code_wrong",
    "password changed": None,
    "port": "port",
}


class RepoStorage:
    def __init__(self, db_path: Path, now: Callable[[], datetime] = datetime.now,
                 password_reason: Callable[[str], str] = lambda phone: f"Changed on the phone {phone}"):
        """`password_reason`: the change log's reason for a password changed on a phone."""
        self.conn = sqlite3.connect(db_path, isolation_level=None, check_same_thread=False, timeout=10)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA recursive_triggers = ON")  # as db.connect: every row written is numbered
        self.repo = Repo(self.conn, now=now)
        self.password_reason = password_reason
        self.lock = threading.RLock()
        self._fingerprint: tuple[str, int, tuple[str, int]] | None = None  # (generation, change, its fingerprint)

    def close(self) -> None:
        with self.lock:
            self.conn.close()

    def _json(self, key: str, default: object) -> object:
        with self.lock:
            text = self.repo.phone_value(key)
        return json.loads(text) if text else default

    def _put(self, key: str, value: str) -> None:
        with self.lock:
            self.repo.put_phone_value(key, value)

    # ------------------------------------------------------------ Signin's Storage

    def load_settings(self) -> dict | None:
        return self._json(PHONE_SETTINGS, None)

    def save_settings(self, data: dict) -> None:
        self._put(PHONE_SETTINGS, json.dumps(data, ensure_ascii=False))

    def load_phones(self) -> list[dict]:
        return self._json(PHONES, [])

    def save_phones(self, phones: list[dict]) -> None:
        self._put(PHONES, json.dumps(phones, ensure_ascii=False))

    def has_password(self) -> bool:
        with self.lock:
            return self.repo.password() is not None

    def check_password(self, password: str) -> bool:
        with self.lock:
            stored = self.repo.password()
        return stored is not None and security.check_password(password, *stored)

    def set_password(self, password: str, by: str = "") -> None:
        """Changed in the Boss OK app (the app's own rules were checked first)."""
        with self.lock:
            self.repo.set_password(*security.hash_password(password), self.password_reason(by))

    def log(self, event: str, details: dict) -> None:
        name = EVENTS.get(event, event)
        if name is None:
            return
        details = {key: value for key, value in details.items() if value not in (None, "")}
        loan_id = details.pop("loan_id", None)
        details.pop("request", None)  # a random id: nothing to people
        with self.lock:
            self.repo.log_phone(name, details, loan_id)

    def recent(self, limit: int) -> list[dict]:
        """The boss's recent OKs from the change log, newest first (the app shows them)."""
        with self.lock:
            entries = self.repo.audit_entries(boss_oks_only=True, limit=limit)
        found = []
        for entry in entries:
            try:
                details = json.loads(entry.new_value or "{}")
            except ValueError:
                details = {}
            found.append({"at": entry.at, "status": entry.old_value, "action": details.get("action", ""),
                          "phone": details.get("phone", ""), "how": details.get("how", "")})
        return found

    # ------------------------------------------------------------ Items to fetch and Look up (spec 6.12)

    def _today(self):
        return self.repo.now().date()

    @staticmethod
    def _line(item: FetchItem) -> dict:
        # type_key: the tag's colour (0.2.1); state: counting, paid or cancelled (0.2.3)
        return {"id": item.id, "code": item.item_code, "type": s.ENGLISH.ITEM_TYPE_NAMES[item.item_type],
                "type_key": item.item_type.value, "state": item.state}

    @staticmethod
    def _state_at(item: FetchItem) -> str:
        """When it got to its state: sent to count, paid or cancelled."""
        if item.state == FETCH_CANCELLED and item.cancelled_at:
            return item.cancelled_at
        if item.state == FETCH_PAID and item.paid_at:
            return item.paid_at
        return item.came_out_at

    def fetch_list(self) -> dict:
        """What the phone's Items page shows: today's, and earlier ones not done yet first.
        `time`: when it got to its state (0.2.3)."""
        today = self._today()
        with self.lock:
            items, latest = self.repo.fetch_items(today), self.repo.latest_fetch_buzz()
        return {
            "today": s.today_header(today),
            "latest": latest,
            "items": [
                {**self._line(item), "done": item.done, "earlier": item.business_date < today,
                 "day": calc.format_date(item.business_date),
                 "time": s.clock_time(datetime.fromisoformat(self._state_at(item)))}
                for item in items
            ],
        }

    def fetch_detail(self, item_id: int) -> dict | None:
        with self.lock:
            try:
                item = self.repo.fetch_item(item_id)
            except NotFound:
                return None
        return {
            **self._line(item),
            "description": item.description,
            "name": item.customer_name,
            "address": item.address,
            "paid": calc.format_ks(item.total_paid),
            "loan": calc.format_ks(item.principal_paid),
            "interest": calc.format_ks(item.interest),
            "came_out": s.log_time(item.came_out_at),
            "done": item.done,
            "done_by": item.done_by or "",
            "done_at": s.log_time(item.done_at) if item.done_at else "",
            # 0.2.3: its state and when ("came_out": sent to count, for one that was)
            "count": item.count_number or 0,
            "paid_at": s.log_time(item.paid_at) if item.paid_at else "",
            "cancelled_at": s.log_time(item.cancelled_at) if item.cancelled_at else "",
        }

    def set_fetch_done(self, item_id: int, done: bool, phone: str) -> dict | None:
        with self.lock:
            try:
                self.repo.set_fetch_done(item_id, done, phone)
            except NotFound:
                return None
        return self.fetch_detail(item_id)

    def latest_fetch(self) -> int:
        """The newest buzz (a new item, or a count cancelled): where the phone's buzz starts."""
        with self.lock:
            return self.repo.latest_fetch_buzz()

    def fetch_after(self, buzz: int) -> list[dict]:
        with self.lock:
            return [self._line(item) for item in self.repo.fetch_items_after(buzz)][-5:]

    def lookup(self, typed: str) -> dict:
        """A loan by its item number (21 alone: this year's letter), as the Counter shows
        it, with today's total to redeem. Nothing is saved."""
        today = self._today()
        with self.lock:
            code = self._wanted_code(typed, today.year)
            loan = self.repo.loan_by_item_code(typed) or self.repo.loan_by_item_code(code)
            if loan is None:
                return {"found": False, "code": code}
            with_boss = bool(self.repo.open_jobs_for_loan(loan.id))
            quote = self.repo.quote_redeem(loan, today) if loan.status is Status.ACTIVE else None
        return {"found": True, **self._loan_facts(loan, with_boss, quote, today)}

    def find(self, day: date, amount: int | None) -> dict:
        """Boss OK 0.2.3: the loans of a receipt's first line, as the Counter's search finds
        them (the date and the amount; the date alone: every loan from that day), in the order
        entered, each as a short line as the Counter's Pick the customer: the item number and
        type, the customer, the first line's amount and the status as a tag. Nothing is saved."""
        with self.lock:
            loans = self.repo.find_loans(day, amount)
            go_live = self.repo.go_live_date()
        found = {"date": calc.format_date(day), "amount": calc.format_ks(amount) if amount else "",
                 "matches": s.matches(len(loans), day, amount) if loans else "", "problem": "", "hint": "",
                 "loans": [self._found_line(loan) for loan in loans]}
        if not loans:
            if go_live and day < go_live:  # an old loan, still in the paper book (spec 10.6)
                found["problem"] = s.BEFORE_GO_LIVE_COUNTER.format(date=calc.format_date(go_live))
            elif amount is None:
                found.update(problem=s.NO_MATCH_DAY.format(date=calc.format_date(day)), hint=s.NO_MATCH_DAY_CHECK)
            else:
                found.update(problem=s.NO_MATCH.format(date=calc.format_date(day), amount=calc.format_ks(amount)),
                             hint=s.NO_MATCH_CHECK)
        return found

    def loan(self, loan_id: int) -> dict:
        """One loan found by its first line (its id from `find`), as `lookup` shows it."""
        today = self._today()
        with self.lock:
            try:
                loan = self.repo.get_loan(loan_id)
            except NotFound:
                return {"found": False, "code": ""}
            quote = self.repo.quote_redeem(loan, today) if loan.status is Status.ACTIVE else None
        return {"found": True, **self._loan_facts(loan, loan.has_open_job, quote, today)}

    @staticmethod
    def _tag(loan: Loan, with_boss: bool) -> tuple[str, str]:
        """The loan's status as one short tag, as the Counter's first chip: (its colour's key, its words)."""
        if loan.reported_lost:
            return "lost", s.TAG_REPORTED_LOST
        if loan.status is Status.DONE:
            return "done", s.CHIP_DONE_NO_RECEIPT if loan.redeemed_without_receipt else s.CHIP_DONE
        if loan.status is Status.FORFEITED:
            return "forfeited", s.ENGLISH.CHIP_FORFEITED
        if loan.count_number is not None:
            return "counting", s.TAG_COUNTING
        if with_boss:
            return "with_boss", s.CHIP_WITH_BOSS
        return "active", s.CHIP_ACTIVE

    def _found_line(self, loan: Loan) -> dict:
        key, tag = self._tag(loan, loan.has_open_job)
        return {"id": loan.id, "code": loan.item_code, "type": s.ENGLISH.ITEM_TYPE_NAMES[loan.item_type],
                "type_key": loan.item_type.value, "name": loan.customer_name,
                "amount": calc.format_ks(loan.original_amount), "tag": tag, "tag_key": key}

    def _wanted_code(self, typed: str, year: int) -> str:
        """W-21, w21 or w 21 → W-21; 21 → this year's letter and 21."""
        raw = re.sub(r"\s+", "", typed).upper()
        if raw.isdigit():
            letter = self.repo.year_letter(year)
            return f"{letter}-{int(raw)}" if letter else raw
        match = re.fullmatch(r"([A-Z]+)-?(\d+)", raw)
        return f"{match.group(1)}-{int(match.group(2))}" if match else raw

    @classmethod
    def _loan_facts(cls, loan: Loan, with_boss: bool, quote, today) -> dict:
        notes = []
        if with_boss:
            notes.append(s.CHIP_WITH_BOSS)
        if loan.count_number is not None:
            notes.append(s.CHIP_WAITING_COUNT.format(n=loan.count_number))
        if loan.reported_lost:
            notes.append(s.ENGLISH.CHIP_REPORTED_LOST.format(number=loan.lost_case_number))
        if loan.redeemed_without_receipt:
            notes.append(s.CHIP_DONE_NO_RECEIPT)
        past_year = loan.status is Status.ACTIVE and calc.can_forfeit(loan.forfeit_from_date, today)
        if past_year:
            notes.append(s.PAST_YEAR_NEXT)
        # 0.2.3: the status as one tag, and only what it leaves out as notes (`notes`: as before, for an older app)
        tag_key, tag = cls._tag(loan, with_boss)
        extra = []
        if with_boss and tag_key != "with_boss":
            extra.append(s.CHIP_WITH_BOSS)
        if loan.count_number is not None:
            extra.append(s.CHIP_WAITING_COUNT.format(n=loan.count_number))
        if loan.reported_lost:
            extra.append(s.LOST_CASE_NOTE.format(number=loan.lost_case_number))
        if past_year:
            extra.append(s.PAST_YEAR_NEXT)
        rate = calc.format_rate(loan.current_rate)
        facts = {
            "id": loan.id,
            "tag": tag,
            "tag_key": tag_key,
            "extra": extra,
            "type_key": loan.item_type.value,
            "code": loan.item_code,
            "type": s.ENGLISH.ITEM_TYPE_NAMES[loan.item_type],
            "name": loan.customer_name,
            "address": loan.address,
            "description": loan.description,
            "pawn_date": calc.format_date(loan.pawn_date),
            "original": calc.format_ks(loan.original_amount),
            "amount": calc.format_ks(loan.current_amount),
            "rate": s.CHIP_SPECIAL.format(rate=rate) if loan.special_rate else rate,
            "status": s.ENGLISH.STATUS_NAMES[loan.status],
            "active": loan.status is Status.ACTIVE,
            "notes": notes,
            "forfeit": calc.format_date(loan.forfeit_date),
            "closed": calc.format_date(loan.done_date) if loan.done_date else "",
        }
        if quote is not None:
            facts.update(total=calc.format_ks(quote.total), interest=calc.format_ks(quote.interest.collected),
                         months=s.months_text(quote.owed.months))
        return facts

    # ------------------------------------------------------------ the closing summary (0.2.4)

    def latest_summary_id(self) -> int:
        """Today's newest closing summary's id, 0 if none (the buzz looks at it often)."""
        with self.lock:
            row = self.repo.conn.execute(
                "SELECT COALESCE(MAX(id), 0) FROM closing_summaries WHERE business_date = ?",
                (self._today().isoformat(),),
            ).fetchone()
        return row[0]

    def latest_summary(self) -> dict | None:
        """Today's newest closing summary, as the buzz shows it (None: none made today):
        {id, line, warning}. Only today's: one from an earlier day is never sent."""
        with self.lock:
            summary = self.repo.latest_closing_summary(self._today())
        if summary is None:
            return None
        made = datetime.fromisoformat(summary.made_at)
        opening, _ = self.shop_hours()
        ends = datetime.combine(made.date(), opening)  # 27 Nov 2026: the next opening time after it was made
        if ends <= made:
            ends += timedelta(days=1)
        return {"id": summary.id, "line": s.closing_line(summary.figures), "warning": s.closing_warning(summary.figures),
                "time": s.clock_time(made), "expires": ends.isoformat(sep=" ", timespec="seconds")}

    def summary_got(self, summary_id: int, phone_id: str, phone: str, at: str | None = None) -> bool:
        """A phone has today's summary `summary_id` (it said so; or, as the app closes, it was
        sent it): logged once for each phone. One from another day, or unknown: nothing."""
        with self.lock:
            try:
                summary = self.repo.closing_summary(summary_id)
            except NotFound:
                return False
            if summary.business_date != self._today():
                return False
            return self.repo.closing_summary_sent(summary_id, phone_id, phone, at)

    def today_page(self) -> dict:
        """Boss OK's Today page, live: today's figures now (Total collected as Reports works
        it out), and the closing summary: when it goes, or when it was sent, and whether the
        money changed after it. Read-only."""
        today = self._today()
        with self.lock:
            now = closing.figures(self.repo, today)
            latest = self.repo.latest_closing_summary(today)
            at = s.clock_time(datetime.combine(today, self.repo.closing_time()))
        page = {
            "today": s.today_header(today),
            "collected": calc.format_ks(now.collected),
            "nothing": now.collected == 0,
            "items_out": now.items_out,
            "with_boss": now.with_boss,
            "not_done": now.not_done,
            "open_counts": now.open_counts,
            "line": s.closing_line(now),
            "warning": s.closing_warning(now),
            "closing_time": at,
            "sent": latest is not None,
            "summary": s.TODAY_SUMMARY_GOES.format(time=at),
            "changed": "",
            "said": "",
        }
        if latest is not None:
            made = s.clock_time(datetime.fromisoformat(latest.made_at))
            early = latest.why == SUMMARY_APP_CLOSING
            page["summary"] = (s.TODAY_SUMMARY_SENT_EARLY if early else s.TODAY_SUMMARY_SENT).format(time=made)
            if closing.changed(latest, now):
                page["changed"] = s.TODAY_CHANGED.format(time=made)
                page["said"] = s.summary_said(latest.figures)
        return page

    # ------------------------------------------------------------ the phones' live copy (Boss OK 0.3.0)

    def last_usb_backup(self) -> str | None:
        """When Admin → Backup → Back up now last saved a copy (the USB backup the boss takes home)."""
        with self.lock:
            return self.repo.get_setting("last_backup_at")

    def phone_copies(self) -> dict:
        """Each phone's copy, as Admin shows it (the shop's backup phone's)."""
        with self.lock:
            return self.repo.phone_copies()

    def shop_hours(self) -> tuple:
        """The shop's opening and closing times (Admin)."""
        with self.lock:
            return self.repo.opening_time(), self.repo.closing_time()

    def copy_latest(self) -> tuple[str, int]:
        """(the generation, the newest change number): the buzz looks at it often."""
        with self.lock:
            return live_copy.generation(self.conn), live_copy.latest_change(self.conn)

    def copy_changes(self, after: int, generation: str, limit: int = live_copy.BATCH) -> dict:
        with self.lock:
            return live_copy.changes(self.conn, after, generation, limit)

    def copy_full(self, note: str = "") -> live_copy.Full:
        with self.lock:
            return live_copy.full_copy(self.conn, note)

    def copy_compare(self, generation: str, change: int, newest: str) -> live_copy.Newer | None:
        with self.lock:
            return live_copy.compare(self.conn, generation, change, newest)

    def copy_phone_newer(self, phone: str, newer: live_copy.Newer) -> None:
        with self.lock:
            self.repo.copy_phone_newer(phone, {
                "phone_change": newer.phone_change, "pc_change": newer.pc_change, "phone_newest": newer.phone_newest,
                "pc_newest": newer.pc_newest, "comparable": newer.comparable})

    def copy_phone_forget(self, phone_id: str) -> None:
        with self.lock:
            self.repo.copy_phone_forget(phone_id)

    def copy_phone_deleted(self, phone: str, on: str, reason: str) -> None:
        with self.lock:
            self.repo.copy_phone_deleted(phone, on, reason)

    def copy_fingerprint(self) -> tuple[str, int, str, int]:
        """(the generation, the change number, the fingerprint, how many rows) of the records
        now, worked out once for each change number (two phones checking the same night ask once)."""
        with self.lock:
            shot = live_copy.snapshot(self.conn)
        try:
            key = (live_copy.generation(shot), live_copy.latest_change(shot))
            if self._fingerprint is None or self._fingerprint[:2] != key:
                self._fingerprint = (*key, live_copy.fingerprint(shot))
            mark, rows = self._fingerprint[2]
            return key[0], key[1], mark, rows
        finally:
            shot.close()

    def copy_phone_at(self, phone_id: str, phone: str, change: int) -> None:
        with self.lock:
            self.repo.copy_phone_at(phone_id, phone, change, live_copy.latest_change(self.conn))

    def copy_phone_checked(self, phone_id: str, phone: str, change: int, agreed: bool) -> None:
        with self.lock:
            self.repo.copy_phone_checked(phone_id, phone, change, agreed)

    def copy_phone_full(self, phone_id: str, phone: str, change: int, reason: str) -> None:
        with self.lock:
            self.repo.copy_phone_full(phone_id, phone, change, reason)

    def copy_prune(self) -> int:
        with self.lock:
            return live_copy.prune(self.conn)

    # ------------------------------------------------------------ the laptop's key and certificate (certs.ensure)

    def load_pem(self, key: str) -> str | None:
        with self.lock:
            return self.repo.phone_value(PHONE_PEMS[key])

    def save_pem(self, key: str, text: str) -> None:
        self._put(PHONE_PEMS[key], text)
