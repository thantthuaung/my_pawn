# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Create a sample database with realistic test loans (spec section 8).

It only ever writes to the separate sample database, never to the real one:
- it refuses the real database's path, and
- it refuses any existing file that is not already a sample database.

Run from the project folder:
    Mac:     venv/bin/python scripts/seed_sample_data.py
    Windows: venv\\Scripts\\python scripts\\seed_sample_data.py

The sample's password for Night entry, Reports, Admin and History is 1234.

It is made for the boss's demo (DEMO.md): Burmese customers, receipts waiting for the
boss, no phones, and nothing in the change log yet. Make it again on the morning of the
demo, so that "today" in it is the demo's day; it prints the date and the amounts the
demo searches for.
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path

# Lets "python scripts/seed_sample_data.py" find the pawnshop package.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pawnshop import calc, db, paths, security  # noqa: E402
from pawnshop.repo import (  # noqa: E402
    SAMPLE_MARKER,
    SHOP_NAME,
    ItemType,
    NewLoan,
    NewLostCase,
    Repo,
    Told,
)


SAMPLE_PASSWORD = "1234"
SAMPLE_SHOP = "Sample Pawn Shop"  # About: "Licensed to"
SPARE_LETTERS = "XYCDEFGHJKLMNPQRSTUVA"  # for years after the three a new database already has


class UnsafeTarget(Exception):
    pass


def is_sample_database(path: Path) -> bool:
    try:
        conn = sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)
        try:
            row = conn.execute(
                "SELECT value FROM settings WHERE key = ?", (SAMPLE_MARKER,)
            ).fetchone()
        finally:
            conn.close()
    except sqlite3.Error:
        return False
    return row is not None and row[0] == "1"


def _same_file(a: Path, b: Path) -> bool:
    if a.exists() and b.exists():
        return a.samefile(b)
    # Mac and Windows ignore upper/lower case in file names, so compare without it.
    return str(a.resolve()).casefold() == str(b.resolve()).casefold()


def check_target(target: Path, real_db: Path) -> None:
    """Raise UnsafeTarget unless it is safe to (re)create `target` with sample data."""
    if _same_file(target, real_db):
        raise UnsafeTarget(f"Refusing to put sample data in the real database: {target}")
    if target.exists() and not is_sample_database(target):
        raise UnsafeTarget(f"Refusing to touch {target}: it is not a sample database.")


# For the boss's demo (DEMO.md): the loans it uses, all pawned on the same day one month
# before the day the sample is made, each with its own amount, so the Counter finds each
# by that date and its amount.
DEMO = {
    "renew": 455_000,
    "redeem": 300_000,
    "add_money": 600_000,
    "send_to_count": 1_500_000,
    "special_rate": 800_000,
}


def demo_day(today: date) -> date:
    """The pawn date of the demo's loans: the same day last month (on 20 Nov: 20 Oct)."""
    return calc.add_months(today, -1)


def seed(repo: Repo, today: date) -> None:
    """Fill an empty database with Burmese customers' loans in every state the demo shows
    (DEMO.md): active, near and past the 1-year date, redeemed today, an Add money and two
    other receipts waiting for the boss, and one lost-receipt case due back today. Nothing
    goes into the change log, and there are no phones."""
    for year in range(today.year - 2, today.year + 1):  # every year it pawns in has a letter
        if repo.year_letter(year) is None:
            used = {series.letter for series in repo.item_series()}
            repo.set_year_letter(year, next(c for c in SPARE_LETTERS if c not in used), "Sample database")

    def at(day: date, hour: int, minute: int = 0) -> None:
        moment = datetime.combine(day, time(hour, minute))
        repo.now = lambda: moment

    def ago(days: int) -> date:
        return today - timedelta(days=days)

    # Pawned first, oldest first, so the item numbers follow the days.
    loans: dict[str, int] = {}
    pawns = [
        # key, pawned on, name, address, amount, item, type
        ("past_1", calc.add_months(today, -14), "ဒေါ်စန်းစန်း", "အမှတ် ၄၊ ကမ္ဘာအေးဘုရားလမ်း၊ မရမ်းကုန်း",
         900_000, "Gold bangle, 1 kyattha 3 pe", ItemType.NORMAL),
        ("past_2", calc.add_months(today, -13), "ဦးလှမောင်", "အမှတ် ၁၁၊ သံသုမာလမ်း၊ တောင်ဥက္ကလာပ",
         700_000, "Gold chain, 1 kyattha 2 pe", ItemType.NORMAL),
        ("near_1", ago(350), "ကိုဇော်ဇော်", "အမှတ် ၂၇၊ မဟာဗန္ဓုလလမ်း၊ ကျောက်တံတား",
         650_000, "Gold ring set (3), 1 kyattha", ItemType.PACKAGE),
        ("near_2", ago(340), "ဒေါ်ချိုချိုလွင်", "အမှတ် ၁၅၊ ဥယျာဉ်လမ်း၊ ဗဟန်း",
         1_100_000, "Gold necklace with locket, 1 kyattha 6 pe", ItemType.NORMAL),
        ("history", ago(100), "ဦးထွန်းထွန်း", "အမှတ် ၂၊ ကျွန်းတောလမ်း၊ စမ်းချောင်း",
         600_000, "Gold bangles (pair), 1 kyattha 1 pe", ItemType.PACKAGE),
        ("tray_partial", ago(60), "ဦးဘိုးကြည်", "အမှတ် ၃၃၊ ၁၉ လမ်း၊ လသာ",
         800_000, "Gold necklace, 1 kyattha 5 pe", ItemType.NORMAL),
        ("redeemed_today_2", ago(50), "ဒေါ်မြမြ", "အမှတ် ၁၉၊ ဗဟိုလမ်း၊ အလုံ",
         250_000, "Gold earrings (pair), 3 pe", ItemType.SMALL_BOX),
        ("redeemed_today_1", ago(47), "ကိုသူရ", "အမှတ် ၃၀၊ ဝေဇယန္တာလမ်း၊ သင်္ဃန်းကျွန်း",
         1_000_000, "Gold necklace, 1 kyattha", ItemType.NORMAL),
        ("paid_ahead", ago(45), "မစုစုလှိုင်", "အမှတ် ၉၊ ပြည်လမ်း၊ လှိုင်",
         455_000, "Gold bracelet, 5 pe", ItemType.NORMAL),
        ("lost", ago(44), "ဦးမြ", "အမှတ် ၃၄၊ ပြည်လမ်း၊ ကမာရွတ်",
         455_000, "Gold necklace, 1 kyattha", ItemType.NORMAL),
        ("tray_renew", ago(38), "ဒေါ်အေးအေး", "အမှတ် ၁၄၊ သိမ်ဖြူလမ်း၊ မင်္ဂလာတောင်ညွန့်",
         350_000, "Gold ring, 5 pe", ItemType.NORMAL),
        ("renew", demo_day(today), "ဦးအောင်ကျော်", "အမှတ် ၁၂၊ ဗိုလ်ချုပ်လမ်း၊ စမ်းချောင်း",
         DEMO["renew"], "Gold necklace, 1 kyattha 2 pe", ItemType.NORMAL),
        ("redeem", demo_day(today), "ဒေါ်ခင်မာ", "အမှတ် ၄၅၊ ၃၂ လမ်း၊ ပန်းဘဲတန်း",
         DEMO["redeem"], "Gold ring with ruby, 4 pe", ItemType.NORMAL),
        ("add_money", demo_day(today), "ဦးကျော်မင်း", "အမှတ် ၄၊ အင်းယားလမ်း၊ ကမာရွတ်",
         DEMO["add_money"], "Gold bangle, 1 kyattha", ItemType.NORMAL),
        ("send_to_count", demo_day(today), "ကိုအောင်အောင်", "အမှတ် ၈၊ နဝဒေးလမ်း၊ ဒဂုံ",
         DEMO["send_to_count"], "Gold necklace, 1 kyattha 4 pe", ItemType.NORMAL),
        ("special_rate", demo_day(today), "ဒေါ်နှင်းဝေ", "အမှတ် ၁၈၊ ဗိုလ်ချုပ်အောင်ဆန်းလမ်း၊ ပန်းဘဲတန်း",
         DEMO["special_rate"], "Gold chain, 1 kyattha", ItemType.NORMAL),
        ("tray_add_money", ago(28), "ဒေါ်နီနီဝင်း", "အမှတ် ၂၁၊ သီရိမင်္ဂလာလမ်း၊ အင်းစိန်",
         1_000_000, "Gold necklace with pendant, 1 kyattha 4 pe", ItemType.NORMAL),
        ("small_box", ago(26), "မောင်ဇော်ဝင်း", "အမှတ် ၇၊ ကန်လမ်း၊ ကမာရွတ်",
         215_000, "Gold earrings (pair), 2 pe 2 yway", ItemType.SMALL_BOX),
        ("above_threshold", ago(20), "ဒေါ်သန်းသန်းအေး", "အမှတ် ၃၊ အင်းယားလမ်း၊ ကမာရွတ်",
         2_400_000, "Gold bangle, 1 kyattha 4 pe", ItemType.NORMAL),
        # Three with the same first line, for "Pick the customer"; one is redeemed.
        ("same_1", ago(15), "ဦးမြင့်ဆွေ", "အမှတ် ၈၈၊ အနော်ရထာလမ်း၊ လမ်းမတော်",
         500_000, "Gold chain, 7 pe", ItemType.NORMAL),
        ("same_2", ago(15), "ဒေါ်နီလာဝင်း", "အမှတ် ၂၂၊ ကန်ဘောင်လမ်း၊ ရန်ကင်း",
         500_000, "Gold ring, 3 pe 4 yway", ItemType.NORMAL),
        ("same_3", ago(15), "ကိုထက်နိုင်", "အမှတ် ၅၊ ဗိုလ်အောင်ကျော်လမ်း၊ ဗိုလ်တထောင်",
         500_000, "Gold pendant, 2 pe", ItemType.NORMAL),
        ("small_ring", ago(12), "မဖြူဖြူ", "အမှတ် ၅၀၊ တက္ကသိုလ်ရိပ်သာလမ်း၊ ဗဟန်း",
         180_000, "Small gold ring, 2 pe", ItemType.SMALL_BOX),
        ("recent", ago(8), "ကိုမင်းမင်း", "အမှတ် ၇၂၊ ပြည်လမ်း၊ လှိုင်",
         400_000, "Gold ring, 6 pe", ItemType.NORMAL),
    ]
    for key, day, name, address, amount, item, item_type in sorted(pawns, key=lambda p: p[1]):
        at(day, 20)  # typed in at night
        [loan] = repo.add_loans([NewLoan(day, repo.next_item_code(day.year), name, address, amount, item, item_type)],
                                "Set at Night entry")
        loans[key] = loan.id

    def redeem(key: str, days_ago: int, hour: int = 11) -> None:
        day = ago(days_ago)
        at(day, hour)
        quote = repo.quote_redeem(repo.get_loan(loans[key]), day)
        repo.redeem(loans[key], today=day, expected_total=quote.total)

    def renew(key: str, days_ago: int, months: int | None = None, given_back: bool = True) -> None:
        day = ago(days_ago)
        at(day, 10)
        loan = repo.get_loan(loans[key])
        months_paid = calc.months_owed(loan.current_start_date, day).months if months is None else Decimal(months)
        quote = repo.quote_renew(loan, day, months_paid)
        result = repo.renew(loans[key], today=day, months_paid=months_paid, expected_total=quote.total)
        if given_back:
            at(day, 10, 30)
            repo.give_back(result.write_job.id)

    def partial(key: str, days_ago: int, paying_off: int, given_back: bool = True) -> None:
        day = ago(days_ago)
        at(day, 14)
        quote = repo.quote_partial(repo.get_loan(loans[key]), day, paying_off)
        result = repo.partial_payment(loans[key], today=day, principal_paid=paying_off, expected_total=quote.total)
        if given_back:
            at(day, 14, 30)
            repo.give_back(result.write_job.id)

    # A longer story, all written on the paper: pawned, renewed, part paid.
    renew("history", 68, months=1)
    partial("history", 30, 100_000)
    redeem("same_3", 3)
    # Paid ahead: renewed "All" yesterday, so its start date is in the future.
    renew("paid_ahead", 1)

    # The lost-receipt case: the loan found, the customer coming back today with the proof.
    # The Counter blocks the receipt.
    at(ago(7), 15)
    repo.open_lost_case(NewLostCase("ဦးမြ", "ပြည်လမ်း၊ ကမာရွတ်", "09 450 123 456", Told(original_amount=455_000),
                                    today, loans["lost"], "gold necklace"), today=ago(7))

    # Receipts waiting for the boss: one from yesterday, two from today (one an Add money:
    # the boss gives the money when he writes the line).
    partial("tray_partial", 1, 300_000, given_back=False)
    renew("tray_renew", 0, months=1, given_back=False)
    at(today, 15)
    loan = repo.get_loan(loans["tray_add_money"])
    quote = repo.quote_add_money(loan, today, 500_000, False)
    repo.add_money(loan.id, today=today, added=500_000, pay_now=False, expected_total=quote.total)

    # Redeemed today, for Reports.
    redeem("redeemed_today_1", 0, 10)
    redeem("redeemed_today_2", 0, 13)

    repo.now = datetime.now


def set_without_a_row(conn: sqlite3.Connection, password: str, shop: str) -> None:
    """The sample's password and shop name, saved as a fresh database's first ones: no
    change-log row, so the demo starts with an empty change log."""
    stored_hash, salt = security.hash_password(password)
    with db.transaction(conn):
        conn.executemany(
            "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT (key) DO UPDATE SET value = excluded.value",
            [("password_hash", stored_hash), ("password_salt", salt), (SHOP_NAME, shop)],
        )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create a sample database with test loans.")
    parser.add_argument(
        "--db",
        type=Path,
        help=f"where to create it (default: {paths.SAMPLE_DB_FILENAME} next to the real database)",
    )
    args = parser.parse_args(argv)
    target = args.db or paths.sample_db_path()
    try:
        check_target(target, paths.real_db_path())
        check_target(target, paths.real_data_folder() / paths.DB_FILENAME)  # also when PAWNSHOP_DATA_DIR is set
    except UnsafeTarget as error:
        print(error, file=sys.stderr)
        return 1

    print(f"Creating the sample database: {target}")
    for old in (target, target.with_name(target.name + "-journal")):
        old.unlink(missing_ok=True)
    conn = db.connect(target)
    try:
        repo = Repo(conn)
        repo.mark_as_sample()
        today = date.today()
        seed(repo, today)
        set_without_a_row(conn, SAMPLE_PASSWORD, SAMPLE_SHOP)
        loan_count = len(repo.all_loans())
        job_count = len(repo.open_write_jobs())
        case_count = len(repo.lost_cases())
    finally:
        conn.close()
    print(f"{loan_count} loans, {job_count} receipts waiting for the boss, {case_count} lost-receipt "
          f"case{'' if case_count == 1 else 's'}.")
    print(f"Password for Night entry, Reports, Admin and History: {SAMPLE_PASSWORD}")
    print(f"For the demo (DEMO.md), the Counter finds these loans by the date {calc.format_date(demo_day(today))}"
          " and the amount:")
    for what, amount in DEMO.items():
        print(f"  {calc.format_ks(amount)} Ks: {what.replace('_', ' ')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
