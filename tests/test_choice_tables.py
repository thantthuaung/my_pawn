# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Every table of names, chips or colours keyed by one of the app's lists has every member of
that list (11 Dec 2026). History's Table had no chip for Add money, and it broke the shop
laptop's History; with this test a new payment type, status, item type or any other new choice
can't be missed again: the tables are found by themselves, in every module of the app and in
Boss OK, so a new table is checked too."""
import enum
import importlib
import inspect
import pkgutil
import re
from pathlib import Path

import pawnshop
from pawnshop import repo, reports
from pawnshop.history import DAY_KINDS
from pawnshop.phone import signin
from pawnshop.repo import ItemType, Status, TxType

PROJECT = Path(__file__).resolve().parent.parent
BOSS_OK = PROJECT / "android" / "app" / "src" / "main" / "kotlin" / "com" / "thantthuaung" / "pawnshop" / "boss"

MODULES = [importlib.import_module(found.name) for found in pkgutil.walk_packages(pawnshop.__path__, "pawnshop.")]
LISTS = sorted(
    {thing for module in MODULES for thing in vars(module).values()
     if inspect.isclass(thing) and issubclass(thing, enum.Enum) and thing.__module__.startswith("pawnshop.")},
    key=lambda found: found.__name__,
)

# The tables that are for some members only, on purpose, and the members each must have.
CANCELLABLE = {TxType(value) for value in repo.CANCELLABLE}  # spec 3.15: Add money has its own Cancel
FOR_SOME = {
    "pawnshop.ui.strings.TODAY_PAYMENT_LINE": CANCELLABLE,
    "pawnshop.ui.strings.CANCEL_PAYMENT_BUTTON": CANCELLABLE,
    "pawnshop.ui.strings.CANCEL_PAYMENT_QUESTION": CANCELLABLE,
    "pawnshop.ui.strings.CANCEL_PAYMENT_YES": CANCELLABLE,
    "pawnshop.ui.strings.CANCELLED_PAYMENT_DONE": CANCELLABLE,
    "pawnshop.ui.strings.ACTION_CANCEL_PAYMENT": CANCELLABLE,
    "pawnshop.ui.strings.FILTER_LABELS": {None, *reports.PAYMENT_TYPES},  # Reports' filter buttons
    "pawnshop.ui.strings.EVENT_FILTERS": {None, *DAY_KINDS},  # the Diary's filter buttons
    "pawnshop.history._TRANSACTION_KINDS": set(TxType),  # keyed by payment type, not by Diary event
}

# Tables keyed by words, not by a list in the code: each with the words it must have.
PHONE_KINDS = {signin.APPROVAL, signin.BACKUP}
BY_WORDS = {
    "PHONE_KIND_CHIP": PHONE_KINDS, "MAKE_KIND": PHONE_KINDS, "PHONE_KIND_CHANGED": PHONE_KINDS,
    "ADD_KIND_LINE": PHONE_KINDS, "PHONE_KIND_NAMES": PHONE_KINDS,
    # Admin → Boss's phones asks for the restore code for these (admin_phones.ask_code)
    "RESTORE_CODE_TITLE": set(re.findall(r'ask_code\("(\w+)"', (PROJECT / "pawnshop/ui/admin_phones.py").read_text())),
}


def tables():
    """(name, table) for every dict in the app's modules and in their classes."""
    for module in MODULES:
        for name, thing in vars(module).items():
            if isinstance(thing, dict) and thing:
                yield f"{module.__name__}.{name}", thing
            if inspect.isclass(thing) and thing.__module__ == module.__name__ and not issubclass(thing, enum.Enum):
                for inner, value in vars(thing).items():
                    if isinstance(value, dict) and value:
                        yield f"{module.__name__}.{name}.{inner}", value


def keyed_by(table):
    """The list a table is keyed by, or None. Its members as keys (TxType.REDEEM); or, for two or
    more keys, their words ("loans"): then the smallest list with them all (a payment type's
    words are also a Diary event's)."""
    keys = set(table) - {None}
    if not keys:
        return None
    for found in LISTS:
        if all(isinstance(key, found) for key in keys):
            return found
    if len(keys) < 2 or not all(isinstance(key, str) for key in keys):
        return None
    fits = [found for found in LISTS if keys <= {member.value for member in found}]
    return min(fits, key=len) if fits else None


def members_in(table, of):
    return {key if isinstance(key, of) or key is None else of(key) for key in table}


def kotlin_map(file, name):
    """The keys of `val NAME = mapOf("a" to …, "b" to …)` in Boss OK."""
    found = re.search(rf"val {name} = mapOf\((.*?)\)\n", (BOSS_OK / file).read_text(), re.S)
    assert found, f"{name} is not in {file}"
    return set(re.findall(r'"(\w+)" to ', found.group(1)))


def test_every_table_keyed_by_a_list_has_every_member_of_it():
    checked, missing = [], []
    for name, table in tables():
        of = keyed_by(table)
        if of is None:
            continue
        checked.append(name)
        needs = FOR_SOME.get(name, set(of))
        lacking = needs - members_in(table, of)
        if lacking:
            missing.append(f"{name} has no {', '.join(sorted(str(getattr(m, 'name', m)) for m in lacking))}")
    assert missing == []
    # It finds the tables by itself: the ones on the screens of 11 Dec 2026 must be among them.
    for name in (
        "pawnshop.ui.records.TYPE_CHIPS", "pawnshop.ui.records.STATUS_CHIPS", "pawnshop.ui.reports.TYPE_CHIPS",
        "pawnshop.ui.counter.TYPE_CHIPS", "pawnshop.ui.boss_screen.TYPE_CHIPS", "pawnshop.ui.history.KIND_CHIPS",
        "pawnshop.ui.lost_receipts.CASE_CHIPS", "pawnshop.ui.strings.TYPE_NAMES", "pawnshop.ui.strings.STATUS_NAMES",
        "pawnshop.ui.strings.ITEM_TYPE_NAMES", "pawnshop.ui.strings.XL_STATUS", "pawnshop.ui.strings.EVENT_NAMES",
        "pawnshop.ui.strings.CASE_STATUS", "pawnshop.ui.strings.RECORD_LISTS", "pawnshop.export.RECORD_WIDTHS",
        *FOR_SOME,
    ):
        assert name in checked, f"{name} is no longer found: is it still keyed by its list?"


def test_tables_keyed_by_words_have_every_word():
    from pawnshop.ui import strings as s

    for name, words in BY_WORDS.items():
        assert len(words) >= 2, name
        assert set(getattr(s, name)) == words, name


def test_every_chip_has_its_colour():
    from pawnshop.ui.widgets import Chip

    for name, table in tables():
        if name.endswith("CHIPS"):
            assert set(table.values()) <= set(Chip.BACKGROUNDS), f"{name} has a chip with no colour"


def test_boss_ok_has_every_item_type_status_and_state():
    assert kotlin_map("Words.kt", "ITEM_TYPES") == {kind.value for kind in ItemType}
    assert kotlin_map("Words.kt", "STATUS_NAMES") == {status.value for status in Status}
    fetch_line = (BOSS_OK / "Protocol.kt").read_text().split("data class FetchLine", 1)[1].split("fun of(", 1)[0]
    states = set(re.findall(r'const val \w+ = "(\w+)"', fetch_line))  # an item to fetch's states (0.2.3)
    assert states == {repo.FETCH_COUNTING, repo.FETCH_PAID, repo.FETCH_CANCELLED}
