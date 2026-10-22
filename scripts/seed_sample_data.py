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
from pawnshop.repo import SAMPLE_MARKER, NewLoan, Repo  # noqa: E402


SAMPLE_PASSWORD = "1234"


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

    def at(day: date, hour: int, minute: int = 0) -> None:
        moment = datetime.combine(day, time(hour, minute))
        repo.now = lambda: moment

    def ago(days: int) -> date:
        return today - timedelta(days=days)

    def pawn(days_ago: int, code: str, name: str, address: str, amount: int, description: str) -> int:
        day = ago(days_ago)
        at(day, 20)  # typed in at night
        [loan] = repo.add_loans([NewLoan(day, code, name, address, amount, description)])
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
    pawn(41, "B-01", "ဦးအောင်ကျော်", "အမှတ် ၁၂၊ ဗိုလ်ချုပ်လမ်း၊ စမ်းချောင်း",
         455_000, "Gold necklace, 1 kyattha 2 pe")
    b02 = pawn(35, "B-02", "Daw Khin Mar", "No. 45, 32nd Street, Pabedan, Yangon",
               300_000, "Gold ring with ruby, 4 pe")
    pawn(26, "B-03", "မောင်ဇော်ဝင်း", "အမှတ် ၇၊ ကန်လမ်း၊ ကမာရွတ်",
         215_000, "Gold earrings (pair), 2 pe 2 yway")
    # Above the 2,000,000 threshold: 2.5%.
    pawn(20, "B-04", "ဒေါ်သန်းသန်းအေး", "No. 3, Inya Road, Kamayut, Yangon",
         2_400_000, "Gold bangle, 1 kyattha 4 pe")

    # Three loans with the same first line, for "Pick the customer". One is done.
    pawn(15, "B-05", "U Myint Swe", "No. 88, Anawrahta Road, Lanmadaw, Yangon",
         500_000, "Gold chain, 7 pe")
    pawn(15, "B-06", "ဒေါ်နီနီဝင်း", "အမှတ် ၂၁၊ သီရိမင်္ဂလာလမ်း၊ အင်းစိန်",
         500_000, "Gold ring, 3 pe 4 yway")
    b07 = pawn(15, "B-07", "Ko Htet Naing", "No. 5, Bo Aung Kyaw Street, Botahtaung, Yangon",
               500_000, "Gold pendant, 2 pe")
    redeem(b07, 3)

    # Paid ahead: renewed "All" yesterday, so the start date is in the future.
    b08 = pawn(45, "B-08", "မစုစုလှိုင်", "အမှတ် ၉၊ ပြည်လမ်း၊ လှိုင်",
               455_000, "Gold bracelet, 5 pe")
    renew(b08, 1)

    # Receipts with the boss: one from yesterday, two from today.
    b10 = pawn(60, "B-10", "ဦးဘိုးကြည်", "အမှတ် ၃၃၊ ၁၉ လမ်း၊ လသာ",
               800_000, "Gold necklace, 1 kyattha 5 pe")
    partial(b10, 1, 300_000, given_back=False)
    b09 = pawn(38, "B-09", "Daw Aye Aye", "No. 14, Thein Phyu Road, Mingalar Taung Nyunt, Yangon",
               350_000, "Gold ring, 5 pe")
    renew(b09, 0, months=1, given_back=False)
    b11 = pawn(33, "B-11", "Ma Thida", "No. 61, Shwe Gon Daing Road, Bahan, Yangon",
               1_200_000, "Gold chain with locket, 1 kyattha")
    partial(b11, 0, 200_000, given_back=False)

    # A longer history, all written on the paper: pawn, renew, partial.
    b12 = pawn(100, "B-12", "U Tun Tun", "No. 2, Kyun Taw Road, Sanchaung, Yangon",
               600_000, "Gold bangles (pair), 1 kyattha 1 pe")
    renew(b12, 68, months=1)
    partial(b12, 30, 100_000)

    # Box code reuse: B-13 was redeemed, then the box was used again.
    b13_old = pawn(50, "B-13", "Daw Mya Mya", "No. 19, Baho Road, Ahlone, Yangon",
                   250_000, "Gold earrings (pair), 3 pe")
    redeem(b13_old, 10)
    pawn(8, "B-13", "Ko Min Min", "No. 72, Pyay Road, Hlaing, Yangon",
         400_000, "Gold ring, 6 pe")

    # Lost receipt.
    b14 = pawn(12, "B-14", "ဒေါ်ခင်မာ", "အမှတ် ၅၊ မဟာဗန္ဓုလလမ်း၊ ကျောက်တံတား",
               180_000, "Small gold ring, 2 pe")
    at(ago(2), 16)
    repo.mark_lost_receipt(b14, "Receipt lost. Checked name, address and NRC card against the paper book.")

    # Redeemed today, for the Reports screen.
    b15 = pawn(47, "B-15", "Ko Aung Aung", "No. 30, Waizayandar Road, Thingangyun, Yangon",
               1_000_000, "Gold necklace, 1 kyattha")
    redeem(b15, 0)

    # Forfeit: past the 1-year date, due within 30 days, and already forfeited.
    pawn(380, "B-20", "U Hla Maung", "No. 11, Thanthumar Road, South Okkalapa, Yangon",
         700_000, "Gold chain, 1 kyattha 2 pe")
    pawn(350, "B-21", "Daw San San", "No. 4, Kaba Aye Pagoda Road, Mayangone, Yangon",
         900_000, "Gold bangle, 1 kyattha 3 pe")
    b22 = pawn(400, "B-22", "Ko Zaw Zaw", "No. 27, Mahabandoola Road, Kyauktada, Yangon",
               650_000, "Gold ring set (3), 1 kyattha")
    at(ago(20), 17)
    repo.forfeit_loans([b22], today=ago(20))

    # One Admin edit, for the change log.
    at(ago(5), 9)
    repo.update_loan(b02, {"address": "No. 7, 45th Street, Botahtaung, Yangon"},
                     "Customer moved. New address checked against NRC card.")

    # Tonight's new loans, saved together (one exactly at the 2,000,000 threshold: 3%).
    at(today, 20)
    repo.add_loans([
        NewLoan(today, "B-16", "Ma Phyu Phyu", "No. 50, University Avenue, Bahan, Yangon",
                120_000, "Small gold ring, 1 pe 4 yway"),
        NewLoan(today, "B-17", "U Kyaw Soe", "No. 8, Nawaday Street, Dagon, Yangon",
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
        loan_count = len(repo.all_loans())
        job_count = len(repo.open_write_jobs())
    finally:
        conn.close()
    print(f"{loan_count} loans, {job_count} receipts waiting for the boss.")
    print(f"Password for Night entry, Reports, Admin and History: {SAMPLE_PASSWORD}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
