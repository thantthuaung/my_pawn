# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Tonight's Night entry list, kept in a file until it is saved.

Night entry writes the list again every time a loan is added or removed, so a
crash or a power cut loses nothing; the next start brings the list back. The
file is deleted once the loans are saved in the database. It sits next to the
database: pawnshop_night_draft.json (pawnshop_sample_night_draft.json for the
sample). The file is replaced in one step, so it is never half written.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from pawnshop.repo import ItemType, NewLoan

# 2: each line has an item type (a version 1 line is Normal).
# 3: each line has the special rate switch (off in older lines).
# 4: a late receipt's line has the day it was typed in (spec 6.4; none in older lines).
VERSION = 4


class DraftUnreadable(Exception):
    """The file could not be read. It was moved aside to `kept_at`, not deleted."""

    def __init__(self, kept_at: Path):
        super().__init__(f"Could not read the Night entry list; it was kept in {kept_at}")
        self.kept_at = kept_at


@dataclass(frozen=True)
class Draft:
    day: date  # the shop's day when the list was last changed
    entries: list[NewLoan]


def draft_path(db_path: Path) -> Path:
    return db_path.with_name(f"{db_path.stem}_night_draft.json")


def save(path: Path, entries: list[NewLoan], day: date) -> None:
    """Write the list (or delete the file when the list is empty)."""
    if not entries:
        clear(path)
        return
    data = {
        "version": VERSION,
        "day": day.isoformat(),
        "saved_at": datetime.now().isoformat(timespec="seconds"),  # for people reading the file
        "entries": [
            {
                "pawn_date": entry.pawn_date.isoformat(),
                "item_code": entry.item_code,
                "item_type": entry.item_type.value,
                "customer_name": entry.customer_name,
                "address": entry.address,
                "original_amount": entry.original_amount,
                "description": entry.description,
                "special_rate": entry.special_rate,
                "late_entry_day": entry.late_entry_day.isoformat() if entry.late_entry_day else None,
            }
            for entry in entries
        ],
    }
    temporary = path.with_name(path.name + ".tmp")
    with temporary.open("w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=1)  # Burmese stays readable in the file
        file.flush()
        os.fsync(file.fileno())  # on the disk before the old file is replaced
    os.replace(temporary, path)


def load(path: Path) -> Draft | None:
    """The list left from last time, or None if there is none."""
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["version"] not in (1, 2, 3, VERSION):
            raise ValueError(f"version {data['version']}")
        entries = [
            NewLoan(
                pawn_date=date.fromisoformat(entry["pawn_date"]),
                item_code=str(entry["item_code"]),
                customer_name=str(entry["customer_name"]),
                address=str(entry["address"]),
                original_amount=_whole_number(entry["original_amount"]),
                description=str(entry["description"]),
                item_type=ItemType(entry.get("item_type", ItemType.NORMAL)),
                special_rate=entry.get("special_rate", False) is True,
                late_entry_day=date.fromisoformat(entry["late_entry_day"]) if entry.get("late_entry_day") else None,
            )
            for entry in data["entries"]
        ]
        return Draft(date.fromisoformat(data["day"]), entries)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        kept_at = path.with_name(f"{path.stem}_unreadable_{datetime.now():%Y-%m-%d_%H%M%S}.json")
        os.replace(path, kept_at)
        raise DraftUnreadable(kept_at) from error


def clear(path: Path) -> None:
    path.unlink(missing_ok=True)


def _whole_number(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError(f"not a whole number: {value!r}")
    return value
