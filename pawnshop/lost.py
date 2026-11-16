# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Lost receipts (spec 3.10): the loans that may be the customer's, from what they
remember. Every loan is searched, done ones too, so staff can see when the loan
was already closed.

A loan matches on each detail that fits: any word of the name or the address
(not "U", "Daw", "Road" and the like), the item (every word of it in the loan's
description: "gold chain"), the original amount or the amount now, and dates
within about a month of the first line or of a later line. The loans with the
most matching details come first, all of them. Each loan's words are made ready
once (candidates), so a search as staff type stays quick.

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
    ITEM = "item"
    AMOUNT = "amount"
    DATE = "date"


@dataclass(frozen=True)
class Candidate:
    """A loan with its lines after the first (renewals, partial payments): (date, amount),
    and its name, address and description ready to search (folded: no capitals)."""

    loan: Loan
    later_lines: tuple[tuple[date, int], ...] = ()
    name: str = ""
    address: str = ""
    description: str = ""

    @classmethod
    def of(cls, loan: Loan, later_lines: Iterable[tuple[date, int]] = ()) -> Candidate:
        return cls(loan, tuple(later_lines), _fold(loan.customer_name), _fold(loan.address), _fold(loan.description))


@dataclass(frozen=True)
class Match:
    loan: Loan
    later_lines: tuple[tuple[date, int], ...]
    hits: tuple[Hit, ...]  # the details that match, in the order of Hit


def candidates(repo: Repo) -> list[Candidate]:
    """Every loan, any status, with its later lines."""
    lines = repo.later_lines()
    return [Candidate.of(loan, lines.get(loan.id, ())) for loan in repo.all_loans()]


def _fold(text: str) -> str:
    return clean_text(text).casefold()


def _words(text: str) -> list[str]:
    return [word for word in _SEPARATORS.split(_fold(text)) if word]


def item_words(item: str) -> list[str]:
    """The words of "What item is it?": all of them must be in a loan's description."""
    return [word for word in _words(item) if len(word) >= 2]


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


def possible_matches(
    name: str, address: str, told: Told, loans: Iterable[Candidate], item: str = "",
) -> list[Match] | None:
    """Every loan that matches, most matching details first, or None when nothing has
    been typed to search by."""
    names, places, things = name_words(name), address_words(address), item_words(item)
    if not names and not places and not things and told.is_empty():
        return None
    found = []
    for candidate in loans:
        loan, later = candidate.loan, candidate.later_lines
        hits = []
        if any(word in candidate.name for word in names):
            hits.append(Hit.NAME)
        if any(word in candidate.address for word in places):
            hits.append(Hit.ADDRESS)
        if things and all(word in candidate.description for word in things):
            hits.append(Hit.ITEM)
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
    return found
