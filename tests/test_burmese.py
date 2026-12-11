# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The shop's Burmese words (11 Dec 2026): design/burmese_words.txt, "English : Burmese".

Each word on the list shows in Burmese where its English was, on every screen it is on (the Boss
screen too), and nothing else changes; a line with no Burmese stays English; Excel, Boss OK, the
change log and English sentences stay English; the red label for a loan past its 1-year date; and
Admin → Screens → Words: English, from the next start. Nothing is cut off: test_app_size's every-tab
tests run in Burmese (the default), and here they run in English too."""
import re
import time
import unicodedata
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from openpyxl import load_workbook
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QAbstractButton, QLabel, QLineEdit, QTabBar

from helpers import PASSWORD, TODAY, Shop, add_app, cut_off
from pawnshop import db, export, security
from pawnshop.history import EventKind, day_events
from pawnshop.records import RecordList
from pawnshop.repo import (
    KEPT_ON_RESTORE, WORDS, WORDS_BURMESE, WORDS_ENGLISH, InvalidInput, ItemType, NewLoan, Repo, Status, TxType,
)
from pawnshop.reports import day_report
from pawnshop.ui import app_size
from pawnshop.ui import strings as s
from pawnshop.ui.counter import loan_chips
from pawnshop.ui.fast_table import BURMESE_LETTERS, FastTable
from pawnshop.ui.records import RecordsTable
from test_lost_receipts import with_loan

PROJECT = Path(__file__).resolve().parent.parent
WORD_LIST = PROJECT / "design" / "burmese_words.txt"
OLD = date(2025, 9, 10)  # past its 1-year date on TODAY (21 Oct 2026)
NEW = date(2026, 9, 12)
LAPTOP = (1376, 697)  # the shop laptop, 1920 × 1080 at 150%, drawn at 93% (spec 6.11)


# ------------------------------------------------------------ the list


def hidden(char):
    return unicodedata.category(char) == "Cf" or char == " "


def without_hidden(text):
    return "".join(char for char in text if not hidden(char)).strip()


def the_list():
    """(section, English, Burmese, note) for each line of the shop's list, without its hidden
    characters. A note in { } on a line of its own belongs to the line above it."""
    rows, section = [], ""
    for line in WORD_LIST.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        if line.startswith("=="):
            section = line.strip("= ")
        elif line.startswith("{"):
            rows[-1] = (*rows[-1][:3], line.strip("{} "))
        else:
            english, burmese = line.rsplit(":", 1)
            burmese = burmese.strip()
            note = burmese.strip("{} ") if burmese.startswith("{") else None
            rows.append((section, english.strip(), "" if note else without_hidden(burmese), note))
    return rows


def same(text):
    """A text with its blanks written alike (a value, {money} or …, as …) and single spaces."""
    text = re.sub(r"\{\w*\}", "…", text).replace("...", "…")
    return re.sub(r"\s+", " ", text).strip()


def english_of(key):
    return getattr(s.ENGLISH, key[0])[key[1]] if isinstance(key, tuple) else getattr(s.ENGLISH, key)


# Where the app differs from the list, as agreed with the shop (11 Dec 2026).
AS_AGREED = {
    "FIND_TITLE": ("1 · Find the loan", "ရှာပါ။"),  # shown as "1 · ရှာပါ။": the step's number kept
    ("FILTER_LABELS", TxType.PARTIAL): ("Partial payment", s.PARTIAL_WORD),  # its filter buttons say "Partial"
    ("EVENT_FILTERS", EventKind.PARTIAL): ("Partial payment", s.PARTIAL_WORD),
    "TILE_GIVEN_DETAIL": ("Add money", s.ADD_MONEY_WORD),  # Reports' "Add money · 3", with its count
}


def test_every_burmese_word_is_the_shops_own_and_each_one_is_in_the_app():
    rows = the_list()
    on_the_list = {(same(english), same(burmese)) for _, english, burmese, _ in rows if burmese}
    found = set()
    for key, burmese in s.BURMESE.items():
        assert not [char for char in burmese if hidden(char)], key  # like the zero-width one in "New amount (Ks)"
        if key == "CHIP_PAST_YEAR":  # the list's note under Forfeited
            [note] = [note for _, english, _, note in rows if english == "Forfeited" and note]
            assert burmese in note
            continue
        pair = AS_AGREED.get(key, (same(english_of(key)), same(burmese)))
        assert pair in on_the_list, f"{key}: {english_of(key)!r} → {burmese!r} is not on the list"
        found.add(pair)
    assert found == on_the_list  # every Burmese word on the list is in the app
    assert s.BURMESE["FIND_TITLE"] == "1 · ရှာပါ။"
    assert len(s.BURMESE) == 47


def test_a_line_without_burmese_stays_in_english():
    texts = {name: value for name, value in vars(s).items() if name.isupper() and isinstance(value, str)}
    checked = 0
    for _, english, burmese, note in the_list():
        names = [name for name, value in texts.items() if same(value) == same(english)]
        if burmese or note or not names:  # (… loans match … and the like are made up as they are shown)
            continue
        checked += 1
        assert [name for name in names if name not in s.BURMESE], english  # Counter's "Original date" too
    assert checked >= 100


def test_save_add_says_additional_as_the_list_asks(shop):
    [(english, note)] = [(english, note) for _, english, _, note in the_list() if note and english.startswith("Save:")]
    assert english == "Save: add … Ks" and '"additional"' in note
    assert s.BUTTON_ADD_LATER == "Save: additional {money} Ks" and "BUTTON_ADD_LATER" not in s.BURMESE
    c = shop.find(shop.add_loan(NEW, 1_000_000, code="D-1", name="Daw Su"))
    c.mode_control.buttons["add_money"].click()
    c.added_input.set_value(500_000)
    c.pay_when.buttons["later"].click()
    assert c.main_button.text() == "Save: additional 500,000 Ks"


# ------------------------------------------------------------ on screen, in both


def texts_on(*windows):
    """Every text on screen in these windows: labels, buttons, tabs, boxes' hints, and the
    cells of the tables (drawn, so not widgets)."""
    found = []
    for window in windows:
        if not window.isVisible():
            continue
        for widget in [window, *window.findChildren(QLabel), *window.findChildren(QAbstractButton),
                       *window.findChildren(QLineEdit), *window.findChildren(QTabBar),
                       *window.findChildren(FastTable), *window.findChildren(RecordsTable)]:
            if not widget.isVisible() or widget.window() is not window:
                continue
            if isinstance(widget, QLabel | QAbstractButton):
                found.append(widget.text())
            elif isinstance(widget, QLineEdit):
                found += [widget.text(), widget.placeholderText()]
            elif isinstance(widget, QTabBar):
                found += [widget.tabText(index) for index in range(widget.count())]
            elif isinstance(widget, FastTable):
                found += [text for index in range(len(widget.rows)) for text in widget.texts(index)]
            elif isinstance(widget, RecordsTable):
                model = widget.model()
                found += [str(model.cell(model.index(row, column)) or "")
                          for row in range(model.rowCount()) for column in range(model.columnCount())]
    return [line.strip() for text in found if text for line in text.split("\n") if line.strip()]


def shows(texts, word):
    """`word` (a text, or a template with {…}) on its own: a whole text, one part of a line of
    parts (W-12 · ဘူး), or with a count after it (ရွေး (3))."""
    pattern = re.sub(r"\\\{\w+\\\}", ".+", re.escape(word))
    line = re.compile(rf"(?:.* · )?{pattern}(?: \(\d[\d,]*\))?(?: · .*)?")
    return any(line.fullmatch(text) for text in texts)


def walk(shop):
    """Every place a word on the list shows, as staff get there: what is on screen in each (and
    what is cut off). Customers' names are English here, so any Burmese is the app's own."""
    repo = shop.repo
    shop.window.resize(*LAPTOP)
    found, cut = {}, {}

    def look(state):
        shop.settle()
        shop.settle()
        found[state] = found.get(state, []) + texts_on(shop.window, shop.boss)
        cut[state] = cut.get(state, []) + cut_off(shop.window)

    kinds = [ItemType.NORMAL, ItemType.SMALL_BOX, ItemType.PACKAGE]
    a, b, c = repo.add_loans([
        NewLoan(OLD, f"B-{n}", name, "No. 12, Bogyoke Road", 455_000, "Gold ring", kinds[n - 1])
        for n, name in enumerate(("Daw Aye", "U Ba", "U Chit"), 1)
    ])
    case = with_loan(repo, b)  # Receipt reported lost (LR-1)
    repo.forfeit_loans([c.id], today=TODAY)
    d, e, f, g, h = repo.add_loans([
        NewLoan(NEW, f"D-{n}", f"Customer {n}", "No. 12, Bogyoke Road", 1_000_000 + n, "Gold chain", kinds[n % 3])
        for n in range(1, 6)
    ])
    repo.redeem(e.id, today=TODAY, expected_total=repo.quote_redeem(e, TODAY).total)
    repo.renew(f.id, today=TODAY, months_paid=1, expected_total=repo.quote_renew(f, TODAY, 1).total)
    repo.partial_payment(g.id, today=TODAY, principal_paid=200_000, expected_total=repo.quote_partial(g, TODAY, 200_000).total)
    repo.add_money(h.id, today=TODAY, added=500_000, pay_now=True,
                   expected_total=repo.quote_add_money(h, TODAY, 500_000, True).total)
    [x] = repo.add_loans([NewLoan(NEW, "D-9", "U Zaw", "No. 12, Bogyoke Road", 333_000, "Gold ring")])
    repo.update_loan(x.id, {"status": Status.FORFEITED.value}, "Marked in Admin")  # forfeited with no day
    for signal in (shop.store.loans_changed, shop.store.jobs_changed):
        signal.emit()

    counter = shop.counter
    counter.date_input.set_value(OLD)
    counter.amount_input.set_value(455_000)
    counter.search_button.click()
    look("Counter, three customers")
    shop.find(d)
    for mode in ("renew", "partial", "add_money"):
        counter.mode_control.buttons[mode].click()
        look("Counter, a loan")
    counter.added_input.set_value(500_000)
    counter.pay_when.buttons["later"].click()
    look("Counter, a loan")
    counter.mode_control.buttons["redeem"].click()
    counter.main_button.click()
    look("Counter, a loan")
    counter.confirm.no_button.click()
    QTest.mouseClick(counter.strip.bar, Qt.MouseButton.LeftButton)
    look("Counter, receipts for the boss")
    counter.strip.collapse()
    shop.find(x)
    look("Counter, forfeited in Admin")
    counter.paper_button.click()
    look("Counter, paper payments")
    counter.paper_page.back_button.click()
    shop.open_tab(1)
    look("Night entry")
    shop.open_tab(2)
    look("Reports")
    admin = shop.open_tab(3)
    admin.show_section("edit")
    admin.edit.show_loan(repo.get_loan(a.id))
    look("Admin, edit a loan")
    history = shop.open_tab(4)
    look("History, diary")
    history.open_loan(a.id)
    look("History, a loan")
    history.back_button.click()
    history.show_table(True)
    look("History, table of loans")
    history.records.lists.buttons[RecordList.PAYMENTS].click()
    look("History, table of payments")
    lost = shop.open_tab(5)
    look("Lost receipts, find a loan")
    lost.show_list()
    look("Lost receipts, the cases")
    lost.open_case(case.id)
    look("Lost receipts, a case")
    lost.redeem_button.click()
    look("Lost receipts, a case")
    return found, cut


# Where each word on the list is looked for: (its BURMESE key, the state it shows in).
PLACES = [
    ("TAB_COUNTER", "Counter, three customers"),
    ("FIND_TITLE", "Counter, three customers"),
    ("SEARCH", "Counter, three customers"),
    ("CHIP_FORFEITED", "Counter, three customers"),
    ("CHIP_PAST_YEAR", "Counter, three customers"),
    ("CHIP_REPORTED_LOST", "Counter, three customers"),
    ("CHIP_PAST_YEAR", "History, a loan"),
    ("LOAN_FORFEITED_NO_DATE", "Counter, forfeited in Admin"),
    *[(name, "Counter, a loan") for name in ("MODE_REDEEM", "MODE_RENEW", "MODE_PARTIAL", "MODE_ADD_MONEY",
                                             "ROW_ADD_HOW_MUCH", "PAY_NOW", "PAY_LATER", "ROW_PAYING_OFF",
                                             "YES_COLLECTED", "PAYMENT_NOTE_FIELD")],
    *[(name, "Counter, paper payments") for name in ("MODE_REDEEM", "MODE_RENEW", "MODE_PARTIAL")],
    (("TYPE_NAMES", TxType.RENEW), "Counter, receipts for the boss"),  # the strip and the Boss screen
    (("TYPE_NAMES", TxType.PARTIAL), "Counter, receipts for the boss"),
    (("TYPE_NAMES", TxType.ADD_MONEY), "Counter, receipts for the boss"),
    *[(("ITEM_TYPE_NAMES", kind), "Night entry") for kind in ItemType],
    *[(("ITEM_TYPE_NAMES", kind), "Admin, edit a loan") for kind in ItemType],
    (("STATUS_NAMES", Status.FORFEITED), "Admin, edit a loan"),
    *[(("FILTER_LABELS", kind), "Reports") for kind in (TxType.REDEEM, TxType.RENEW, TxType.PARTIAL, TxType.ADD_MONEY)],
    *[(("TYPE_NAMES", kind), "Reports") for kind in (TxType.REDEEM, TxType.RENEW, TxType.PARTIAL, TxType.ADD_MONEY)],
    ("TILE_GIVEN_DETAIL", "Reports"),
    *[(("EVENT_FILTERS", kind), "History, diary") for kind in (EventKind.REDEEM, EventKind.RENEW, EventKind.PARTIAL, EventKind.ADD_MONEY)],
    *[(("EVENT_NAMES", kind), "History, diary") for kind in (EventKind.REDEEM, EventKind.RENEW, EventKind.PARTIAL, EventKind.ADD_MONEY)],
    (("ITEM_TYPE_NAMES", ItemType.NORMAL), "History, a loan"),  # Daw Aye · B-1 · ပုံမှန်
    (("STATUS_NAMES", Status.FORFEITED), "History, table of loans"),
    *[(("ITEM_TYPE_NAMES", kind), "History, table of loans") for kind in ItemType],
    *[(("TYPE_NAMES", kind), "History, table of payments") for kind in (TxType.REDEEM, TxType.RENEW, TxType.PARTIAL, TxType.ADD_MONEY)],
    *[(name, "Lost receipts, find a loan") for name in ("TOLD_ORIGINAL_DATE", "TOLD_ORIGINAL_AMOUNT", "TOLD_RENEW_DATE", "TOLD_NEW_AMOUNT")],
    ("CASE_SEARCH", "Lost receipts, the cases"),
    *[(name, "Lost receipts, a case") for name in ("VISIT_TITLE", "SAVE_VISIT", "REDEEM_NO_RECEIPT", "REDEEM_NOTE")],
]


@pytest.fixture
def both(tmp_path, qapp):
    """The walk in English, then in Burmese, each in its own new shop: (English, Burmese) results."""
    results = {}
    try:
        for words in (WORDS_ENGLISH, WORDS_BURMESE):
            s.use_words(words)
            folder = tmp_path / words
            folder.mkdir()
            shop = Shop(folder, qapp)
            try:
                results[words] = walk(shop)
            finally:
                shop.close()
    finally:
        s.use_words(WORDS_BURMESE)
    return results[WORDS_ENGLISH], results[WORDS_BURMESE]


def test_every_burmese_word_shows_where_its_english_was(both):
    (english, _), (burmese, _) = both
    assert english.keys() == burmese.keys()
    missing = []
    for key, state in PLACES:
        word, its_english = s.BURMESE[key], english_of(key)
        if not shows(english[state], its_english) or shows(english[state], word):
            missing.append(f"in English, {state}: {its_english!r} not shown")
        if not shows(burmese[state], word) or shows(burmese[state], its_english):
            missing.append(f"in Burmese, {state}: {word!r} not shown in place of {its_english!r}")
    assert missing == []
    assert {key for key, _ in PLACES} == set(s.BURMESE)  # every word on the list was looked for


def test_nothing_else_changes_and_english_has_no_burmese_at_all(both):
    (english, _), (burmese, _) = both
    words = sorted(set(s.BURMESE.values()), key=len, reverse=True)
    for state, texts in english.items():
        assert not [text for text in texts if BURMESE_LETTERS.search(text)], state
    for state, texts in burmese.items():
        for text in texts:
            rest = text
            for word in words:
                rest = rest.replace(word.split("{")[0], "")
            assert not BURMESE_LETTERS.search(rest), (state, text)  # only the list's words
    # The same texts in both, but for the words: so each Burmese word took an English one's place.
    for state in english:
        assert len(english[state]) == len(burmese[state]), state


def test_nothing_is_cut_off_in_either_on_the_shop_laptop(both):
    (_, english_cut), (_, burmese_cut) = both
    found = {f"{words}, {state}": problems for words, cut in (("English", english_cut), ("Burmese", burmese_cut))
             for state, problems in cut.items() if problems}
    assert found == {}


# ------------------------------------------------------------ what stays English


def test_excel_boss_ok_the_change_log_and_sentences_stay_english(shop, tmp_path):
    repo = shop.repo
    loan = shop.add_loan(OLD, 455_000, code="B-1", name="Daw Aye")
    lost = shop.add_loan(OLD, 455_000, code="B-2", name="U Ba")
    with_loan(repo, lost)
    repo.update_loan(loan.id, {"item_type": ItemType.SMALL_BOX.value}, "Typed wrong")
    repo.forfeit_loans([loan.id], today=TODAY)
    paid = shop.add_loan(NEW, 1_000_000, code="D-1", name="Customer 1")
    repo.redeem(paid.id, today=TODAY, expected_total=repo.quote_redeem(paid, TODAY).total)
    # Boss OK: the item type, the status and the notes
    app = add_app(shop)
    data = app.call("GET", "/app/lookup?code=B-1")[1]
    assert (data["type"], data["status"]) == ("Small box", "Forfeited")
    assert "Receipt reported lost (LR-1)" in app.call("GET", "/app/lookup?code=B-2")[1]["notes"]
    # The change log
    entry = next(entry for entry in repo.audit_entries() if entry.what == "item_type")
    assert (s.change_value("item_type", entry.old_value), s.change_value("item_type", entry.new_value)) == ("Normal", "Small box")
    # Excel: Reports' day, History's day and its table of loans
    now = datetime(2026, 10, 21, 21, 0)
    export.write_report(tmp_path / "report.xlsx", day_report(repo, TODAY, TODAY), repo.all_loans(), sample=False, now=now)
    export.write_history(tmp_path / "history.xlsx", TODAY, day_events(repo, TODAY), sample=False, now=now)
    export.write_records(tmp_path / "loans.xlsx", RecordList.LOANS, repo.all_loans(), filters="Every date", sample=False, now=now)
    for name in ("report", "history", "loans"):
        book = load_workbook(tmp_path / f"{name}.xlsx")
        cells = [str(cell.value) for sheet in book for row in sheet.iter_rows() for cell in row if cell.value is not None]
        assert not [cell for cell in cells if BURMESE_LETTERS.search(cell)], name
        assert any("Small box" in cell or "Redeem" in cell or "Forfeited" in cell for cell in cells), name
    # English sentences keep the English names (the cancel question goes to the boss's phone too)
    assert s.item_label_en(repo.get_loan(loan.id)) == "B-1 · Small box"
    assert s.item_label(repo.get_loan(loan.id)) == "B-1 · ဘူး"
    assert s.NO_PAYMENTS_OF_TYPE.format(type=s.ENGLISH.TYPE_NAMES[TxType.RENEW].lower()) == "No renew payments on this day."
    assert s.records_filter_text(None, None, Status.FORFEITED, "", ItemType.PACKAGE).startswith("Every date · Forfeited · Package")


# ------------------------------------------------------------ the red label


def test_the_red_label_is_for_an_active_loan_past_its_1_year_date(shop):
    repo = shop.repo
    loan = shop.add_loan(OLD, 455_000, code="B-1", name="Daw Aye")
    forfeit_date = loan.forfeit_date
    red = (s.CHIP_PAST_YEAR, "danger")
    assert loan_chips(loan, forfeit_date) == [(s.CHIP_ACTIVE, "active")]  # on the date itself: not yet
    assert loan_chips(loan, forfeit_date + timedelta(days=1)) == [red]  # in Active's place
    assert s.CHIP_PAST_YEAR == "ရက်လွန်နေပါသည်။" and s.ENGLISH.CHIP_PAST_YEAR == "Overdue"
    repo.set_special_rate(loan.id, True, "Test")
    special = repo.get_loan(loan.id)
    assert loan_chips(special, TODAY)[0] == red and loan_chips(special, TODAY)[1][1] == "renew"
    lost = shop.add_loan(OLD, 455_000, code="B-2", name="U Ba")
    with_loan(repo, lost)
    assert loan_chips(repo.get_loan(lost.id), TODAY) == [(s.CHIP_REPORTED_LOST.format(number="LR-1"), "danger"), red]
    gone = shop.add_loan(OLD, 455_000, code="B-3", name="U Chit")
    repo.forfeit_loans([gone.id], today=TODAY)
    assert loan_chips(repo.get_loan(gone.id), TODAY) == [(s.CHIP_FORFEITED, "danger")]
    young = shop.add_loan(NEW, 455_000, code="D-1", name="Customer 1")
    assert loan_chips(young, TODAY) == [(s.CHIP_ACTIVE, "active")]
    # On screen: the Counter's card and its loan, and the loan's page in History and Admin
    shop.find(loan)
    assert s.CHIP_PAST_YEAR in texts_on(shop.window) and s.CHIP_ACTIVE not in texts_on(shop.window)
    history = shop.open_tab(4)
    history.open_loan(loan.id)
    shop.settle()
    assert s.CHIP_PAST_YEAR in texts_on(shop.window)


# ------------------------------------------------------------ Admin → Screens → Words


def test_admin_has_burmese_or_english_from_the_next_start_and_burmese_first(shop):
    admin = shop.open_tab(3)
    admin.show_section("screens")
    section = admin.screens
    shop.settle()
    assert shop.repo.words() == WORDS_BURMESE  # when not set
    assert section.words_row.current() == WORDS_BURMESE
    assert section.words_now.text() == "Now Burmese."
    section.words_row.buttons[WORDS_ENGLISH].click()
    assert shop.repo.words() == WORDS_ENGLISH
    assert section.words_now.text() == "Now Burmese. English from the next start."
    assert shop.window.tab_bar.tabText(0) == "ကောင်တာ"  # nothing changes until then
    assert WORDS not in {entry.what for entry in shop.repo.audit_entries()}  # about this computer
    assert WORDS in KEPT_ON_RESTORE
    with pytest.raises(InvalidInput):
        shop.repo.remember(WORDS, "french")
    section.words_row.buttons[WORDS_BURMESE].click()
    assert section.words_now.text() == "Now Burmese."


def test_the_app_starts_in_the_words_admin_picked(tmp_path, qapp):
    db_path = tmp_path / "pawnshop.db"
    conn = db.connect(db_path)
    Repo(conn).remember(WORDS, WORDS_ENGLISH)
    conn.close()
    assert app_size.saved_setting(db_path, WORDS) == WORDS_ENGLISH  # read before the app opens it
    assert app_size.saved_setting(tmp_path / "none.db", WORDS) is None and not (tmp_path / "none.db").exists()
    from pawnshop import app as app_module

    conn = db.connect(db_path)
    Repo(conn).set_password(*security.hash_password("1234"), "Set for the test")  # or it opens on Admin
    conn.close()
    startup = None
    try:
        startup = app_module.Startup(db_path, sample=False)
        end = time.monotonic() + 10
        while startup.window is None and not startup.failed:
            assert time.monotonic() < end, "timed out"
            qapp.processEvents()
            time.sleep(.005)
        shown, first_tab = s.words_shown, startup.window.tab_bar.tabText(0)
    finally:  # what it started is closed, whatever happened (a window left open spoils the tests after)
        if startup is not None:
            startup.intro.finish()
            for window in (startup.window, startup.boss):
                if window is not None:
                    window.close()
            if startup.conn is not None:
                startup.conn.close()
            qapp.processEvents()
        s.use_words(WORDS_BURMESE)
    assert (shown, first_tab) == (WORDS_ENGLISH, "Counter")
    assert s.TAB_COUNTER == "ကောင်တာ"


@pytest.mark.parametrize("size", [(1366, 690), LAPTOP], ids=lambda size: f"{size[0]}x{size[1]}")
def test_nothing_is_cut_off_on_any_tab_in_english_either(tmp_path, qapp, size):
    from test_app_size import every_tab

    s.use_words(WORDS_ENGLISH)
    shop = None
    try:
        shop = Shop(tmp_path, qapp)
        shop.window.resize(*size)
        shop.settle()
        found = every_tab(shop)
        assert {state: problems for state, problems in found.items() if problems} == {}
    finally:
        if shop is not None:
            shop.close()
        s.use_words(WORDS_BURMESE)
