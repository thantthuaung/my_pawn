# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Lost receipts (spec 3.10, 6.7): find the loan of a customer who lost the receipt,
and follow them with a case only when the shop wants to.

Not behind the password. Three pages: "Find a loan without the receipt" (the tab opens
on it), the cases, and one case. The search shows every loan that may be the
customer's, a batch of cards at a time; "Start a case" starts one, with that loan or
none. A case keeps a come-back date and the visits, and while it is open with its
loan, the Counter takes no money for that receipt. The shop checks the proof on
paper; redeeming without the receipt and closing as not found ask for the password
in place. The look follows design/mockup/lost_receipts.html.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from pawnshop import calc
from pawnshop.lost import Candidate, Match, candidates, possible_matches
from pawnshop.repo import (
    CaseStatus,
    Loan,
    LostCase,
    NewLostCase,
    NotActive,
    QuoteChanged,
    RepoError,
    Status,
    Told,
    case_number,
    clean_text,
)
from pawnshop.ui import icons
from pawnshop.ui import strings as s
from pawnshop.ui.counter import bold
from pawnshop.ui.date_picker import DateInput
from pawnshop.ui.boss_check import ASK, PASSWORD, BossOk
from pawnshop.ui.lock import password_box, password_problem
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import (
    ACCENT,
    SECONDARY,
    TONES,
    Batches,
    ButtonRow,
    Card,
    Chip,
    ClickableCard,
    MoneyInput,
    Notice,
    RichButton,
    Row,
    Tile,
    button,
    clear_layout,
    field,
    label,
    message,
    page_scroll,
    rich,
    set_message,
    set_prop,
    tab_after,
    tabular,
)

log = logging.getLogger("pawnshop")

FIND, LIST, CASE = 0, 1, 2
COME_BACK_DAYS = 7  # "come back on" starts a week from today
SEARCH_PAUSE_MS = 200  # the search runs once typing pauses
MATCH_BATCH = 10  # match cards made at once: tall cards, about three on screen (30 took half a second)
CARD_WIDTH, CARD_GAP = 360, 14  # case cards: at least this wide, as many in a row as fit
CASE_CHIPS = {
    CaseStatus.SEARCHING: "info",
    CaseStatus.FOUND: "warning",
    CaseStatus.PROOF: "success",
    CaseStatus.REDEEMED: "done",
    CaseStatus.RECEIPT_FOUND: "done",
    CaseStatus.NOT_FOUND: "done",
    CaseStatus.MARKED: "done",
}
IDLE, EDIT, REDEEM, RECEIPT_FOUND, NOT_FOUND, DONE = "idle", "edit", "redeem", "receipt_found", "not_found", "done"

fd = calc.format_date
ks = calc.format_ks


def _folded(text: str) -> str:
    return clean_text(text).casefold()


def _line(placeholder: str = "") -> QLineEdit:
    box = QLineEdit()
    box.setPlaceholderText(placeholder)
    return box


def _note_box(placeholder: str, lines: int) -> QPlainTextEdit:
    box = QPlainTextEdit()
    box.setPlaceholderText(placeholder)
    box.setTabChangesFocus(True)
    box.setFixedHeight(28 + 24 * lines)
    # Not "expanding" up and down (a text box's default): its card would then take a
    # share of a tall page's spare room, spread out between its lines.
    box.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
    return box


def _holder(layout: QVBoxLayout, width: int) -> QWidget:
    """A field of fixed width (Come back on, Password), at the left of its card."""
    holder = QWidget()
    holder.setFixedWidth(width)
    layout.setContentsMargins(0, 0, 0, 0)
    holder.setLayout(layout)
    return holder


def _two_buttons(no: str, yes: str) -> tuple[QHBoxLayout, object, object]:
    """[Go back] [Yes ...], side by side like the inline confirms."""
    row = QHBoxLayout()
    row.setSpacing(10)
    no_button, yes_button = button(no), button(yes, "primary")
    for widget in (no_button, yes_button):
        widget.setProperty("variant", "tall")
    row.addWidget(no_button, 2)
    row.addWidget(yes_button, 3)
    return row, no_button, yes_button


def _loan_text(case: LostCase, loan: Loan | None) -> str:
    if loan is None:
        return s.CASE_NO_LOAN if case.is_open else s.CASE_NO_LOAN_CLOSED
    return s.CASE_LOAN.format(code=s.item_label(loan), line=calc.paper_line(loan.pawn_date, loan.original_amount))


def _loan_now(loan: Loan, later_lines: tuple | list) -> str | None:
    """Now 300,000, counting from 20 Sep 2026: once the paper has more than its first line."""
    if not later_lines:
        return None
    return s.MATCH_NOW.format(amount=ks(loan.current_amount), date=fd(loan.current_start_date))


def _date_problem(box: DateInput, caption: str, today: date) -> str | None:
    """A date typed wrong, or after today (what the customer remembers)."""
    if box.edit.text().strip() and box.value() is None:
        return s.DATE_NEEDED.format(field=caption)
    if box.value() is not None and box.value() > today:
        return s.CASE_DATE_FUTURE.format(field=caption)
    return None


def _come_back_problem(box: DateInput, today: date) -> str | None:
    if box.value() is None:
        return s.DATE_NEEDED.format(field=s.COME_BACK_ON)
    if box.value() < today:
        return s.COME_BACK_PAST
    return None


# ------------------------------------------------------------ pieces


class CaseCard(ClickableCard):
    """One case in the list: its number and state, who, the item, the loan, and when they come back."""

    def __init__(self, case: LostCase, loan: Loan | None, today: date):
        super().__init__("caseCard")
        self.case_id = case.id
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 18, 18, 18)
        layout.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(label(case.number, "caseNumber"))
        top.addStretch()
        top.addWidget(Chip(s.CASE_STATUS[case.status], CASE_CHIPS[case.status]))
        layout.addLayout(top)
        who = QVBoxLayout()
        who.setSpacing(2)
        who.addWidget(label(case.customer_name, "caseName", wrap=True))
        who.addWidget(label(case.address, "caseAddress", wrap=True))
        if case.item_note:
            who.addWidget(label(s.CASE_ITEM.format(item=case.item_note), "caseAddress", wrap=True))
        layout.addLayout(who)
        layout.addWidget(tabular(label(_loan_text(case, loan), "caseLoan", wrap=True)))
        layout.addStretch()
        foot = QFrame()
        foot.setObjectName("caseFoot")
        row = QHBoxLayout(foot)
        row.setContentsMargins(0, 10, 0, 0)
        row.setSpacing(6)
        row.addWidget(label(s.CASE_OPENED.format(date=s.stamp_day(case.opened_at)), "caseOpened"))
        row.addStretch()
        text, due = s.case_next_text(case, today)
        self.next_label = label(text, "caseNext")
        self.next_label.setProperty("due", due)
        row.addWidget(self.next_label)
        layout.addWidget(foot)


class MatchCard(QFrame):
    """A loan that may be the customer's, the details that match, and its button: "Start a
    case" (Find a loan) or "This is the loan" (a case looking for its loan)."""

    picked = Signal(int)  # the loan id

    def __init__(self, match: Match, button_text: str, chosen: bool = False):
        super().__init__()
        self.setObjectName("matchCard")
        loan = match.loan
        self.loan_id = loan.id
        self.button_text = button_text
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(10)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        texts.addWidget(label(s.NAME_AND_BOX.format(name=loan.customer_name, code=s.item_label(loan)), "matchName", wrap=True))
        texts.addWidget(label(loan.address, "matchAddress", wrap=True))
        top.addLayout(texts, 1)
        # Only an active loan, not in another open case, can be the one.
        if loan.status is Status.DONE:
            self.blocked = s.ALREADY_DONE
        elif loan.status is Status.FORFEITED:
            self.blocked = s.CHIP_FORFEITED
        elif loan.reported_lost:
            self.blocked = s.IN_CASE.format(number=loan.lost_case_number)
        else:
            self.blocked = None
        if self.blocked and loan.status is not Status.ACTIVE:
            top.addWidget(Chip(self.blocked, "done"), 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)
        first = calc.paper_line(loan.pawn_date, loan.original_amount)
        layout.addWidget(tabular(rich(s.MATCH_FIRST.format(line=bold(first)), "matchFirst")))
        now = _loan_now(loan, match.later_lines)
        if now:
            layout.addWidget(tabular(label(now, "matchNow", wrap=True)))
        layout.addWidget(label(loan.description, "matchItem", wrap=True))
        hits = QHBoxLayout()
        hits.setSpacing(6)
        for hit in match.hits:
            hits.addWidget(Chip(s.HITS[hit], "success"))
        hits.addStretch()
        layout.addLayout(hits)
        self.button = button(self.blocked or button_text)
        self.button.setEnabled(self.blocked is None)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignLeft)
        self.button.clicked.connect(lambda: self.picked.emit(self.loan_id))
        self.set_chosen(chosen)

    def set_chosen(self, chosen: bool) -> None:
        set_prop(self, "chosen", chosen)
        if self.blocked is None:
            self.button.setText(s.CHOSEN if chosen else self.button_text)
            set_prop(self.button, "kind", "primary" if chosen else None)


class MatchList(QWidget):
    """Every possible loan, most matching details first: a batch of cards now, the next
    as the page is scrolled, so a long list stays quick (spec 3.10)."""

    picked = Signal(int)

    def __init__(self, button_text: str):
        super().__init__()
        self.button_text = button_text
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.layout_.setSpacing(10)
        self.cards: list[MatchCard] = []
        self.chosen: int | None = None
        self.batches: Batches | None = None

    def scrolls_in(self, area: QScrollArea) -> None:
        """The page's scroll area, which asks for more cards as it is scrolled."""
        self.batches = Batches(area, self._card, lambda card, _: self.layout_.addWidget(card), batch=MATCH_BATCH)

    def set_matches(self, matches: list[Match]) -> None:
        clear_layout(self.layout_)
        self.cards = []
        self.batches.reset(matches)

    def _card(self, match: Match) -> MatchCard:
        card = MatchCard(match, self.button_text, match.loan.id == self.chosen)
        card.picked.connect(self.picked)
        self.cards.append(card)
        return card

    def choose(self, loan_id: int | None) -> None:
        self.chosen = loan_id
        for card in self.cards:
            card.set_chosen(card.loan_id == loan_id)


class TickBox(RichButton):
    """A tick box with its sentence; the whole row can be clicked."""

    def __init__(self, text: str):
        super().__init__("checkRow")
        self.setCheckable(True)
        self.inside.setContentsMargins(14, 12, 14, 12)
        self.inside.setSpacing(12)
        self.box = self.add(label())
        self.sentence = self.add(label(text, "tickText", wrap=True), 1)
        self.toggled.connect(self._show_tick)
        self._show_tick(False)

    def set_text(self, text: str) -> None:
        self.sentence.setText(text)

    def _show_tick(self, on: bool) -> None:
        self.box.setPixmap(icons.pixmap("box_ticked" if on else "box", ACCENT if on else SECONDARY, 22))


def _visit_item(day: str, text: str) -> QWidget:
    """• 14 Oct 2026 / Came back. Loan B-19 found. ..."""
    item = QWidget()
    row = QHBoxLayout(item)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(14)
    dot = QLabel()
    dot.setObjectName("visitDot")
    dot.setFixedSize(10, 10)
    holder = QVBoxLayout()
    holder.setContentsMargins(0, 7, 0, 0)
    holder.addWidget(dot)
    holder.addStretch()
    row.addLayout(holder)
    lines = QVBoxLayout()
    lines.setSpacing(2)
    lines.addWidget(label(day, "visitDate"))
    lines.addWidget(label(text, "visitText", wrap=True))
    row.addLayout(lines, 1)
    return item


class ToldForm:
    """Name, address, phone, the item and what they remember: the boxes Find a loan and
    Edit the case both use."""

    def __init__(self, store: Store, phone: bool):
        self.name_input = _line(s.NAME_PLACEHOLDER)
        self.address_input = _line(s.ADDRESS_PLACEHOLDER)
        self.phone_input = _line(s.PHONE_PLACEHOLDER) if phone else None
        self.item_input = _line(s.ITEM_PLACEHOLDER)
        self.date_input = DateInput(None, today=store.today)
        self.amount_input = MoneyInput()
        self.amount_input.setPlaceholderText("455,000")
        self.renew_date_input = DateInput(None, today=store.today)
        self.renew_date_input.edit.setPlaceholderText(s.RENEW_DATE_PLACEHOLDER)
        self.new_amount_input = MoneyInput()
        self.new_amount_input.setPlaceholderText(s.NEW_AMOUNT_PLACEHOLDER)

    def who_grid(self) -> QGridLayout:
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(14)
        grid.addLayout(field(s.CASE_NAME, self.name_input), 0, 0)
        grid.addLayout(field(s.CASE_ADDRESS, self.address_input), 0, 1)
        if self.phone_input is not None:
            grid.addLayout(field(s.CASE_PHONE, self.phone_input), 1, 0)
            grid.addLayout(field(s.ITEM_NOTE, self.item_input), 1, 1)
        else:
            grid.addLayout(field(s.ITEM_NOTE, self.item_input), 1, 0, 1, 2)
        for column in range(2):
            grid.setColumnStretch(column, 1)
        return grid

    def told_grid(self) -> QGridLayout:
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(14)
        grid.addLayout(field(s.TOLD_ORIGINAL_DATE, self.date_input), 0, 0)
        grid.addLayout(field(s.TOLD_ORIGINAL_AMOUNT, self.amount_input), 0, 1)
        grid.addLayout(field(s.TOLD_RENEW_DATE, self.renew_date_input), 1, 0)
        grid.addLayout(field(s.TOLD_NEW_AMOUNT, self.new_amount_input), 1, 1)
        for column in range(2):
            grid.setColumnStretch(column, 1)
        return grid

    def told(self) -> Told:
        return Told(
            original_date=self.date_input.value(),
            original_amount=self.amount_input.value() or None,
            renew_date=self.renew_date_input.value(),
            new_amount=self.new_amount_input.value() or None,
        )

    def boxes(self) -> list[QLineEdit]:
        return [box for box in (self.name_input, self.address_input, self.phone_input, self.item_input) if box]

    def clear(self) -> None:
        for box in (*self.boxes(), self.amount_input, self.new_amount_input):
            box.clear()
        for box in (self.date_input, self.renew_date_input):
            box.clear()

    def fill(self, case: LostCase) -> None:
        self.name_input.setText(case.customer_name)
        self.address_input.setText(case.address)
        if self.phone_input is not None:
            self.phone_input.setText(case.phone or "")
        self.item_input.setText(case.item_note or "")
        told = case.told
        for box, day in ((self.date_input, told.original_date), (self.renew_date_input, told.renew_date)):
            if day:
                box.set_value(day)
            else:
                box.clear()
        self.amount_input.set_value(told.original_amount)
        self.new_amount_input.set_value(told.new_amount)

    def problem(self, today: date) -> str | None:
        """Name and address are needed; remembered dates are real and not after today."""
        if not self.name_input.text().strip() or not self.address_input.text().strip():
            return s.NEEDS_NAME_ADDRESS
        return _date_problem(self.date_input, s.ENGLISH.TOLD_ORIGINAL_DATE, today) or _date_problem(
            self.renew_date_input, s.ENGLISH.TOLD_RENEW_DATE, today  # inside an English sentence
        )

    def changed_signals(self) -> list:
        """Whatever is typed: the search runs again."""
        signals = [box.textEdited for box in (self.name_input, self.address_input, self.item_input)]
        signals += [box.value_changed for box in (self.amount_input, self.new_amount_input)]
        signals += [box.edit.textChanged for box in (self.date_input, self.renew_date_input)]
        return signals


# ------------------------------------------------------------ the screen


class LostReceiptsScreen(QWidget):
    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.list_key = "due"
        self.cards: list[CaseCard] = []
        self._columns = 0
        self._candidates: list[Candidate] | None = None  # every loan, while a search is on screen
        self.start_loan: int | None = None  # Find a loan: the loan a case is being started for
        self.starting = False  # the Start a case box is open
        self.case: LostCase | None = None  # the case on screen
        self.mode = IDLE  # what the case's right column shows
        self.redeem_total: int | None = None
        self.search_timer = QTimer(self)
        self.search_timer.setSingleShot(True)
        self.search_timer.setInterval(SEARCH_PAUSE_MS)

        self.pages = QStackedWidget()
        self.find_scroll = page_scroll(self._build_find())
        self.find_matches.scrolls_in(self.find_scroll)
        self.list_scroll = page_scroll(self._build_list())
        self.case_batches = Batches(self.list_scroll, self._case_card, self._place_card)
        self.case_batches.added.connect(lambda: tab_after(self.search_input, self.cards))
        self.case_scroll = page_scroll(self._build_case())
        self.case_matches.scrolls_in(self.case_scroll)
        for page in (self.find_scroll, self.list_scroll, self.case_scroll):
            self.pages.addWidget(page)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.pages)

        self.search_timer.timeout.connect(self._update_find_matches)
        store.lost_changed.connect(self._data_changed)
        store.loans_changed.connect(self._data_changed)
        store.day_changed.connect(self._data_changed)
        self.show_find()

    @staticmethod
    def _page() -> tuple[QWidget, QVBoxLayout]:
        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(32, 24, 32, 48)
        page.setSpacing(20)
        return content, page

    @staticmethod
    def _back_row(page: QVBoxLayout, text: str) -> object:
        back = button(text, icon="chevron_left")
        row = QHBoxLayout()
        row.addWidget(back)
        row.addStretch()
        page.addLayout(row)
        return back

    # =========================================================== find a loan

    def _build_find(self) -> QWidget:
        content, page = self._page()
        header = QHBoxLayout()
        header.setSpacing(12)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        heading.addWidget(label(s.LOST_TITLE, "pageTitle"))
        heading.addWidget(label(s.LOST_HINT, "pageHint", wrap=True))
        header.addLayout(heading, 1)
        self.cases_button = button(s.CASES, icon="tray")
        self.cases_button.setProperty("variant", "tall")
        header.addWidget(self.cases_button, 0, Qt.AlignmentFlag.AlignBottom)
        page.addLayout(header)

        columns = QHBoxLayout()
        columns.setSpacing(20)
        left = QVBoxLayout()
        left.setSpacing(20)
        form = Card(s.FIND_LOAN_TITLE, s.FIND_LOAN_HINT)
        form.body.setSpacing(16)
        self.find_form = ToldForm(self.store, phone=False)
        form.body.addLayout(self.find_form.who_grid())
        remembers = QVBoxLayout()
        remembers.setSpacing(2)
        remembers.setContentsMargins(0, 4, 0, 0)
        remembers.addWidget(label(s.REMEMBERS_TITLE, "h2"))
        remembers.addWidget(label(s.REMEMBERS_HINT, "fieldHint", wrap=True))
        form.body.addLayout(remembers)
        form.body.addLayout(self.find_form.told_grid())
        self.clear_button = button(s.CLEAR_SEARCH, "link")
        form.body.addWidget(self.clear_button, 0, Qt.AlignmentFlag.AlignLeft)
        left.addWidget(form)
        left.addWidget(self._build_start())
        left.addStretch()
        columns.addLayout(left, 11)

        matches = Card(s.POSSIBLE_LOANS, s.MATCHES_HINT)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.match_count = label("", "secondaryStrong", wrap=True)
        top.addWidget(self.match_count, 1, Qt.AlignmentFlag.AlignVCenter)
        self.no_loan_button = button(s.START_CASE_NO_LOAN)
        top.addWidget(self.no_loan_button, 0, Qt.AlignmentFlag.AlignVCenter)
        matches.body.addLayout(top)
        self.matches_note = label("", "listEmpty", wrap=True)
        self.matches_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        matches.body.addWidget(self.matches_note)
        self.find_matches = MatchList(s.START_CASE)
        matches.body.addWidget(self.find_matches)
        columns.addWidget(matches, 10, Qt.AlignmentFlag.AlignTop)
        page.addLayout(columns)
        page.addStretch()

        for signal in self.find_form.changed_signals():
            signal.connect(lambda *_: self.search_timer.start())
        for box in self.find_form.boxes():
            box.textEdited.connect(self.start_error.hide)
        self.cases_button.clicked.connect(self.show_list)
        self.clear_button.clicked.connect(self.clear_find)
        self.find_matches.picked.connect(self.start_case)
        self.no_loan_button.clicked.connect(lambda: self.start_case(None))
        return content

    def _build_start(self) -> Card:
        """Start a case: for the loan chosen, or none; the phone and when they come back."""
        self.start_card = Card(s.START_CASE, object_name="stepCard")  # the title gets the case number
        self.start_card.body.setSpacing(14)
        self.start_text = label("", "caseText", wrap=True)
        self.start_card.body.addWidget(self.start_text)
        self.phone_input = _line(s.PHONE_PLACEHOLDER)
        self.come_back_input = DateInput(None, today=self.store.today)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        top = Qt.AlignmentFlag.AlignTop
        grid.addLayout(field(s.CASE_PHONE, self.phone_input), 0, 0, top)
        come_back = field(s.COME_BACK_ON, self.come_back_input)
        come_back.addWidget(label(s.COME_BACK_HINT, "fieldHint", wrap=True))
        grid.addLayout(come_back, 0, 1, top)
        for column in range(2):
            grid.setColumnStretch(column, 1)
        self.start_card.body.addLayout(grid)
        self.start_error = message("", "danger")
        self.start_error.hide()
        self.start_card.body.addWidget(self.start_error)
        buttons, self.start_cancel, self.save_case_button = _two_buttons(s.CANCEL, "")
        self.start_card.body.addLayout(buttons)
        self.start_card.hide()
        self.start_cancel.clicked.connect(self.cancel_start)
        self.save_case_button.clicked.connect(self.save_case)
        self.phone_input.returnPressed.connect(self.save_case)
        return self.start_card

    def show_find(self) -> None:
        """The tab's first page: the search, as it was left."""
        self.case = None
        self.mode = IDLE
        self._candidates = candidates(self.store.repo)
        self._update_find_matches()
        self._show_cases_button()
        self.pages.setCurrentIndex(FIND)

    def _show_cases_button(self) -> None:
        today = self.store.today()
        self.cases_button.setText(f" {s.cases_button(len(self.store.repo.lost_cases_due(today)))}")

    def clear_find(self) -> None:
        self.find_form.clear()
        self.cancel_start()
        self._update_find_matches()
        self.find_form.name_input.setFocus()

    def _update_find_matches(self) -> None:
        self.search_timer.stop()
        form = self.find_form
        found = possible_matches(
            form.name_input.text(), form.address_input.text(), form.told(), self._candidates or [], form.item_input.text(),
        )
        if self.start_loan is not None and self.start_loan not in {m.loan.id for m in found or []}:
            self.cancel_start()  # its loan no longer in the list
        self.find_matches.chosen = self.start_loan
        self.find_matches.set_matches(found or [])
        self.match_count.setText(s.matches_count(len(found)) if found else "")
        self.match_count.setVisible(bool(found))
        self.matches_note.setText(s.MATCHES_WAITING if found is None else s.NO_MATCHES_SEARCH)
        self.matches_note.setVisible(not found)

    def start_case(self, loan_id: int | None) -> None:
        """"Start a case" on a match, or without a loan: only when the shop wants to follow it."""
        self.start_loan = loan_id
        self.starting = True
        self.find_matches.choose(loan_id)
        number = case_number(self.store.repo.next_lost_case_number())
        self.start_card.title.setText(s.START_CASE_TITLE.format(number=number))
        self.save_case_button.setText(s.SAVE_CASE.format(number=number))
        if loan_id is None:
            self.start_text.setText(s.START_NO_LOAN)
        else:
            loan = self.store.repo.get_loan(loan_id)
            line = calc.paper_line(loan.pawn_date, loan.original_amount)
            self.start_text.setText(s.START_FOR_LOAN.format(code=s.item_label_en(loan), line=line))
        self.phone_input.clear()
        self.come_back_input.set_value(self.store.today() + timedelta(days=COME_BACK_DAYS))
        self.start_error.hide()
        self.start_card.show()
        self.phone_input.setFocus()
        QTimer.singleShot(0, lambda: self.find_scroll.ensureWidgetVisible(self.start_card, 0, 40))

    def cancel_start(self) -> None:
        self.start_loan = None
        self.starting = False
        self.find_matches.choose(None)
        self.start_card.hide()

    def save_case(self) -> None:
        today, form = self.store.today(), self.find_form
        problem = form.problem(today) or _come_back_problem(self.come_back_input, today)
        if problem:
            text = s.START_NEEDS_NAME_ADDRESS if problem == s.NEEDS_NAME_ADDRESS else problem
            set_message(self.start_error, text, "danger")
            name_missing = not form.name_input.text().strip()
            if problem == s.NEEDS_NAME_ADDRESS:
                (form.name_input if name_missing else form.address_input).setFocus()
            return
        new = NewLostCase(
            customer_name=form.name_input.text().strip(), address=form.address_input.text().strip(),
            phone=self.phone_input.text().strip() or None, told=form.told(), come_back_on=self.come_back_input.value(),
            loan_id=self.start_loan, item_note=form.item_input.text().strip() or None,
        )
        try:
            case = self.store.open_lost_case(new)
        except RepoError as error:
            set_message(self.start_error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        log.info("Opened lost-receipt case %s", case.number)
        form.clear()  # ready for the next customer
        self.cancel_start()
        self.open_case(case.id)

    # =========================================================== the cases

    def _build_list(self) -> QWidget:
        content, page = self._page()
        self.list_back = self._back_row(page, s.FIND_A_LOAN)
        self.list_back.clicked.connect(self.show_find)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        heading.addWidget(label(s.CASES_TITLE, "pageTitle"))
        heading.addWidget(label(s.CASES_HINT, "pageHint", wrap=True))
        page.addLayout(heading)

        card = Card()
        card.body.setSpacing(18)
        top = QHBoxLayout()
        top.setSpacing(12)
        self.list_tabs = ButtonRow("segment")
        top.addWidget(self.list_tabs)
        top.addStretch()
        self.search_input = _line(s.CASE_SEARCH)
        self.search_input.setClearButtonEnabled(True)
        self.search_input.setFixedWidth(400)  # the hint in full, beside the clear button
        top.addWidget(self.search_input)
        card.body.addLayout(top)
        self.list_empty = label("", "listEmpty")
        self.list_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.list_empty)
        self.grid = QGridLayout()
        self.grid.setSpacing(CARD_GAP)
        card.body.addLayout(self.grid)
        page.addWidget(card)
        page.addStretch()

        self.list_tabs.changed.connect(self._list_chosen)
        self.search_input.textChanged.connect(self._fill_list)
        return content

    def what_is_open(self) -> list[str]:
        """What starting the app again would lose (Admin → Screens → App size, 11 Dec 2026)."""
        form = self.find_form
        typed = any(box.text().strip() for box in (*form.boxes(), form.amount_input, form.new_amount_input,
                                                  form.date_input.edit, form.renew_date_input.edit))
        if (typed or self.start_card.isVisibleTo(self) or self.mode not in (IDLE, DONE)
                or self.visit_note.toPlainText().strip()):
            return [s.OPEN_LOST]
        return []

    def show_list(self) -> None:
        self.case = None
        self.mode = IDLE
        self._fill_list()
        self.pages.setCurrentIndex(LIST)

    def _list_chosen(self, key: str) -> None:
        self.list_key = key
        self._fill_list()

    def lists(self) -> dict[str, list[LostCase]]:
        """Due back today (overdue too), Open (soonest come-back date first), Closed (newest first)."""
        today = self.store.today()
        cases = self.store.repo.lost_cases()
        return {
            "due": sorted((c for c in cases if c.due(today)), key=lambda c: (c.come_back_on, c.id)),
            "open": sorted((c for c in cases if c.is_open), key=lambda c: (c.come_back_on, c.id)),
            "closed": sorted((c for c in cases if not c.is_open), key=lambda c: (c.closed_at, c.id), reverse=True),
        }

    def _fill_list(self) -> None:
        today, lists = self.store.today(), self.lists()
        self.list_tabs.set_options([(key, s.case_list_label(key, len(found))) for key, found in lists.items()], self.list_key)
        text = _folded(self.search_input.text())
        shown = [
            case for case in lists[self.list_key]
            if not text or text in _folded(f"{case.number} {case.customer_name} {case.address} {case.item_note or ''}")
        ]
        clear_layout(self.grid)
        self.cards = []
        self._columns = 0
        self._place_cards()
        self.case_batches.reset(shown)  # a batch of cards now, more as the page is scrolled
        if text:
            empty = s.NO_CASES_MATCH.format(text=self.search_input.text().strip())
        else:
            empty = s.NO_CASES_DUE if self.list_key == "due" else s.NO_CASES
        self.list_empty.setText(empty)
        self.list_empty.setVisible(not shown)

    def _case_card(self, case: LostCase) -> CaseCard:
        card = CaseCard(case, self.store.repo.get_loan(case.loan_id) if case.loan_id else None, self.store.today())
        card.clicked.connect(lambda case_id=card.case_id: self.open_case(case_id))
        self.cards.append(card)
        return card

    def _place_card(self, card: CaseCard, index: int) -> None:
        self.grid.addWidget(card, index // self._columns, index % self._columns)

    def _column_count(self) -> int:
        width = self.list_scroll.viewport().width() - 64 - 48  # the page's and the card's padding
        return max(1, (width + CARD_GAP) // (CARD_WIDTH + CARD_GAP))

    def _place_cards(self) -> None:
        """As many cards in a row as fit, each at least CARD_WIDTH wide (the mockup's grid)."""
        columns = self._column_count()
        if columns == self._columns:
            return
        while self.grid.count():
            self.grid.takeAt(0)  # the cards stay; they are put back below
        for index, card in enumerate(self.cards):
            self.grid.addWidget(card, index // columns, index % columns)
        for column in range(max(columns, self._columns)):
            self.grid.setColumnStretch(column, 1 if column < columns else 0)
            self.grid.setColumnMinimumWidth(column, CARD_WIDTH if column < columns else 0)
        self._columns = columns

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._place_cards()

    # =========================================================== one case

    def _build_case(self) -> QWidget:
        content, page = self._page()
        self._back_row(page, s.ALL_CASES).clicked.connect(self.show_list)
        heading = QVBoxLayout()
        heading.setSpacing(6)
        title = QHBoxLayout()
        title.setSpacing(12)
        self.case_title = label("", "pageTitle", wrap=True)
        title.addWidget(self.case_title)
        self.case_chip = Chip(size="medium")
        title.addWidget(self.case_chip, 0, Qt.AlignmentFlag.AlignVCenter)
        title.addStretch()
        heading.addLayout(title)
        self.case_meta = label("", "caseMeta", wrap=True)
        heading.addWidget(self.case_meta)
        page.addLayout(heading)

        columns = QHBoxLayout()
        columns.setSpacing(20)
        left = QVBoxLayout()
        left.setSpacing(20)
        left.addWidget(self._build_told())
        left.addWidget(self._build_loan())
        visits = Card(s.VISITS_TITLE)
        self.visits_layout = QVBoxLayout()
        self.visits_layout.setSpacing(12)
        visits.body.addLayout(self.visits_layout)
        left.addWidget(visits)
        left.addStretch()
        columns.addLayout(left, 7)

        right = QVBoxLayout()
        right.setSpacing(20)
        for card in (
            self._build_next(), self._build_visit(), self._build_other(), self._build_found(),
            self._build_not_found(), self._build_edit(), self._build_redeem(), self._build_done(),
            self._build_closed(),
        ):
            right.addWidget(card)
        right.addStretch()
        columns.addLayout(right, 6)
        page.addLayout(columns)
        return content

    def _build_told(self) -> Card:
        card = Card()
        top = QHBoxLayout()
        top.setSpacing(12)
        top.addWidget(label(s.TOLD_TITLE, "h2"), 1)
        self.edit_button = button(s.EDIT_CASE)
        self.edit_button.setProperty("variant", "compact")
        top.addWidget(self.edit_button, 0, Qt.AlignmentFlag.AlignVCenter)
        card.body.addLayout(top)
        who = QVBoxLayout()
        who.setSpacing(2)
        self.told_name = label("", "toldName", wrap=True)
        self.told_address = label("", "caseAddress", wrap=True)
        who.addWidget(self.told_name)
        who.addWidget(self.told_address)
        card.body.addLayout(who)
        tiles = QGridLayout()
        tiles.setSpacing(10)
        captions = (s.TOLD_PHONE, s.TOLD_ORIGINAL_DATE, s.TOLD_ORIGINAL_AMOUNT.removesuffix(" (Ks)"), s.TOLD_RENEW_DATE,
                    s.TOLD_NEW_AMOUNT.removesuffix(" (Ks)"), s.TOLD_ITEM)
        self.told_tiles = [Tile(caption) for caption in captions]
        for index, tile in enumerate(self.told_tiles):
            tile.setObjectName("toldTile")
            tile.layout().setContentsMargins(12, 10, 12, 10)
            tile.value.setWordWrap(True)
            tiles.addWidget(tile, index // 3, index % 3)
        for column in range(3):
            tiles.setColumnStretch(column, 1)
        card.body.addLayout(tiles)
        self.edit_button.clicked.connect(lambda: self._set_mode(EDIT))
        return card

    def _build_loan(self) -> Card:
        card = Card(s.THE_LOAN)
        self.loan_box = QFrame()
        self.loan_box.setObjectName("loanBox")
        box = QVBoxLayout(self.loan_box)
        box.setContentsMargins(16, 16, 16, 16)
        box.setSpacing(6)
        self.loan_name = label("", "toldName", wrap=True)
        self.loan_address = label("", "caseAddress", wrap=True)
        self.loan_first = tabular(rich("", "matchFirst"))
        self.loan_now = tabular(label("", "caseAddress", wrap=True))
        self.loan_item = label("", "matchItem", wrap=True)
        for widget in (self.loan_name, self.loan_address, self.loan_first, self.loan_now, self.loan_item):
            box.addWidget(widget)
        card.body.addWidget(self.loan_box)
        self.block_note = Notice("danger", icon="lock", size="small")
        self.block_note.set(s.BLOCK_NOTE, "danger")
        card.body.addWidget(self.block_note)
        self.redeemed_note = Notice("neutral", size="small")
        card.body.addWidget(self.redeemed_note)
        self.case_matches_title = label(s.CASE_MATCHES, "caseText", wrap=True)
        card.body.addWidget(self.case_matches_title)
        self.case_no_matches = label(s.NO_MATCHES_CASE, "listEmpty", wrap=True)
        self.case_no_matches.setAlignment(Qt.AlignmentFlag.AlignCenter)
        card.body.addWidget(self.case_no_matches)
        self.case_matches = MatchList(s.THIS_IS_THE_LOAN)
        self.case_matches.picked.connect(self.link)
        card.body.addWidget(self.case_matches)
        self.no_loan_closed = label(s.NO_LOAN_LINKED, "secondary", wrap=True)
        card.body.addWidget(self.no_loan_closed)
        return card

    def _build_next(self) -> Card:
        """With its loan: when the proof has been checked on paper, redeem without the receipt."""
        self.next_card = Card(s.NEXT_REDEEM_TITLE, object_name="nextStepCard")
        self.next_card.body.setSpacing(12)
        self.next_card.body.addWidget(label(s.NEXT_REDEEM_TEXT, "caseText", wrap=True))
        self.redeem_button = button(s.REDEEM_NO_RECEIPT, "primary", icon="lock")
        self.redeem_button.setProperty("variant", "tall")
        self.next_card.body.addWidget(self.redeem_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.redeem_button.clicked.connect(lambda: self._set_mode(REDEEM))
        return self.next_card

    def _build_visit(self) -> Card:
        self.visit_card = Card(s.VISIT_TITLE, s.VISIT_HINT)
        self.visit_note = _note_box(s.VISIT_PLACEHOLDER, 3)
        self.visit_card.body.addLayout(field(s.VISIT_NOTE, self.visit_note))
        self.visit_date = DateInput(None, today=self.store.today)
        come_back = field(s.COME_BACK_ON, self.visit_date)
        come_back.addWidget(label(s.COME_BACK_HINT, "fieldHint"))
        self.visit_card.body.addWidget(_holder(come_back, 280))
        self.visit_error = message("", "danger")
        self.visit_error.hide()
        self.visit_card.body.addWidget(self.visit_error)
        self.save_visit_button = button(s.SAVE_VISIT)
        self.save_visit_button.setProperty("variant", "tall")
        self.visit_card.body.addWidget(self.save_visit_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.visit_note.textChanged.connect(self.visit_error.hide)
        self.save_visit_button.clicked.connect(self.save_visit)
        return self.visit_card

    def _build_other(self) -> Card:
        self.other_card = Card(s.OTHER_TITLE)
        found = QHBoxLayout()
        found.setSpacing(10)
        found.addWidget(label(s.RECEIPT_FOUND_TEXT, "caseText", wrap=True), 1)
        self.receipt_found_button = button(s.RECEIPT_FOUND)
        found.addWidget(self.receipt_found_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.other_card.body.addLayout(found)
        self.not_found_row = QFrame()
        self.not_found_row.setObjectName("ruleAbove")
        row = QHBoxLayout(self.not_found_row)
        row.setContentsMargins(0, 14, 0, 0)
        row.setSpacing(10)
        row.addWidget(label(s.NOT_FOUND_TEXT, "caseText", wrap=True), 1)
        self.not_found_button = button(s.CLOSE_NOT_FOUND, icon="lock", icon_size=16)
        row.addWidget(self.not_found_button, 0, Qt.AlignmentFlag.AlignVCenter)
        self.other_card.body.addWidget(self.not_found_row)
        self.receipt_found_button.clicked.connect(lambda: self._set_mode(RECEIPT_FOUND))
        self.not_found_button.clicked.connect(lambda: self._set_mode(NOT_FOUND))
        return self.other_card

    def _build_found(self) -> Card:
        """Cancel lost receipt (spec 3.10): the receipt's first line checked, why, and the boss's OK
        (the block on the Counter also protects a receipt that was stolen, not lost)."""
        self.found_card = Card(s.FOUND_QUESTION, object_name="stepCard")  # the title gets the case number
        self.found_card.body.setSpacing(12)
        self.found_text = label("", "caseText", wrap=True)
        self.found_card.body.addWidget(self.found_text)
        self.found_tick = TickBox("")
        self.found_card.body.addWidget(self.found_tick)
        self.found_reason = _line()
        self.found_card.body.addWidget(_holder(field(s.FOUND_REASON, self.found_reason), 420))
        self.found_password = self._password_field(self.found_card)
        self.found_error = message("", "danger")
        self.found_error.hide()
        self.found_card.body.addWidget(self.found_error)
        self.found_ok = BossOk(self.store, self.confirm_receipt_found, password_widgets=[self.found_password.holder])
        self.found_card.body.addWidget(self.found_ok.panel)
        buttons, self.found_no, self.found_yes = _two_buttons(s.GO_BACK, s.YES_RECEIPT_FOUND)
        self.found_card.body.addLayout(buttons)
        self.found_no.clicked.connect(lambda: self._set_mode(IDLE))
        self.found_yes.clicked.connect(self.confirm_receipt_found)
        self.found_tick.toggled.connect(self.found_error.hide)
        self.found_reason.textEdited.connect(self.found_error.hide)
        self.found_password.returnPressed.connect(self.confirm_receipt_found)
        self.found_password.textEdited.connect(self.found_error.hide)
        return self.found_card

    def _password_field(self, card: Card) -> QLineEdit:
        box = password_box()
        box.holder = _holder(field(s.PASSWORD, box), 320)  # hidden once the boss has a phone
        card.body.addWidget(box.holder)
        return box

    def _build_not_found(self) -> Card:
        self.not_found_card = Card(s.NOT_FOUND_QUESTION, object_name="stepCard")  # the title gets the case number
        self.not_found_card.body.setSpacing(12)
        self.not_found_detail = label(s.NOT_FOUND_DETAIL, "caseText", wrap=True)
        self.not_found_card.body.addWidget(self.not_found_detail)
        self.not_found_password = self._password_field(self.not_found_card)
        self.not_found_error = message("", "danger")
        self.not_found_error.hide()
        self.not_found_card.body.addWidget(self.not_found_error)
        # Once the boss has a phone (spec 6.12): asked on it, in place of the password.
        self.not_found_ok = BossOk(self.store, self.confirm_not_found,
                                   password_widgets=[self.not_found_password.holder])
        self.not_found_card.body.addWidget(self.not_found_ok.panel)
        buttons, self.not_found_no, self.not_found_yes = _two_buttons(s.GO_BACK, s.CLOSE_NOT_FOUND)
        self.not_found_card.body.addLayout(buttons)
        self.not_found_no.clicked.connect(lambda: self._set_mode(IDLE))
        self.not_found_yes.clicked.connect(self.confirm_not_found)
        self.not_found_password.returnPressed.connect(self.confirm_not_found)
        self.not_found_password.textEdited.connect(self.not_found_error.hide)
        return self.not_found_card

    def _build_edit(self) -> Card:
        """Edit the case: what the customer told us, and the come-back date. No password."""
        self.edit_card = Card(s.EDIT_CASE_TITLE, s.EDIT_CASE_HINT, object_name="stepCard")
        self.edit_card.body.setSpacing(16)
        self.edit_form = ToldForm(self.store, phone=True)
        self.edit_card.body.addLayout(self.edit_form.who_grid())
        self.edit_card.body.addLayout(self.edit_form.told_grid())
        self.edit_come_back = DateInput(None, today=self.store.today)
        self.edit_card.body.addWidget(_holder(field(s.COME_BACK_ON, self.edit_come_back), 280))
        self.edit_error = message("", "danger")
        self.edit_error.hide()
        self.edit_card.body.addWidget(self.edit_error)
        buttons, self.edit_no, self.edit_yes = _two_buttons(s.CANCEL, s.SAVE_CHANGES)
        self.edit_card.body.addLayout(buttons)
        self.edit_no.clicked.connect(lambda: self._set_mode(IDLE))
        self.edit_yes.clicked.connect(self.save_edit)
        for box in self.edit_form.boxes():
            box.textEdited.connect(self.edit_error.hide)
        return self.edit_card

    def _build_redeem(self) -> Card:
        self.redeem_card = Card(object_name="stepCard")
        heading = QHBoxLayout()
        heading.setSpacing(10)
        heading.addWidget(label(s.REDEEM_NO_RECEIPT, "h2"), 1)
        heading.addWidget(Chip(s.REDEEM_SAME, "neutral"), 0, Qt.AlignmentFlag.AlignVCenter)
        self.redeem_card.body.addLayout(heading)
        rows = QVBoxLayout()
        rows.setSpacing(0)
        self.r_loan = Row(s.ROW_LOAN)
        self.r_from = Row(s.ROW_COUNTING_FROM)
        self.r_passed = Row(s.ROW_TIME_PASSED)
        self.r_owed = Row(s.ROW_MONTHS_OWED, emphasis="bold")
        self.r_exact = Row(s.ROW_EXACT)
        self.r_interest = Row(s.ROW_INTEREST, emphasis="big")
        self.r_amount = Row(s.ROW_LOAN_AMOUNT, emphasis="bold")
        for row in (self.r_loan, self.r_from, self.r_passed, self.r_owed, self.r_exact, self.r_interest, self.r_amount):
            rows.addWidget(row)
        self.redeem_card.body.addLayout(rows)
        self.redeem_warning = message("", "warning")
        self.redeem_warning.hide()
        self.redeem_card.body.addWidget(self.redeem_warning)
        total = QFrame()
        total.setObjectName("totalBox")
        inside = QVBoxLayout(total)
        inside.setContentsMargins(18, 18, 18, 18)
        inside.setSpacing(4)
        inside.addWidget(label(s.TOTAL_TITLE, "totalCaption"))
        amount = QHBoxLayout()
        amount.setSpacing(8)
        self.redeem_total_label = tabular(label("", "lostTotal"), spacing=98)
        amount.addWidget(self.redeem_total_label, 0, Qt.AlignmentFlag.AlignBaseline)
        amount.addWidget(label(s.KS, "lostTotalKs"), 0, Qt.AlignmentFlag.AlignBaseline)
        amount.addStretch()
        inside.addLayout(amount)
        self.redeem_card.body.addWidget(total)
        self.proof_checked_box = TickBox(s.PROOF_CHECKED)  # the shop checks the proof on paper
        self.redeem_card.body.addWidget(self.proof_checked_box)
        self.redeem_note = _note_box(s.REDEEM_NOTE_PLACEHOLDER, 2)
        self.redeem_card.body.addLayout(field(s.REDEEM_NOTE, self.redeem_note))
        self.redeem_password = self._password_field(self.redeem_card)
        self.redeem_error = message("", "danger")
        self.redeem_error.hide()
        self.redeem_card.body.addWidget(self.redeem_error)
        self.redeem_ok = BossOk(self.store, self.redeem, password_widgets=[self.redeem_password.holder])
        self.redeem_card.body.addWidget(self.redeem_ok.panel)
        buttons, self.redeem_no, self.redeem_yes = _two_buttons(s.GO_BACK, "")
        self.redeem_card.body.addLayout(buttons)
        self.redeem_no.clicked.connect(lambda: self._set_mode(IDLE))
        self.redeem_yes.clicked.connect(self.redeem)
        self.redeem_password.returnPressed.connect(self.redeem)
        self.redeem_password.textEdited.connect(self.redeem_error.hide)
        self.proof_checked_box.toggled.connect(self.redeem_error.hide)
        return self.redeem_card

    def _build_done(self) -> Card:
        self.done_card = Card()
        self.done_card.body.setSpacing(16)
        heading = QHBoxLayout()
        heading.setSpacing(12)
        heading.addWidget(icons.icon_label("check", TONES["success"], 30))
        heading.addWidget(label(s.DONE_TITLE, "resultTitle", wrap=True), 1)
        self.done_card.body.addLayout(heading)
        self.done_collected = label("", "resultText", wrap=True)
        self.done_card.body.addWidget(self.done_collected)
        fetch = QFrame()
        fetch.setObjectName("fetchBox")
        row = QHBoxLayout(fetch)
        row.setContentsMargins(22, 22, 22, 22)
        row.setSpacing(20)
        row.addWidget(icons.icon_label("package", ACCENT, 40, 1.6))
        texts = QVBoxLayout()
        texts.setSpacing(4)
        texts.addWidget(label(s.FETCH_ITEM, "fetchCaption"))
        self.done_code = label("", "fetchCode")
        texts.addWidget(self.done_code)
        row.addLayout(texts, 1)
        self.done_card.body.addWidget(fetch)
        keep = Notice("warning", size="small")
        keep.set(s.KEEP_PAWNED, "warning")
        self.done_card.body.addWidget(keep)
        self.done_papers = label("", "resultText", wrap=True)
        self.done_card.body.addWidget(self.done_papers)
        self.done_button = button(s.BACK_TO_CASES, "primary")
        self.done_button.setProperty("variant", "tall")
        self.done_card.body.addWidget(self.done_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.done_button.clicked.connect(self.show_list)
        return self.done_card

    def _build_closed(self) -> Card:
        self.closed_card = Card(s.CASE_STATUS[CaseStatus.NOT_FOUND])  # the title is set for each case
        self.closed_text = label("", "caseText", wrap=True)
        self.closed_card.body.addWidget(self.closed_text)
        return self.closed_card

    # ------------------------------------------------------------ filling a case

    def open_case(self, case_id: int) -> None:
        """Show one case (from the list, after starting one, or from the Counter's red box)."""
        self.case = self.store.repo.get_lost_case(case_id)
        self._candidates = None
        self.visit_note.clear()
        self.visit_date.set_value(self.store.today() + timedelta(days=COME_BACK_DAYS))
        self.visit_error.hide()
        self._set_mode(IDLE)
        self.pages.setCurrentIndex(CASE)
        self.case_scroll.verticalScrollBar().setValue(0)

    def _fill_case(self) -> None:
        case, repo, today = self.case, self.store.repo, self.store.today()
        loan = repo.get_loan(case.loan_id) if case.loan_id else None
        self.case_title.setText(f"{case.number} · {case.customer_name}")
        self.case_chip.set(s.CASE_STATUS[case.status], CASE_CHIPS[case.status])
        meta, due = s.case_meta(case, today)
        self.case_meta.setText(meta)
        set_prop(self.case_meta, "due", due)

        self.told_name.setText(case.customer_name)
        self.told_address.setText(case.address)
        told = case.told
        values = (
            case.phone, told.original_date and fd(told.original_date),
            told.original_amount and s.TOLD_AMOUNT.format(amount=ks(told.original_amount)),
            told.renew_date and fd(told.renew_date), told.new_amount and s.TOLD_AMOUNT.format(amount=ks(told.new_amount)),
            case.item_note,
        )
        for tile, value in zip(self.told_tiles, values):
            tile.set(value or s.UNKNOWN)
        self.edit_button.setVisible(case.is_open)

        self.loan_box.setVisible(loan is not None)
        if loan is not None:
            later = repo.later_lines().get(loan.id, [])
            self.loan_name.setText(s.NAME_AND_BOX.format(name=loan.customer_name, code=s.item_label(loan)))
            self.loan_address.setText(loan.address)
            self.loan_first.setText(s.LOAN_FIRST.format(line=bold(calc.paper_line(loan.pawn_date, loan.original_amount))))
            now = _loan_now(loan, later)
            self.loan_now.setText(now or "")
            self.loan_now.setVisible(bool(now))
            self.loan_item.setText(loan.description)
        self.block_note.setVisible(loan is not None and case.is_open)
        redeemed = case.status is CaseStatus.REDEEMED
        if redeemed:
            self.redeemed_note.set(s.REDEEMED_NOTE.format(date=s.stamp_day(case.closed_at)), "neutral")
        self.redeemed_note.setVisible(redeemed)
        self.no_loan_closed.setVisible(loan is None and not case.is_open)
        self._fill_case_matches(loan is None and case.is_open)

        clear_layout(self.visits_layout)
        total = repo.get_transaction(case.transaction_id).total_paid if case.transaction_id else None
        for step in repo.lost_steps(case.id):
            code = s.item_label_en(repo.get_loan(step.loan_id)) if step.loan_id else None  # in an English sentence
            text = s.step_text(step, case, code, total, s.IdNumber.HIDDEN)  # this tab has no password
            self.visits_layout.addWidget(_visit_item(s.stamp_day(step.at), text))

        title, text = s.closed_text(case, total) if not case.is_open else ("", "")
        self.closed_card.title.setText(title)
        self.closed_text.setText(text)
        line = calc.paper_line(loan.pawn_date, loan.original_amount) if loan else ""
        self.found_card.title.setText(s.FOUND_QUESTION.format(number=case.number))
        self.found_text.setText(
            s.FOUND_DETAIL.format(line=line, number=case.number) if loan else s.FOUND_DETAIL_NO_LOAN.format(number=case.number)
        )
        tick_text = s.FOUND_LINE_MATCHES.format(line=line) if loan else s.FOUND_HAS_RECEIPT
        self.found_tick.set_text(tick_text)
        self.not_found_card.title.setText(s.NOT_FOUND_QUESTION.format(number=case.number))

    def _fill_case_matches(self, searching: bool) -> None:
        found = []
        if searching:
            case = self.case
            if self._candidates is None:
                self._candidates = candidates(self.store.repo)
            found = possible_matches(
                case.customer_name, case.address, case.told, self._candidates, case.item_note or "",
            ) or []
        self.case_matches.set_matches(found)
        self.case_matches.setVisible(searching)
        self.case_matches_title.setVisible(searching)
        self.case_no_matches.setVisible(searching and not found)

    def _set_mode(self, mode: str) -> None:
        """The right column: the next step's card, a visit and Other, or one step's form."""
        self.mode = mode
        if mode == EDIT:
            self.edit_form.fill(self.case)
            self.edit_come_back.set_value(self.case.come_back_on)
            self.edit_error.hide()
        if mode == REDEEM:
            self.proof_checked_box.setChecked(False)
            self.redeem_note.clear()
        if mode == RECEIPT_FOUND:
            self.found_tick.setChecked(False)
            self.found_reason.setText(s.FOUND_REASON_DEFAULT)
        for box, error in ((self.redeem_password, self.redeem_error), (self.not_found_password, self.not_found_error),
                           (self.found_password, self.found_error)):
            box.clear()
            error.hide()
        for boss_ok in (self.redeem_ok, self.not_found_ok, self.found_ok):
            boss_ok.prepare()  # the password box only while no phone is added; nothing left waiting
        self.not_found_detail.setText(s.NOT_FOUND_DETAIL_PHONE if self.not_found_ok.phones() else s.NOT_FOUND_DETAIL)
        self._fill_case()
        if mode == REDEEM:
            self._fill_redeem()
        self._show_mode()
        not_found = self.not_found_yes if self.not_found_ok.phones() else self.not_found_password
        focus = {EDIT: self.edit_form.name_input, REDEEM: self.proof_checked_box, NOT_FOUND: not_found,
                 RECEIPT_FOUND: self.found_tick}.get(mode)
        if focus is not None:
            focus.setFocus()
            self.case_scroll.ensureWidgetVisible(focus, 0, 80)

    def _show_mode(self) -> None:
        case, mode = self.case, self.mode
        idle = mode == IDLE
        with_loan = case.status in (CaseStatus.FOUND, CaseStatus.PROOF)
        self.next_card.setVisible(idle and with_loan)
        self.visit_card.setVisible(idle and case.is_open)
        self.other_card.setVisible(idle and case.is_open)
        self.not_found_row.setVisible(case.status is CaseStatus.SEARCHING)
        self.found_card.setVisible(mode == RECEIPT_FOUND)
        self.not_found_card.setVisible(mode == NOT_FOUND)
        self.edit_card.setVisible(mode == EDIT)
        self.redeem_card.setVisible(mode == REDEEM)
        self.done_card.setVisible(mode == DONE)
        self.closed_card.setVisible(not case.is_open and mode != DONE)

    def _fill_redeem(self) -> None:
        """The normal redeem calculation (the Counter's), as of now."""
        loan = self.store.repo.get_loan(self.case.loan_id)
        today = self.store.today()
        quote = self.store.repo.quote_redeem(loan, today)
        owed = quote.owed
        self.r_loan.set(s.LOAN_LINE.format(code=s.item_label(loan), amount=ks(loan.current_amount),
                                           rate=calc.format_rate(loan.current_rate)))
        self.r_from.set(fd(loan.current_start_date))
        self.r_passed.set(s.time_passed(owed))
        self.r_owed.set(s.months_text(owed.months), s.months_reason(owed, loan.current_start_date))
        interest = quote.interest
        self.r_exact.set(s.AMOUNT_KS.format(amount=ks(interest.exact)), calc.interest_formula(interest))
        self.r_interest.set(s.AMOUNT_KS.format(amount=ks(interest.collected)), s.ROUNDING_RULE, chip=s.rounding_text(interest))
        self.r_amount.set(s.AMOUNT_KS.format(amount=ks(loan.current_amount)))
        self.redeem_total = quote.total
        self.redeem_total_label.setText(ks(quote.total))
        self.redeem_yes.setText(s.BUTTON_REDEEM.format(total=ks(quote.total)))
        open_jobs = self.store.repo.open_jobs_for_loan(loan.id)
        set_message(self.redeem_warning, s.RECEIPT_WITH_BOSS_WARNING if open_jobs else "", "warning")

    # ------------------------------------------------------------ the steps

    def link(self, loan_id: int) -> None:
        """"This is the loan" on a case still looking for it."""
        try:
            self.store.link_lost_case(self.case.id, loan_id)
        except RepoError as error:
            log.warning("Could not link loan %s to %s: %s", loan_id, self.case.number, error)
        self._reload_case()

    def save_visit(self) -> None:
        note = self.visit_note.toPlainText().strip()
        problem = None if note else s.VISIT_NEEDS_NOTE
        problem = problem or _come_back_problem(self.visit_date, self.store.today())
        if problem:
            set_message(self.visit_error, problem, "danger")
            (self.visit_note if not note else self.visit_date).setFocus()
            return
        try:
            self.store.add_lost_visit(self.case.id, note, self.visit_date.value())
        except RepoError as error:
            set_message(self.visit_error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        self.visit_note.clear()
        self.visit_date.set_value(self.store.today() + timedelta(days=COME_BACK_DAYS))
        self._reload_case()

    def save_edit(self) -> None:
        """Every detail as the form has it; the case's history gets the ones that changed."""
        today, form, case = self.store.today(), self.edit_form, self.case
        problem = form.problem(today)
        come_back = self.edit_come_back.value()
        if not problem and come_back is None:
            problem = s.DATE_NEEDED.format(field=s.COME_BACK_ON)
        if not problem and come_back != case.come_back_on and come_back < today:
            problem = s.COME_BACK_PAST
        if problem:
            set_message(self.edit_error, problem, "danger")
            return
        told = form.told()
        changes = {
            "customer_name": form.name_input.text().strip(), "address": form.address_input.text().strip(),
            "phone": form.phone_input.text().strip() or None, "item_note": form.item_input.text().strip() or None,
            "told_original_date": told.original_date, "told_original_amount": told.original_amount,
            "told_renew_date": told.renew_date, "told_new_amount": told.new_amount, "come_back_on": come_back,
        }
        try:
            self.store.edit_lost_case(case.id, changes)
        except RepoError as error:
            set_message(self.edit_error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        log.info("Edited lost-receipt case %s", case.number)
        self.mode = IDLE
        self._reload_case()

    def confirm_receipt_found(self) -> None:
        """Cancel lost receipt: the first line ticked, why, then the boss's OK (the password with no phone)."""
        if not self.found_tick.isChecked():
            set_message(self.found_error, s.FOUND_NEEDS_TICK, "danger")
            self.found_tick.setFocus()
            return
        reason = self.found_reason.text().strip()
        if not reason:
            set_message(self.found_error, s.FOUND_NEEDS_REASON, "danger")
            self.found_reason.setFocus()
            return
        loan = s.item_label_en(self.store.repo.get_loan(self.case.loan_id)) if self.case.loan_id else "–"  # Boss OK: English
        how = self.found_ok.check(s.ACTION_CANCEL_LOST.format(case=self.case.number, loan=loan, reason=reason),
                                  self.case.loan_id)
        if how == ASK:
            return
        if how == PASSWORD:
            problem = password_problem(self.store, self.found_password.text(), s.PASSWORD_TO_CLOSE)
            if problem:
                set_message(self.found_error, problem, "danger")
                self.found_password.clear()
                self.found_password.setFocus()
                return
        self._close(CaseStatus.RECEIPT_FOUND, reason)

    def confirm_not_found(self) -> None:
        how = self.not_found_ok.check(s.ACTION_NOT_FOUND.format(case=self.case.number), self.case.loan_id)
        if how == ASK:
            return
        if how == PASSWORD:
            problem = password_problem(self.store, self.not_found_password.text(), s.PASSWORD_TO_CLOSE)
            if problem:
                set_message(self.not_found_error, problem, "danger")
                self.not_found_password.clear()
                self.not_found_password.setFocus()
                return
        self._close(CaseStatus.NOT_FOUND)

    def _close(self, outcome: CaseStatus, note: str | None = None) -> None:
        try:
            self.store.close_lost_case(self.case.id, outcome, note)
        except RepoError as error:
            log.warning("Could not close %s: %s", self.case.number, error)
        self.mode = IDLE
        self._reload_case()

    def redeem(self) -> None:
        if not self.proof_checked_box.isChecked():
            set_message(self.redeem_error, s.REDEEM_NEEDS_TICK, "danger")
            self.proof_checked_box.setFocus()
            # The message, and the tick above it, once the page has made room for the message.
            QTimer.singleShot(0, lambda: self.case_scroll.ensureWidgetVisible(self.redeem_error, 0, 40))
            return
        self.redeem_error.hide()
        action = s.ACTION_REDEEM_LOST.format(case=self.case.number, total=ks(self.redeem_total))
        how = self.redeem_ok.check(action, self.case.loan_id)
        if how == ASK:
            return
        if how == PASSWORD:
            problem = password_problem(self.store, self.redeem_password.text(), s.PASSWORD_TO_REDEEM)
            if problem:
                set_message(self.redeem_error, problem, "danger")
                self.redeem_password.clear()
                self.redeem_password.setFocus()
                return
        try:
            result = self.store.redeem_without_receipt(
                self.case.id, expected_total=self.redeem_total, proof_checked=True,
                note=self.redeem_note.toPlainText().strip() or None,
            )
        except QuoteChanged:
            self._fill_redeem()
            set_message(self.redeem_error, s.QUOTE_CHANGED, "danger")
            return
        except (NotActive, RepoError) as error:
            set_message(self.redeem_error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        log.info("Redeemed without the receipt: %s", self.case.number)
        self.case = self.store.repo.get_lost_case(self.case.id)
        loan = self.store.repo.get_loan(self.case.loan_id)
        self.done_collected.setText(s.DONE_COLLECTED.format(
            total=ks(result.transaction.total_paid), name=self.case.customer_name, number=self.case.number,
        ))
        self.done_code.setText(s.item_label(loan))
        self.done_papers.setText(s.KEEP_PAPERS.format(number=self.case.number))
        self._set_mode(DONE)
        self.case_scroll.verticalScrollBar().setValue(0)  # from the password box, down the page
        self.done_button.setFocus()

    def _reload_case(self) -> None:
        self.case = self.store.repo.get_lost_case(self.case.id)
        self._set_mode(self.mode if self.mode in (IDLE, DONE) else IDLE)

    # ------------------------------------------------------------ keeping up to date

    def _data_changed(self) -> None:
        """Saved elsewhere, or midnight: the page on screen again, keeping what is typed.
        Not on screen, nothing now: the tab reads everything again when it is opened."""
        if not self.isVisible():
            return
        page = self.pages.currentIndex()
        if page == FIND:
            self._candidates = candidates(self.store.repo)
            self._update_find_matches()
            self._show_cases_button()
        elif page == LIST:
            self._fill_list()
        elif self.case is not None:
            self.case = self.store.repo.get_lost_case(self.case.id)
            if self.mode not in (DONE, IDLE) and not self.case.is_open:
                self.mode = IDLE  # closed meanwhile: its form no longer applies
            self._fill_case()  # an open form keeps what is typed in it
            if self.mode == REDEEM:
                self._fill_redeem()
            self._show_mode()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not event.spontaneous():
            self._data_changed()
