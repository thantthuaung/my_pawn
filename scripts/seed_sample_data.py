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
    CaseStatus,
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


def seed(repo: Repo, today: date) -> None:
    """Fill an empty database with loans in every state the screens can show."""
    for year in range(today.year - 2, today.year + 1):  # every year it pawns in has a letter
        if repo.year_letter(year) is None:
            used = {series.letter for series in repo.item_series()}
            repo.set_year_letter(year, next(c for c in SPARE_LETTERS if c not in used), "Sample database")

    def at(day: date, hour: int, minute: int = 0) -> None:
        moment = datetime.combine(day, time(hour, minute))
        repo.now = lambda: moment

    def ago(days: int) -> date:
        return today - timedelta(days=days)

    def pawn(days_ago: int, name: str, address: str, amount: int, description: str,
             item_type: ItemType = ItemType.NORMAL, special_rate: bool = False) -> int:
        day = ago(days_ago)
        at(day, 20)  # typed in at night
        code = repo.next_item_code(day.year)
        new = NewLoan(day, code, name, address, amount, description, item_type, special_rate)
        [loan] = repo.add_loans([new], "Set at Night entry")
        return loan.id

    def redeem(loan_id: int, days_ago: int) -> None:
        day = ago(days_ago)
        at(day, 11)
        quote = repo.quote_redeem(repo.get_loan(loan_id), day)
        repo.redeem(loan_id, today=day, expected_total=quote.total)

    def renew(loan_id: int, days_ago: int, months: int | None = None, given_back: bool = True) -> None:
        day = ago(days_ago)
        at(day, 10)
        loan = repo.get_loan(loan_id)
        months_paid = calc.months_owed(loan.current_start_date, day).months if months is None else Decimal(months)
        quote = repo.quote_renew(loan, day, months_paid)
        result = repo.renew(loan_id, today=day, months_paid=months_paid, expected_total=quote.total)
        if given_back:
            at(day, 10, 30)
            repo.give_back(result.write_job.id)

    def partial(loan_id: int, days_ago: int, paying_off: int, given_back: bool = True) -> None:
        day = ago(days_ago)
        at(day, 14)
        quote = repo.quote_partial(repo.get_loan(loan_id), day, paying_off)
        result = repo.partial_payment(
            loan_id, today=day, principal_paid=paying_off, expected_total=quote.total
        )
        if given_back:
            at(day, 14, 30)
            repo.give_back(result.write_job.id)

    # Active loans of different ages: 1 month, 1½ months, 2 months owed.
    pawn(41, "ဦးအောင်ကျော်", "အမှတ် ၁၂၊ ဗိုလ်ချုပ်လမ်း၊ စမ်းချောင်း",
         455_000, "Gold necklace, 1 kyattha 2 pe")
    b02 = pawn(35, "Daw Khin Mar", "No. 45, 32nd Street, Pabedan, Yangon",
               300_000, "Gold ring with ruby, 4 pe")
    pawn(26, "မောင်ဇော်ဝင်း", "အမှတ် ၇၊ ကန်လမ်း၊ ကမာရွတ်",
         215_000, "Gold earrings (pair), 2 pe 2 yway", ItemType.SMALL_BOX, special_rate=True)
    # Above the 2,000,000 threshold: 2.5%.
    pawn(20, "ဒေါ်သန်းသန်းအေး", "No. 3, Inya Road, Kamayut, Yangon",
         2_400_000, "Gold bangle, 1 kyattha 4 pe")

    # Three loans with the same first line, for "Pick the customer". One is done.
    pawn(15, "U Myint Swe", "No. 88, Anawrahta Road, Lanmadaw, Yangon",
         500_000, "Gold chain, 7 pe")
    pawn(15, "ဒေါ်နီနီဝင်း", "အမှတ် ၂၁၊ သီရိမင်္ဂလာလမ်း၊ အင်းစိန်",
         500_000, "Gold ring, 3 pe 4 yway")
    b07 = pawn(15, "Ko Htet Naing", "No. 5, Bo Aung Kyaw Street, Botahtaung, Yangon",
               500_000, "Gold pendant, 2 pe")
    redeem(b07, 3)

    # Paid ahead: renewed "All" yesterday, so the start date is in the future.
    b08 = pawn(45, "မစုစုလှိုင်", "အမှတ် ၉၊ ပြည်လမ်း၊ လှိုင်",
               455_000, "Gold bracelet, 5 pe")
    renew(b08, 1)

    # Receipts with the boss: one from yesterday, two from today.
    b10 = pawn(60, "ဦးဘိုးကြည်", "အမှတ် ၃၃၊ ၁၉ လမ်း၊ လသာ",
               800_000, "Gold necklace, 1 kyattha 5 pe")
    partial(b10, 1, 300_000, given_back=False)
    b09 = pawn(38, "Daw Aye Aye", "No. 14, Thein Phyu Road, Mingalar Taung Nyunt, Yangon",
               350_000, "Gold ring, 5 pe")
    renew(b09, 0, months=1, given_back=False)
    b11 = pawn(33, "Ma Thida", "No. 61, Shwe Gon Daing Road, Bahan, Yangon",
               1_200_000, "Gold chain with locket, 1 kyattha")
    partial(b11, 0, 200_000, given_back=False)

    # A longer history, all written on the paper: pawn, renew, partial.
    b12 = pawn(100, "U Tun Tun", "No. 2, Kyun Taw Road, Sanchaung, Yangon",
               600_000, "Gold bangles (pair), 1 kyattha 1 pe", ItemType.PACKAGE)
    renew(b12, 68, months=1)
    partial(b12, 30, 100_000)

    # Redeemed long ago, and one from the week before.
    b13_old = pawn(50, "Daw Mya Mya", "No. 19, Baho Road, Ahlone, Yangon",
                   250_000, "Gold earrings (pair), 3 pe")
    redeem(b13_old, 10)
    pawn(8, "Ko Min Min", "No. 72, Pyay Road, Hlaing, Yangon",
         400_000, "Gold ring, 6 pe")

    b14 = pawn(12, "ဒေါ်ခင်မာ", "အမှတ် ၅၊ မဟာဗန္ဓုလလမ်း၊ ကျောက်တံတား",
               180_000, "Small gold ring, 2 pe", ItemType.SMALL_BOX)

    # Redeemed today, for the Reports screen.
    b15 = pawn(47, "Ko Aung Aung", "No. 30, Waizayandar Road, Thingangyun, Yangon",
               1_000_000, "Gold necklace, 1 kyattha")
    redeem(b15, 0)

    # Forfeit: past the 1-year date, due within 30 days, and already forfeited.
    pawn(380, "U Hla Maung", "No. 11, Thanthumar Road, South Okkalapa, Yangon",
         700_000, "Gold chain, 1 kyattha 2 pe")
    pawn(350, "Daw San San", "No. 4, Kaba Aye Pagoda Road, Mayangone, Yangon",
         900_000, "Gold bangle, 1 kyattha 3 pe")
    b22 = pawn(400, "Ko Zaw Zaw", "No. 27, Mahabandoola Road, Kyauktada, Yangon",
               650_000, "Gold ring set (3), 1 kyattha")
    at(ago(20), 17)
    repo.forfeit_loans([b22], today=ago(20))

    # Lost receipts: a case in each state, two of them due back today.
    def case(days_ago: int, name: str, address: str, told: Told, loan: int | None = None,
             phone: str | None = None, item: str | None = None) -> int:
        day = ago(days_ago)
        at(day, 15)
        new = NewLostCase(name, address, phone, told, day + timedelta(days=7), loan, item)
        return repo.open_lost_case(new, today=day).id

    def visit(case_id: int, days_ago: int, note: str, come_back_in: int = 7) -> None:
        day = ago(days_ago)
        at(day, 15, 30)
        repo.add_lost_visit(case_id, note, day + timedelta(days=come_back_in), today=day)

    still_lost = "Came back. Receipt still lost. Asked for the village head letter and ID card."
    # Redeemed without the receipt: its old receipt is no longer valid (the Counter says so).
    b18 = pawn(43, "Ko Zaw Lin", "No. 7, Mahabandoola Road, Latha, Yangon",
               455_000, "Gold ring, 3 pe 2 yway")
    zaw_lin = case(35, "Ko Zaw Lin", "No. 7, Mahabandoola Road, Latha", Told(original_amount=455_000), b18,
                   item="gold ring")
    not_found = case(30, "U Hla Win", "Thaketa", Told(original_amount=200_000))
    visit(zaw_lin, 28, still_lost)
    visit(not_found, 23, "Came back. Still no matching loan.")
    at(ago(21), 11, 10)
    quote = repo.quote_redeem(repo.get_loan(b18), ago(21))
    repo.redeem_without_receipt(zaw_lin, today=ago(21), expected_total=quote.total, proof_checked=True,
                                note="Village head letter from U Aung Myint and ID card seen")
    found_again = case(20, "U Tun Tun", "Kyun Taw Road, Sanchaung", Told(original_amount=600_000), b12)
    at(ago(16), 16)
    repo.close_lost_case(not_found, CaseStatus.NOT_FOUND)
    at(ago(13), 10)
    repo.close_lost_case(found_again, CaseStatus.RECEIPT_FOUND)
    # Loan found, waiting for the proof: due back today. The Counter blocks the receipt.
    b19 = pawn(44, "U Mya", "No. 34, Pyay Road, Kamayut, Yangon", 455_000, "Gold necklace, 1 kyattha")
    mya = case(14, "U Mya", "Pyay Road", Told(original_amount=455_000), b19, item="gold necklace")
    at(ago(10), 10)
    # Given at the next visit: a phone, and the item more exactly.
    repo.edit_lost_case(mya, {"phone": "09 450 123 456", "item_note": "gold necklace, 1 kyattha"}, today=ago(10))
    visit(mya, 7, still_lost)
    # Loan found, the proof checked on paper: coming back with the money (a Burmese name).
    khin_mar = case(9, "ဒေါ်ခင်မာ", "မဟာဗန္ဓုလလမ်း", Told(original_amount=180_000), b14, item="ရွှေလက်စွပ်")
    visit(khin_mar, 2, "Proof checked on paper. Coming back with the money.", come_back_in=3)
    # Still looking for the loan: one due back today (her loan was renewed), one later.
    b23 = pawn(80, "Daw Khin Khin", "No. 77, Thein Byu Road, Mingalar Taung Nyunt, Yangon",
               1_200_000, "Two gold bangles, 1 kyattha 8 pe", ItemType.PACKAGE)
    renew(b23, 48, months=1)
    case(7, "Daw Khin Khin", "Thein Byu Road", Told(renew_date=ago(45), new_amount=1_200_000), item="gold bangles")
    case(2, "Ko Thura", "Bahan", Told(original_date=ago(22), original_amount=300_000), phone="09 790 555 210")

    # Add money on the same item (spec 3.14): one paid now and already written by the boss,
    # one paid later and still in the tray (the boss gives the money when he writes the line).
    def add_money(loan_id: int, days_ago: int, added: int, now: bool, given_back: bool = True) -> None:
        day = ago(days_ago)
        at(day, 15)
        quote = repo.quote_add_money(repo.get_loan(loan_id), day, added, now)
        result = repo.add_money(loan_id, today=day, added=added, pay_now=now, expected_total=quote.total)
        if given_back:
            at(day, 15, 30)
            repo.give_back(result.write_job.id)

    b20 = pawn(28, "Daw Hnin Wai", "No. 18, Bogyoke Aung San Road, Pabedan, Yangon",
               1_000_000, "Gold necklace with pendant, 1 kyattha 4 pe")
    add_money(b20, 9, 500_000, now=True)
    b21 = pawn(18, "ဦးကျော်မင်း", "အမှတ် ၄၊ အင်းယားလမ်း၊ ကမာရွတ်", 600_000, "Gold bangle, 1 kyattha")
    add_money(b21, 0, 300_000, now=False, given_back=False)

    # One Admin edit, for the change log.
    at(ago(5), 9)
    repo.update_loan(b02, {"address": "No. 7, 45th Street, Botahtaung, Yangon"},
                     "Customer moved. New address checked against NRC card.")

    # Tonight's new loans, saved together (one exactly at the 2,000,000 threshold: 3%).
    at(today, 20)
    first = repo.next_item_number(today.year)
    letter = repo.year_letter(today.year)
    repo.add_loans([
        NewLoan(today, f"{letter}-{first}", "Ma Phyu Phyu", "No. 50, University Avenue, Bahan, Yangon",
                120_000, "Small gold ring, 1 pe 4 yway", ItemType.SMALL_BOX),
        NewLoan(today, f"{letter}-{first + 1}", "U Kyaw Soe", "No. 8, Nawaday Street, Dagon, Yangon",
                2_000_000, "Gold necklace with pendant, 1 kyattha 3 pe"),
    ])

    repo.now = datetime.now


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
        seed(repo, date.today())
        repo.set_password(*security.hash_password(SAMPLE_PASSWORD), "Sample database")
        repo.set_shop_name(SAMPLE_SHOP, "Sample database")
        loan_count = len(repo.all_loans())
        job_count = len(repo.open_write_jobs())
        case_count = len(repo.lost_cases())
    finally:
        conn.close()
    print(f"{loan_count} loans, {job_count} receipts waiting for the boss, {case_count} lost-receipt cases.")
    print(f"Password for Night entry, Reports, Admin and History: {SAMPLE_PASSWORD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
