# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Lost receipts (spec 3.10): the loans that may be the customer's, from what they
remember. Every loan is searched, done ones too, so staff can see when the loan
was already closed.

A loan matches on each detail that fits: any word of the name or the address
(not "U", "Daw", "Road" and the like), the original amount or the amount now,
and dates within about a month of the first line or of a later line. The loans
with the most matching details come first.

No Qt here.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from enum import StrEnum

from pawnshop.repo import Loan, Repo, Status, Told, clean_text

DATE_WINDOW = timedelta(days=31)  # "about a month" either side of what they remember
MATCHES_SHOWN = 5

# Words that say nothing about who it is, in English and Burmese.
HONORIFICS = {"u", "daw", "ko", "ma", "maung", "mg", "ဦး", "ဒေါ်", "ကို", "မောင်", "မ"}
HONORIFIC_PREFIXES = ("ဦး", "ဒေါ်", "ကို", "မောင်")  # Burmese names are often written without a space
ADDRESS_WORDS = {
    "no", "road", "rd", "street", "st", "lane", "township", "ward", "quarter", "yangon",
    "အမှတ်", "လမ်း", "ရပ်ကွက်", "မြို့နယ်", "ရန်ကုန်",
}
_SEPARATORS = re.compile(r"[\s,.;:/()\[\]\-–—၊။]+")


class Hit(StrEnum):
    NAME = "name"
    ADDRESS = "address"
    AMOUNT = "amount"
    DATE = "date"


@dataclass(frozen=True)
class Candidate:
    """A loan with its lines after the first (renewals, partial payments): (date, amount)."""

    loan: Loan
    later_lines: tuple[tuple[date, int], ...] = ()


@dataclass(frozen=True)
class Match:
    loan: Loan
    later_lines: tuple[tuple[date, int], ...]
    hits: tuple[Hit, ...]  # the details that match, in the order of Hit


def candidates(repo: Repo) -> list[Candidate]:
    """Every loan, any status, with its later lines."""
    lines = repo.later_lines()
    return [Candidate(loan, tuple(lines.get(loan.id, ()))) for loan in repo.all_loans()]


def _words(text: str) -> list[str]:
    return [word for word in _SEPARATORS.split(clean_text(text).casefold()) if word]


def name_words(name: str) -> list[str]:
    words = []
    for word in _words(name):
        for prefix in HONORIFIC_PREFIXES:
            if word.startswith(prefix) and len(word) > len(prefix) + 1:
                word = word[len(prefix):]
                break
        if len(word) >= 2 and word not in HONORIFICS:
            words.append(word)
    return words


def address_words(address: str) -> list[str]:
    return [word for word in _words(address) if len(word) >= 3 and word not in ADDRESS_WORDS]


def _near(a: date, b: date) -> bool:
    return abs(a - b) <= DATE_WINDOW


def possible_matches(name: str, address: str, told: Told, loans: Iterable[Candidate]) -> list[Match] | None:
    """The best matches, most matching details first (at most MATCHES_SHOWN), or
    None when nothing has been typed to search by."""
    names, places = name_words(name), address_words(address)
    if not names and not places and told.is_empty():
        return None
    found = []
    for candidate in loans:
        loan, later = candidate.loan, candidate.later_lines
        hits = []
        loan_name, loan_address = clean_text(loan.customer_name).casefold(), clean_text(loan.address).casefold()
        if any(word in loan_name for word in names):
            hits.append(Hit.NAME)
        if any(word in loan_address for word in places):
            hits.append(Hit.ADDRESS)
        new = told.new_amount
        if loan.original_amount == told.original_amount or (
            new is not None and (loan.current_amount == new or any(amount == new for _, amount in later))
        ):
            hits.append(Hit.AMOUNT)
        if (told.original_date and _near(loan.pawn_date, told.original_date)) or (
            told.renew_date and any(_near(day, told.renew_date) for day, _ in later)
        ):
            hits.append(Hit.DATE)
        if hits:
            found.append(Match(loan, later, tuple(hits)))
    # Most details first; then active loans, then the newest.
    found.sort(key=lambda m: (-len(m.hits), m.loan.status is not Status.ACTIVE, -m.loan.pawn_date.toordinal(), -m.loan.id))
    return found[:MATCHES_SHOWN]
