# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The cases the PC's code and Boss OK's code must both pass (Boss OK 0.3.0, stage 2), kept
in tests/shared/ so the two can never disagree:

- section4.json: the test tables of PAWN_SHOP_SPEC.md section 4 (written by hand; a test
  checks them against the spec).
- calc_random.jsonl.gz: 10,000 loans, made up at random (always the same ones), with what
  the PC's calc.py works out for each: months owed, interest, totals, renew and partial
  payments, add money, the 1-year dates, and how the amounts are written.
- sync_start.copy.gz and sync_changes.json (stage 3): a full copy of the same shop taken part way
  through its day, the PC's own answers to "the changes after it" until the end (in small batches),
  and what the copy must then be (its change number, fingerprint, row counts and newest time).
- copy_case.copy.gz and copy_answers.json: a full copy (as a phone gets it) of a made-up shop
  with every kind of loan the phone shows, and the PC's own answers on it (Look up, Items to
  fetch, Today) on three days. The phone's code must give the same answers from the copy.

`scripts/make_shared_cases.py` writes them; tests/test_shared_cases.py checks the files are
what the PC's code gives now (so a change on the PC fails until they are made again, and the
phone's tests then run against the new ones).

No Qt here.
"""
from __future__ import annotations

import gzip
import json
import random
import tempfile
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

from pawnshop import calc, closing, db, live_copy
from pawnshop.calc import RateSettings
from pawnshop.phone.app_storage import RepoStorage
from pawnshop.repo import PHONES, ItemType, NewLoan, NewLostCase, Repo, Told, TxType

SHARED = Path(__file__).parent / "shared"
RANDOM_CASES = 10_000
SEED = 2026


def number(value: Decimal) -> str:
    """A Decimal as both sides write it: plain, no trailing zeros (27300, 17062.5, 1.5)."""
    text = format(value.normalize(), "f")
    return text


# ------------------------------------------------------------ 10,000 loans at random


def _random_day(rnd: random.Random) -> date:
    day = date(2024, 1, 1) + timedelta(days=rnd.randrange(5 * 365))
    if rnd.random() < 0.15:  # month ends, and 29 Feb, more often than by chance
        last = (date(day.year + (day.month == 12), day.month % 12 + 1, 1) - timedelta(days=1)).day
        day = day.replace(day=rnd.choice([last, min(last, 30), min(last, 29), 31 if last == 31 else last]))
    return day


def _owed(owed: calc.MonthsOwed) -> dict:
    return {"months": number(owed.months), "whole": owed.whole_months, "leftover": owed.leftover_days,
            "reason": owed.reason.value}


def random_calc_cases(n: int = RANDOM_CASES, seed: int = SEED) -> list[dict]:
    rnd = random.Random(seed)
    settings_choices = [RateSettings(), RateSettings(Decimal("4"), Decimal("3.5"), 1_500_000),
                        RateSettings(Decimal("2.5"), Decimal("3"), 2_500_000)]
    cases = []
    for _ in range(n):
        settings = rnd.choice(settings_choices)
        amount = rnd.choice([
            rnd.randrange(1, 5_000_000), rnd.randrange(1_000, 3_000_000, 1_000), settings.threshold,
            settings.threshold + 1, settings.threshold - 1, rnd.choice([150_000, 205_000, 215_000, 455_000, 2_400_000]),
        ])
        rate = rnd.choice([settings.rate_low, settings.rate_high, Decimal("2.75"), Decimal("1.25")])
        start = _random_day(rnd)
        today = start + timedelta(days=rnd.randrange(-60, 800))
        special = rnd.random() < 0.2
        case = {
            "settings": {"rate_low": number(settings.rate_low), "rate_high": number(settings.rate_high),
                         "threshold": settings.threshold},
            "amount": amount, "rate": number(rate), "start": start.isoformat(), "today": today.isoformat(),
            "special": special,
        }
        owed = calc.months_owed(start, today)
        redeem = calc.quote_redeem(amount, rate, start, today)
        expect = {
            "pick_rate": number(calc.pick_rate(amount, settings)),
            "loan_rate": number(calc.loan_rate(amount, settings, special)),
            "owed": _owed(owed),
            "exact": number(redeem.interest.exact),
            "interest": redeem.interest.collected,
            "difference": number(redeem.interest.difference),
            "direction": redeem.interest.direction.value,
            "redeem_total": redeem.total,
            "renew": [],
            "forfeit_date": calc.forfeit_date(start).isoformat(),
            "can_forfeit_from": calc.can_forfeit_from(start).isoformat(),
            "can_forfeit": calc.can_forfeit(start, today),
            "paid_ahead": calc.is_paid_ahead(start, today),
            "format_ks": calc.format_ks(amount),
            "format_exact": calc.format_ks(redeem.interest.exact),
            "format_rate": calc.format_rate(rate),
            "paper_line": calc.paper_line(start, amount),
            "add_months": calc.add_months(start, rnd.randrange(0, 30)).isoformat(),
        }
        case["months_to_add"] = (date.fromisoformat(expect["add_months"]).year - start.year) * 12 + (
            date.fromisoformat(expect["add_months"]).month - start.month)
        for option in calc.renew_options(owed):
            quote = calc.quote_renew(amount, rate, start, today, option.months)
            expect["renew"].append({"months": number(option.months), "all": option.is_all,
                                    "months_text": calc.format_months(option.months), "total": quote.total,
                                    "new_start": quote.new_start.isoformat(),
                                    "reason": quote.new_start_reason.value})
        if amount > 1:
            paid = rnd.randrange(1, amount)
            case["principal_paid"] = paid
            partial = calc.quote_partial(amount, rate, start, today, paid, settings, special)
            expect["partial"] = {"total": partial.total, "new_amount": partial.new_amount,
                                 "new_rate": number(partial.new_rate), "rate_changed": partial.rate_changed,
                                 "new_start": partial.new_start.isoformat(), "reason": partial.new_start_reason.value}
        added = rnd.randrange(1_000, 2_000_000, 1_000)
        case["added"] = added
        if not calc.is_paid_ahead(start, today):
            for pay_now in (True, False):
                money = calc.quote_add_money(amount, rate, start, today, added, pay_now, settings, special)
                expect["add_now" if pay_now else "add_later"] = {
                    "total": money.total, "new_amount": money.new_amount, "new_rate": number(money.new_rate),
                    "rate_changed": money.rate_changed, "new_start": money.new_start.isoformat()}
        case["expect"] = expect
        cases.append(case)
    return cases


def random_calc_lines(cases: list[dict]) -> bytes:
    return b"".join(json.dumps(case, ensure_ascii=False, sort_keys=True).encode() + b"\n" for case in cases)


# ------------------------------------------------------------ a made-up shop, and the PC's answers on it

DAY = date(2026, 10, 21)  # the copy's "today"; the answers are also asked the next day
GENERATION = "shared-cases"


def _loan(repo: Repo, day: date, code: str, name: str, amount: int, item_type: ItemType = ItemType.NORMAL,
          description: str = "Gold necklace, 1 kyattha"):
    [made] = repo.add_loans([NewLoan(day, code, name, f"No. {len(code) * 7}, Bogyoke Road", amount, description,
                                     item_type)])
    return made


def build_shop(path: Path, clock: list[datetime], marks: dict | None = None) -> Repo:
    """Every kind of loan the phone shows: active, with the boss, special rate, done, done with
    no receipt, forfeited, reported lost, counting, past its 1-year date, paid ahead, two on the
    same first line; Items to fetch in every state (and one from the day before, not done);
    every kind of payment; a go-live date; a closing summary, and money after it. `marks`
    gets "start": a full copy taken part way through (the sync case starts from it)."""
    conn = db.connect(path, now=lambda: clock[0])
    conn.execute("UPDATE settings SET value = ? WHERE key = ?", (GENERATION, db.COPY_GENERATION))
    repo = Repo(conn, now=lambda: clock[0])
    repo._put_setting(PHONES, json.dumps([{"id": "p1", "name": "Boss's Samsung", "app_key": "x"}]))  # items to fetch
    clock[0] = datetime(2025, 9, 1, 20, 0)
    old = _loan(repo, date(2025, 9, 1), "B-1", "U Kyaw Min", 300_000)
    past = _loan(repo, date(2025, 9, 15), "B-2", "ဒေါ်ခင်မာ", 800_000, ItemType.SMALL_BOX)
    repo.set_go_live_date(date(2025, 9, 1), today=date(2025, 9, 1), reason="Shared cases")
    clock[0] = datetime(2026, 9, 10, 20, 0)
    w1 = _loan(repo, date(2026, 9, 10), "W-1", "ဦးအောင်ကျော်", 455_000)
    w2 = _loan(repo, date(2026, 9, 10), "W-2", "Daw Hnin Wai", 455_000, ItemType.PACKAGE)  # the same first line
    w3 = _loan(repo, date(2026, 9, 11), "W-3", "Ko Min Thu", 2_400_000)
    w4 = _loan(repo, date(2026, 9, 12), "W-4", "Ma Thida", 215_000)
    w5 = _loan(repo, date(2026, 9, 12), "W-5", "U Soe Win", 300_000)
    w6 = _loan(repo, date(2026, 9, 13), "W-6", "Daw Aye Aye", 150_000)
    w7 = _loan(repo, date(2026, 9, 13), "W-7", "U Hla", 600_000)
    w8 = _loan(repo, date(2026, 9, 14), "W-8", "ဦးမြ", 1_500_000)
    w9 = _loan(repo, date(2026, 9, 14), "W-9", "Daw Mya", 205_000)
    w10 = _loan(repo, date(2026, 9, 10), "W-10", "U Tun", 455_000)  # 2 months owed: renewed both, paid ahead
    w11 = _loan(repo, date(2026, 9, 15), "W-11", "Daw Su", 320_000)
    w12 = _loan(repo, date(2026, 9, 16), "W-12", "U Thein", 900_000)
    w13 = _loan(repo, date(2026, 9, 17), "W-13", "Ma Ei", 1_000_000)
    w14 = _loan(repo, date(2026, 9, 18), "W-14", "ကိုဇော်", 250_000, ItemType.PACKAGE)
    w15 = _loan(repo, date(2026, 9, 19), "W-15", "Daw Nu", 350_000)  # redeemed on the wrong receipt, cancelled
    w16 = _loan(repo, date(2026, 9, 19), "W-16", "Daw Nu", 400_000)  # renewed on the wrong receipt, cancelled
    w17 = _loan(repo, date(2026, 9, 19), "W-17", "U Kyaw", 300_000)  # redeemed on paper the day before (stage 6)
    clock[0] = datetime(2026, 10, 1, 9, 0)
    repo.set_special_rate(w3.id, True, "The boss's customer")
    # The day before: a redeem whose item is not fetched yet
    yesterday = DAY - timedelta(days=1)
    clock[0] = datetime.combine(yesterday, time(16, 30))
    repo.redeem(w12.id, today=yesterday, expected_total=repo.quote_redeem(repo.get_loan(w12.id), yesterday).total)
    if marks is not None:
        marks["start"] = live_copy.full_copy(conn)
    # Today
    clock[0] = datetime.combine(DAY, time(9, 15))
    repo.redeem(w1.id, today=DAY, expected_total=repo.quote_redeem(repo.get_loan(w1.id), DAY).total)
    [first] = [i for i in repo.fetch_items(DAY) if i.item_code == "W-1"]
    clock[0] = datetime.combine(DAY, time(9, 40))
    repo.set_fetch_done(first.id, True, "Boss's Samsung")
    clock[0] = datetime.combine(DAY, time(10, 5))
    renew = repo.quote_renew(repo.get_loan(w4.id), DAY, 1)
    repo.renew(w4.id, today=DAY, months_paid=1, expected_total=renew.total)  # the receipt goes to the boss
    partial = repo.quote_partial(repo.get_loan(w5.id), DAY, 100_000)
    repo.partial_payment(w5.id, today=DAY, principal_paid=100_000, expected_total=partial.total)
    clock[0] = datetime.combine(DAY, time(10, 30))
    added = repo.quote_add_money(repo.get_loan(w9.id), DAY, 50_000, True)
    repo.add_money(w9.id, today=DAY, added=50_000, pay_now=True, expected_total=added.total)
    clock[0] = datetime.combine(DAY, time(11, 0))
    renew_all = repo.quote_renew(repo.get_loan(w10.id), DAY, 2)
    repo.renew(w10.id, today=DAY, months_paid=2, expected_total=renew_all.total)  # paid ahead to 10 Nov
    for job in repo.open_write_jobs():
        if job.loan_id == w10.id:
            repo.give_back(job.id)
    clock[0] = datetime.combine(DAY, time(11, 20))
    counting = repo.send_to_count(w8.id, TxType.REDEEM, today=DAY,
                                  expected_total=repo.quote_redeem(repo.get_loan(w8.id), DAY).total)
    cancelled = repo.send_to_count(w11.id, TxType.REDEEM, today=DAY,
                                   expected_total=repo.quote_redeem(repo.get_loan(w11.id), DAY).total)
    counted = repo.send_to_count(w13.id, TxType.REDEEM, today=DAY,
                                 expected_total=repo.quote_redeem(repo.get_loan(w13.id), DAY).total)
    clock[0] = datetime.combine(DAY, time(11, 35))
    repo.cancel_count_job(cancelled.id)
    repo.count_job_counted(counted.id)
    clock[0] = datetime.combine(DAY, time(12, 0))
    lost = repo.open_lost_case(NewLostCase("Daw Aye Aye", "Pyay Road", None, Told(original_amount=150_000),
                                           DAY + timedelta(days=7), w6.id, None), today=DAY)
    gone = repo.open_lost_case(NewLostCase("U Hla", "Pyay Road", None, Told(original_amount=600_000),
                                           DAY + timedelta(days=7), w7.id, None), today=DAY)
    clock[0] = datetime.combine(DAY, time(12, 30))
    repo.redeem_without_receipt(gone.id, today=DAY, proof_checked=True,
                                expected_total=repo.quote_redeem(repo.get_loan(w7.id), DAY).total)
    clock[0] = datetime.combine(DAY, time(13, 0))
    repo.forfeit_loans([old.id], today=DAY)
    # Spec 3.15: a redeem and a renewal taken on the wrong loan, cancelled with the boss's OK: in no total
    clock[0] = datetime.combine(DAY, time(13, 10))
    wrong = repo.redeem(w15.id, today=DAY, expected_total=repo.quote_redeem(repo.get_loan(w15.id), DAY).total)
    renewed = repo.renew(w16.id, today=DAY, months_paid=1,
                         expected_total=repo.quote_renew(repo.get_loan(w16.id), DAY, 1).total)
    clock[0] = datetime.combine(DAY, time(13, 15))
    repo.cancel_payment(wrong.transaction.id, today=DAY, reason="Wrong receipt: she wanted W-16")
    repo.cancel_payment(renewed.transaction.id, today=DAY, reason="Wrong receipt")
    # Stage 6: a redeem taken on paper the day before (the PC was off), entered today with the boss's OK
    clock[0] = datetime.combine(DAY, time(13, 20))
    ok = repo.allow_paper_day(yesterday, today=DAY, by="the password on the PC")
    repo.paper_payment(w17.id, TxType.REDEEM, day=yesterday, today=DAY, ok=ok,
                       written_total=repo.quote_redeem(repo.get_loan(w17.id), yesterday).total)
    assert lost.id and past.id and w2.id
    # The closing summary at 6:00 PM, then money after it
    clock[0] = datetime.combine(DAY, time(18, 0))
    made = closing.make_if_due(repo, clock[0], DAY)
    assert made is not None
    clock[0] = datetime.combine(DAY, time(18, 20))
    repo.redeem(w2.id, today=DAY, expected_total=repo.quote_redeem(repo.get_loan(w2.id), DAY).total)
    # The next day: a redeem, then the PC app closed early (the summary goes as it closes)
    after = DAY + timedelta(days=1)
    clock[0] = datetime.combine(after, time(14, 10))
    repo.redeem(w14.id, today=after, expected_total=repo.quote_redeem(repo.get_loan(w14.id), after).total)
    clock[0] = datetime.combine(after, time(15, 0))
    assert closing.make_if_due(repo, clock[0], after, app_closing=True) is not None
    return repo


LOOKUPS = ["W-1", "w1", "w 1", "W-01", "1", "၁", "၁၃", "W-13", "B-1", "b2", "W-3", "W-4", "W-5", "W-6", "W-7", "W-8",
           "W-9", "W-10", "W-11", "W-12", "W-14", "W-15", "W-16", "W-17", "W-999", "X-1", "", "  ", "abc"]
FINDS = [("2026-09-10", 455_000), ("2026-09-10", None), ("2026-09-12", 300_000), ("2026-09-12", 999_000),
         ("2026-09-20", None), ("2026-09-20", 455_000), ("2025-08-01", 300_000), ("2025-08-01", None),
         ("2025-09-15", 800_000)]


SYNC_BATCH = 25  # changes in each of the sync case's answers (small: several batches)


def copy_case() -> tuple[bytes, dict]:
    made = cases()
    return made["copy"], made["answers"]


def cases() -> dict:
    """The made-up shop: its full copy a phone would get and the PC's answers on it, and the sync
    case (a copy from part way through, the PC's changes after it, and what it must come to)."""
    with tempfile.TemporaryDirectory(prefix="pawnshop-shared-") as folder:
        path = Path(folder) / "shop.db"
        clock = [datetime(2025, 9, 1, 9, 0)]
        marks: dict = {}
        repo = build_shop(path, clock, marks)
        full = live_copy.full_copy(repo.conn)
        start, batches, after = marks["start"], [], marks["start"].change
        while True:
            answer = live_copy.changes(repo.conn, after, GENERATION, SYNC_BATCH)
            batches.append(answer)
            after = answer["to"]
            if after == answer["latest"]:
                break
        final = {"change": full.change, "fingerprint": full.fingerprint, "rows": full.rows,
                 "counts": live_copy.counts(repo.conn), "newest": live_copy.newest(repo.conn)}
        storage = RepoStorage(path, now=lambda: clock[0])
        cases: list[dict] = []
        try:
            for day, at in ((DAY, time(18, 45)), (DAY + timedelta(days=1), time(16, 0)), (DAY + timedelta(days=2), time(9, 0))):
                clock[0] = datetime.combine(day, at)
                now = clock[0].isoformat(sep=" ")
                for typed in LOOKUPS:
                    cases.append({"call": "lookup", "now": now, "typed": typed, "answer": storage.lookup(typed)})
                for found_day, amount in FINDS:
                    answer = storage.find(date.fromisoformat(found_day), amount)
                    cases.append({"call": "find", "now": now, "date": found_day, "amount": amount, "answer": answer})
                for loan_id in [*range(1, 18), 999]:
                    cases.append({"call": "loan", "now": now, "id": loan_id, "answer": storage.loan(loan_id)})
                cases.append({"call": "items", "now": now, "answer": storage.fetch_list()})
                for item_id in [*range(1, 9), 999]:
                    cases.append({"call": "item", "now": now, "id": item_id, "answer": storage.fetch_detail(item_id)})
                cases.append({"call": "today", "now": now, "answer": storage.today_page()})
        finally:
            storage.close()
            repo.conn.close()
    answers = {"generation": GENERATION, "change": full.change, "fingerprint": full.fingerprint,
               "newest": final["newest"], "rules": live_copy.RULES, "cases": cases}
    return {"copy": full.body, "answers": answers, "sync_start": start.body,
            "sync": {"start_change": start.change, "batches": batches, "final": final}}


def copy_lines(body: bytes) -> list[bytes]:
    return gzip.decompress(body).split(b"\n")


def write_all(folder: Path = SHARED) -> None:
    """scripts/make_shared_cases.py: every generated file, again."""
    folder.mkdir(parents=True, exist_ok=True)
    with gzip.GzipFile(folder / "calc_random.jsonl.gz", "wb", mtime=0) as out:
        out.write(random_calc_lines(random_calc_cases()))
    made = cases()
    (folder / "copy_case.copy.gz").write_bytes(made["copy"])
    (folder / "copy_answers.json").write_text(json.dumps(made["answers"], ensure_ascii=False, indent=1) + "\n",
                                              encoding="utf-8")
    (folder / "sync_start.copy.gz").write_bytes(made["sync_start"])
    (folder / "sync_changes.json").write_text(json.dumps(made["sync"], ensure_ascii=False) + "\n", encoding="utf-8")
