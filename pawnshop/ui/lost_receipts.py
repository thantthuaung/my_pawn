# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Lost receipts (spec 3.10): one case for each customer who lost a receipt, from
the first visit until the loan is redeemed with proof or the case is closed.

Not behind the password: staff open cases, link the loan and record visits.
Recording the proof, redeeming without the receipt and closing as not found ask
for the password in place, and so does "Show full ID": until then ID numbers are
partly hidden (12/KaMaYa(N)••••56). Three pages: the list of cases, a new case with its
possible matches, and one case. The look follows design/mockup/lost_receipts.html.
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QHideEvent, QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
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
    Proof,
    QuoteChanged,
    RepoError,
    Status,
    Told,
    case_number,
    clean_text,
    same_name,
)
from pawnshop.ui import icons
from pawnshop.ui import strings as s
from pawnshop.ui.counter import bold
from pawnshop.ui.date_picker import DateInput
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

LIST, NEW, CASE = 0, 1, 2
COME_BACK_DAYS = 7  # "come back on" starts a week from today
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
IDLE, PROOF, REDEEM, RECEIPT_FOUND, NOT_FOUND, DONE = "idle", "proof", "redeem", "receipt_found", "not_found", "done"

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


# ------------------------------------------------------------ pieces


class CaseCard(ClickableCard):
    """One case in the list: its number and state, who, the loan, and when they come back."""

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
    """A loan that may be the customer's, the details that match, and "This is the loan"."""

    picked = Signal(int)  # the loan id

    def __init__(self, match: Match, chosen: bool = False):
        super().__init__()
        self.setObjectName("matchCard")
        loan = match.loan
        self.loan_id = loan.id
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
        self.button = button(self.blocked or s.THIS_IS_THE_LOAN)
        self.button.setEnabled(self.blocked is None)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignLeft)
        self.button.clicked.connect(lambda: self.picked.emit(self.loan_id))
        self.set_chosen(chosen)

    def set_chosen(self, chosen: bool) -> None:
        set_prop(self, "chosen", chosen)
        if self.blocked is None:
            self.button.setText(s.CHOSEN if chosen else s.THIS_IS_THE_LOAN)
            set_prop(self.button, "kind", "primary" if chosen else None)


class TickBox(RichButton):
    """A tick box with its sentence; the whole row can be clicked."""

    def __init__(self, text: str):
        super().__init__("checkRow")
        self.setCheckable(True)
        self.inside.setContentsMargins(14, 12, 14, 12)
        self.inside.setSpacing(12)
        self.box = self.add(label())
        self.add(label(text, "tickText", wrap=True), 1)
        self.toggled.connect(self._show_tick)
        self._show_tick(False)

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


class ShowFullId(QWidget):
    """[Show full ID] under the proof. This tab has no password, so ID numbers are
    partly hidden until someone types the password here."""

    shown = Signal()

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 4, 0, 0)
        layout.setSpacing(12)
        self.button = button(s.SHOW_FULL_ID, icon="lock", icon_size=16)
        layout.addWidget(self.button, 0, Qt.AlignmentFlag.AlignLeft)
        self.ask = QWidget()
        ask = QVBoxLayout(self.ask)
        ask.setContentsMargins(0, 0, 0, 0)
        ask.setSpacing(12)
        self.password = password_box()
        ask.addWidget(_holder(field(s.PASSWORD, self.password), 320))
        self.error = message("", "danger")
        self.error.hide()
        ask.addWidget(self.error)
        buttons, self.cancel_button, self.yes_button = _two_buttons(s.CANCEL, s.SHOW_FULL_ID)
        ask.addLayout(buttons)
        layout.addWidget(self.ask)
        self.button.clicked.connect(self.ask_password)
        self.cancel_button.clicked.connect(self.reset)
        self.yes_button.clicked.connect(self.check)
        self.password.returnPressed.connect(self.check)
        self.password.textEdited.connect(self.error.hide)
        self.reset()

    def reset(self) -> None:
        self.password.clear()
        self.error.hide()
        self.ask.hide()
        self.button.show()

    def ask_password(self) -> None:
        self.button.hide()
        self.ask.show()
        self.password.setFocus()

    def check(self) -> None:
        problem = password_problem(self.store, self.password.text(), s.PASSWORD_TO_SHOW_ID)
        if problem:
            set_message(self.error, problem, "danger")
            self.password.clear()
            self.password.setFocus()
            return
        self.reset()
        self.shown.emit()


# ------------------------------------------------------------ the screen


class LostReceiptsScreen(QWidget):
    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.list_key = "due"
        self.cards: list[CaseCard] = []
        self._columns = 0
        self.chosen_loan: int | None = None  # New case: the loan staff chose
        self.new_matches: list[MatchCard] = []
        self._candidates: list[Candidate] | None = None  # every loan, while New case is open
        self.case: LostCase | None = None  # the case on screen
        self.mode = IDLE  # what the case's right column shows
        self.id_shown = False  # the full ID number, after the password; hidden again when the case or tab is left
        self.case_matches: list[MatchCard] = []
        self.redeem_total: int | None = None

        self.pages = QStackedWidget()
        self.list_scroll = page_scroll(self._build_list())
        self.case_batches = Batches(self.list_scroll, self._case_card, self._place_card)
        self.case_batches.added.connect(lambda: tab_after(self.search_input, self.cards))
        self.new_scroll = page_scroll(self._build_new())
        self.case_scroll = page_scroll(self._build_case())
        for page in (self.list_scroll, self.new_scroll, self.case_scroll):
            self.pages.addWidget(page)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(self.pages)

        store.lost_changed.connect(self._data_changed)
        store.loans_changed.connect(self._data_changed)
        store.day_changed.connect(self._data_changed)
        self.show_list()

    @staticmethod
    def _page() -> tuple[QWidget, QVBoxLayout]:
        content = QWidget()
        page = QVBoxLayout(content)
        page.setContentsMargins(32, 24, 32, 48)
        page.setSpacing(20)
        return content, page

    def _back_row(self, page: QVBoxLayout) -> object:
        back = button(s.ALL_CASES, icon="chevron_left")
        row = QHBoxLayout()
        row.addWidget(back)
        row.addStretch()
        page.addLayout(row)
        back.clicked.connect(self.show_list)
        return back

    # =========================================================== the list

    def _build_list(self) -> QWidget:
        content, page = self._page()
        header = QHBoxLayout()
        header.setSpacing(12)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        heading.addWidget(label(s.LOST_TITLE, "pageTitle"))
        heading.addWidget(label(s.LOST_HINT, "pageHint", wrap=True))
        header.addLayout(heading, 1)
        self.new_button = button(s.NEW_CASE, "primary", icon="plus", icon_size=20)
        self.new_button.setProperty("variant", "tall")
        header.addWidget(self.new_button, 0, Qt.AlignmentFlag.AlignBottom)
        page.addLayout(header)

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
        self.new_button.clicked.connect(self.new_case)
        return content

    def show_list(self) -> None:
        self.case = None
        self.mode = IDLE
        self._candidates = None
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
            if not text or text in _folded(f"{case.number} {case.customer_name} {case.address}")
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

    # =========================================================== new case

    def _build_new(self) -> QWidget:
        content, page = self._page()
        self._back_row(page)
        heading = QVBoxLayout()
        heading.setSpacing(4)
        self.new_title = rich("", "pageTitle", wrap=False)
        heading.addWidget(self.new_title)
        heading.addWidget(label(s.NEW_CASE_HINT, "pageHint", wrap=True))
        page.addLayout(heading)

        columns = QHBoxLayout()
        columns.setSpacing(20)
        form = Card(s.THE_CUSTOMER)
        form.body.setSpacing(16)
        self.name_input = _line(s.NAME_PLACEHOLDER)
        self.address_input = _line(s.ADDRESS_PLACEHOLDER)
        self.phone_input = _line(s.PHONE_PLACEHOLDER)
        who = QGridLayout()
        who.setHorizontalSpacing(16)
        who.setVerticalSpacing(14)
        who.addLayout(field(s.CASE_NAME, self.name_input), 0, 0)
        who.addLayout(field(s.CASE_ADDRESS, self.address_input), 0, 1)
        who.addLayout(field(s.CASE_PHONE, self.phone_input), 1, 0)
        form.body.addLayout(who)
        remembers = QVBoxLayout()
        remembers.setSpacing(2)
        remembers.setContentsMargins(0, 4, 0, 0)
        remembers.addWidget(label(s.REMEMBERS_TITLE, "h2"))
        remembers.addWidget(label(s.REMEMBERS_HINT, "fieldHint", wrap=True))
        form.body.addLayout(remembers)
        self.told_date_input = DateInput(None, today=self.store.today)
        self.told_amount_input = MoneyInput()
        self.told_amount_input.setPlaceholderText("455,000")
        self.renew_date_input = DateInput(None, today=self.store.today)
        self.renew_date_input.edit.setPlaceholderText(s.RENEW_DATE_PLACEHOLDER)
        self.new_amount_input = MoneyInput()
        self.new_amount_input.setPlaceholderText(s.NEW_AMOUNT_PLACEHOLDER)
        told = QGridLayout()
        told.setHorizontalSpacing(16)
        told.setVerticalSpacing(14)
        told.addLayout(field(s.TOLD_ORIGINAL_DATE, self.told_date_input), 0, 0)
        told.addLayout(field(s.TOLD_ORIGINAL_AMOUNT, self.told_amount_input), 0, 1)
        told.addLayout(field(s.TOLD_RENEW_DATE, self.renew_date_input), 1, 0)
        told.addLayout(field(s.TOLD_NEW_AMOUNT, self.new_amount_input), 1, 1)
        for column in range(2):
            who.setColumnStretch(column, 1)
            told.setColumnStretch(column, 1)
        form.body.addLayout(told)
        self.come_back_input = DateInput(None, today=self.store.today)
        come_back = field(s.COME_BACK_ON, self.come_back_input)
        come_back.addWidget(label(s.COME_BACK_HINT, "fieldHint"))
        form.body.addWidget(_holder(come_back, 320))
        columns.addWidget(form, 11, Qt.AlignmentFlag.AlignTop)

        matches = Card(s.MATCHES_TITLE, s.MATCHES_HINT)
        self.matches_note = label("", "listEmpty", wrap=True)
        self.matches_note.setAlignment(Qt.AlignmentFlag.AlignCenter)
        matches.body.addWidget(self.matches_note)
        self.matches_layout = QVBoxLayout()
        self.matches_layout.setSpacing(10)
        matches.body.addLayout(self.matches_layout)
        columns.addWidget(matches, 10, Qt.AlignmentFlag.AlignTop)
        page.addLayout(columns)

        self.new_error = message("", "danger")
        self.new_error.hide()
        page.addWidget(self.new_error)
        buttons = QHBoxLayout()
        buttons.setSpacing(14)
        self.save_case_button = button("", "primary")
        self.cancel_button = button(s.CANCEL)
        for widget in (self.save_case_button, self.cancel_button):
            widget.setProperty("variant", "tall")
            buttons.addWidget(widget)
        self.save_hint = label("", "secondary", wrap=True)
        buttons.addWidget(self.save_hint, 1)
        page.addLayout(buttons)
        page.addStretch()

        for box in (self.name_input, self.address_input):
            box.textEdited.connect(self._update_new_matches)
        for box in (self.told_amount_input, self.new_amount_input):
            box.value_changed.connect(self._update_new_matches)
        for box in (self.told_date_input, self.renew_date_input):
            box.edit.textChanged.connect(self._update_new_matches)
        for box in (self.name_input, self.address_input, self.phone_input):
            box.textEdited.connect(self.new_error.hide)
        self.save_case_button.clicked.connect(self.save_case)
        self.cancel_button.clicked.connect(self.show_list)
        return content

    def new_case(self) -> None:
        number = case_number(self.store.repo.next_lost_case_number())
        self.new_title.setText(s.NEW_CASE_TITLE.format(number=number))
        self.save_case_button.setText(s.SAVE_CASE.format(number=number))
        for box in (self.name_input, self.address_input, self.phone_input, self.told_amount_input, self.new_amount_input):
            box.clear()
        for box in (self.told_date_input, self.renew_date_input):
            box.clear()
        self.come_back_input.set_value(self.store.today() + timedelta(days=COME_BACK_DAYS))
        self.new_error.hide()
        self.chosen_loan = None
        self._candidates = candidates(self.store.repo)
        self._update_new_matches()
        self.pages.setCurrentIndex(NEW)
        self.new_scroll.verticalScrollBar().setValue(0)
        self.name_input.setFocus()

    def _told(self) -> Told:
        return Told(
            original_date=self.told_date_input.value(),
            original_amount=self.told_amount_input.value() or None,
            renew_date=self.renew_date_input.value(),
            new_amount=self.new_amount_input.value() or None,
        )

    def _update_new_matches(self) -> None:
        found = possible_matches(self.name_input.text(), self.address_input.text(), self._told(), self._candidates or [])
        if self.chosen_loan not in [match.loan.id for match in found or []]:
            self.chosen_loan = None  # no longer in the list: not chosen
        clear_layout(self.matches_layout)
        self.new_matches = []
        for match in found or []:
            card = MatchCard(match, match.loan.id == self.chosen_loan)
            card.picked.connect(self._choose)
            self.new_matches.append(card)
            self.matches_layout.addWidget(card)
        self.matches_note.setText(s.MATCHES_WAITING if found is None else s.NO_MATCHES_NEW)
        self.matches_note.setVisible(not found)
        self._show_save_hint()

    def _choose(self, loan_id: int) -> None:
        self.chosen_loan = None if loan_id == self.chosen_loan else loan_id
        for card in self.new_matches:
            card.set_chosen(card.loan_id == self.chosen_loan)
        self._show_save_hint()

    def _show_save_hint(self) -> None:
        if self.chosen_loan is None:
            self.save_hint.setText(s.SAVE_HINT_NONE)
        else:
            code = s.item_label(self.store.repo.get_loan(self.chosen_loan))
            self.save_hint.setText(s.SAVE_HINT_LINKED.format(code=code))

    def _date_problem(self, box: DateInput, caption: str, today: date) -> str | None:
        """A date typed wrong, or after today (what the customer remembers)."""
        if box.edit.text().strip() and box.value() is None:
            return s.DATE_NEEDED.format(field=caption)
        if box.value() is not None and box.value() > today:
            return s.CASE_DATE_FUTURE.format(field=caption)
        return None

    def _come_back_problem(self, box: DateInput, today: date) -> str | None:
        if box.value() is None:
            return s.DATE_NEEDED.format(field=s.COME_BACK_ON)
        if box.value() < today:
            return s.COME_BACK_PAST
        return None

    def save_case(self) -> None:
        today = self.store.today()
        name, address = self.name_input.text().strip(), self.address_input.text().strip()
        problem = None if name and address else s.NEEDS_NAME_ADDRESS
        problem = problem or self._date_problem(self.told_date_input, s.TOLD_ORIGINAL_DATE, today)
        problem = problem or self._date_problem(self.renew_date_input, s.TOLD_RENEW_DATE, today)
        problem = problem or self._come_back_problem(self.come_back_input, today)
        if problem:
            set_message(self.new_error, problem, "danger")
            (self.name_input if not name else self.address_input if not address else self.come_back_input).setFocus()
            return
        new = NewLostCase(
            customer_name=name, address=address, phone=self.phone_input.text().strip() or None,
            told=self._told(), come_back_on=self.come_back_input.value(), loan_id=self.chosen_loan,
        )
        try:
            case = self.store.open_lost_case(new)
        except RepoError as error:
            set_message(self.new_error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        log.info("Opened lost-receipt case %s", case.number)
        self.open_case(case.id)

    # =========================================================== one case

    def _build_case(self) -> QWidget:
        content, page = self._page()
        self._back_row(page)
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
            self._build_proof_next(), self._build_proof_done(), self._build_visit(), self._build_other(),
            self._build_found(), self._build_not_found(), self._build_proof_form(), self._build_redeem(),
            self._build_done(), self._build_closed(),
        ):
            right.addWidget(card)
        right.addStretch()
        columns.addLayout(right, 6)
        page.addLayout(columns)
        return content

    def _build_told(self) -> Card:
        card = Card(s.TOLD_TITLE)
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
                    s.TOLD_NEW_AMOUNT.removesuffix(" (Ks)"))
        self.told_tiles = [Tile(caption) for caption in captions]
        for index, tile in enumerate(self.told_tiles):
            tile.setObjectName("toldTile")
            tile.layout().setContentsMargins(12, 10, 12, 10)
            tiles.addWidget(tile, index // 3, index % 3)
        for column in range(3):
            tiles.setColumnStretch(column, 1)
        card.body.addLayout(tiles)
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
        self.case_matches_layout = QVBoxLayout()
        self.case_matches_layout.setSpacing(10)
        card.body.addLayout(self.case_matches_layout)
        self.no_loan_closed = label(s.NO_LOAN_LINKED, "secondary", wrap=True)
        card.body.addWidget(self.no_loan_closed)
        return card

    def _build_proof_next(self) -> Card:
        self.proof_next = Card(s.NEXT_PROOF_TITLE, object_name="nextStepCard")
        self.proof_next.body.setSpacing(12)
        self.proof_next.body.addWidget(label(s.NEXT_PROOF_TEXT, "caseText", wrap=True))
        self.record_proof_button = button(s.RECORD_PROOF, "primary", icon="lock")
        self.record_proof_button.setProperty("variant", "tall")
        self.proof_next.body.addWidget(self.record_proof_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.record_proof_button.clicked.connect(lambda: self._set_mode(PROOF))
        return self.proof_next

    def _build_proof_done(self) -> Card:
        self.proof_done = Card(object_name="proofCard")
        heading = QHBoxLayout()
        heading.setSpacing(10)
        heading.addWidget(icons.icon_label("check", TONES["success"], 24))
        heading.addWidget(label(s.PROOF_DONE_TITLE, "h2"), 1)
        self.proof_done.body.addLayout(heading)
        self.proof_rows = QVBoxLayout()
        self.proof_rows.setSpacing(0)
        self.proof_done.body.addLayout(self.proof_rows)
        self.proof_show_id = ShowFullId(self.store)
        self.proof_show_id.shown.connect(self._show_full_id)
        self.proof_done.body.addWidget(self.proof_show_id)
        self.redeem_button = button(s.REDEEM_NO_RECEIPT, "primary", icon="lock")
        self.redeem_button.setProperty("variant", "tall")
        self.proof_done.body.addWidget(self.redeem_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.redeem_button.clicked.connect(lambda: self._set_mode(REDEEM))
        return self.proof_done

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
        self.found_card = Card(s.FOUND_QUESTION, object_name="stepCard")
        self.found_card.body.setSpacing(12)
        self.found_text = label("", "caseText", wrap=True)
        self.found_card.body.addWidget(self.found_text)
        buttons, self.found_no, self.found_yes = _two_buttons(s.GO_BACK, s.YES_RECEIPT_FOUND)
        self.found_card.body.addLayout(buttons)
        self.found_no.clicked.connect(lambda: self._set_mode(IDLE))
        self.found_yes.clicked.connect(self.confirm_receipt_found)
        return self.found_card

    def _password_field(self, card: Card) -> QLineEdit:
        box = password_box()
        card.body.addWidget(_holder(field(s.PASSWORD, box), 320))
        return box

    def _build_not_found(self) -> Card:
        self.not_found_card = Card(s.NOT_FOUND_QUESTION, object_name="stepCard")  # the title gets the case number
        self.not_found_card.body.setSpacing(12)
        self.not_found_card.body.addWidget(label(s.NOT_FOUND_DETAIL, "caseText", wrap=True))
        self.not_found_password = self._password_field(self.not_found_card)
        self.not_found_error = message("", "danger")
        self.not_found_error.hide()
        self.not_found_card.body.addWidget(self.not_found_error)
        buttons, self.not_found_no, self.not_found_yes = _two_buttons(s.GO_BACK, s.CLOSE_NOT_FOUND)
        self.not_found_card.body.addLayout(buttons)
        self.not_found_no.clicked.connect(lambda: self._set_mode(IDLE))
        self.not_found_yes.clicked.connect(self.confirm_not_found)
        self.not_found_password.returnPressed.connect(self.confirm_not_found)
        self.not_found_password.textEdited.connect(self.not_found_error.hide)
        return self.not_found_card

    def _build_proof_form(self) -> Card:
        self.proof_form = Card(object_name="stepCard")
        self.proof_form.body.setSpacing(16)
        heading = QHBoxLayout()
        heading.setSpacing(10)
        heading.addWidget(label(s.RECORD_PROOF, "h2"), 1)
        heading.addWidget(Chip(s.NEEDS_PASSWORD, "neutral"), 0, Qt.AlignmentFlag.AlignVCenter)
        self.proof_form.body.addLayout(heading)
        self.proof_form.body.addWidget(label(s.PROOF_HINT, "caseText", wrap=True))
        self.id_name_input = _line()
        self.id_number_input = _line(s.ID_NUMBER_PLACEHOLDER)
        self.village_head_input = _line()
        self.village_input = _line()
        self.letter_date_input = DateInput(None, today=self.store.today)
        grid = QGridLayout()
        grid.setHorizontalSpacing(16)
        grid.setVerticalSpacing(14)
        fields = (
            (s.PROOF_ID_NAME, self.id_name_input), (s.PROOF_ID_NUMBER, self.id_number_input),
            (s.PROOF_VILLAGE_HEAD, self.village_head_input), (s.PROOF_VILLAGE, self.village_input),
            (s.PROOF_LETTER_DATE, self.letter_date_input),
        )
        for index, (caption, box) in enumerate(fields):
            grid.addLayout(field(caption, box), index // 2, index % 2)
        for column in range(2):
            grid.setColumnStretch(column, 1)
        self.proof_form.body.addLayout(grid)
        self.name_ok = Notice("success", icon="check", size="small")
        self.proof_form.body.addWidget(self.name_ok)
        self.name_bad = QFrame()
        self.name_bad.setObjectName("nameWarning")
        bad = QVBoxLayout(self.name_bad)
        bad.setContentsMargins(14, 14, 14, 14)
        bad.setSpacing(10)
        self.name_bad_title = label("", "nameWarningTitle", wrap=True)
        bad.addWidget(self.name_bad_title)
        bad.addWidget(label(s.OTHER_NAME_HINT, "nameWarningText", wrap=True))
        self.reason_input = _note_box("", 2)
        bad.addLayout(field(s.PROOF_REASON, self.reason_input))
        self.proof_form.body.addWidget(self.name_bad)
        self.signed_box = TickBox(s.SIGNED)
        self.proof_form.body.addWidget(self.signed_box)
        self.proof_password = self._password_field(self.proof_form)
        self.proof_error = message("", "danger")
        self.proof_error.hide()
        self.proof_form.body.addWidget(self.proof_error)
        buttons, self.proof_no, self.proof_yes = _two_buttons(s.GO_BACK, s.SAVE_PROOF)
        self.proof_form.body.addLayout(buttons)
        self.id_name_input.textChanged.connect(self._check_id_name)
        for box in (self.id_name_input, self.id_number_input, self.village_head_input, self.village_input,
                    self.proof_password):
            box.textEdited.connect(self.proof_error.hide)
        self.signed_box.toggled.connect(self.proof_error.hide)
        self.proof_no.clicked.connect(lambda: self._set_mode(IDLE))
        self.proof_yes.clicked.connect(self.save_proof)
        self.proof_password.returnPressed.connect(self.save_proof)
        return self.proof_form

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
        self.redeem_password = self._password_field(self.redeem_card)
        self.redeem_error = message("", "danger")
        self.redeem_error.hide()
        self.redeem_card.body.addWidget(self.redeem_error)
        buttons, self.redeem_no, self.redeem_yes = _two_buttons(s.GO_BACK, "")
        self.redeem_card.body.addLayout(buttons)
        self.redeem_no.clicked.connect(lambda: self._set_mode(IDLE))
        self.redeem_yes.clicked.connect(self.redeem)
        self.redeem_password.returnPressed.connect(self.redeem)
        self.redeem_password.textEdited.connect(self.redeem_error.hide)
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
        self.done_letter = label("", "resultText", wrap=True)
        self.done_card.body.addWidget(self.done_letter)
        self.done_button = button(s.BACK_TO_CASES, "primary")
        self.done_button.setProperty("variant", "tall")
        self.done_card.body.addWidget(self.done_button, 0, Qt.AlignmentFlag.AlignLeft)
        self.done_button.clicked.connect(self.show_list)
        return self.done_card

    def _build_closed(self) -> Card:
        self.closed_card = Card(s.CASE_STATUS[CaseStatus.NOT_FOUND])  # the title is set for each case
        self.closed_text = label("", "caseText", wrap=True)
        self.closed_card.body.addWidget(self.closed_text)
        self.closed_rows = QVBoxLayout()
        self.closed_rows.setSpacing(0)
        self.closed_card.body.addLayout(self.closed_rows)
        self.closed_show_id = ShowFullId(self.store)
        self.closed_show_id.shown.connect(self._show_full_id)
        self.closed_card.body.addWidget(self.closed_show_id)
        return self.closed_card

    # ------------------------------------------------------------ filling a case

    def open_case(self, case_id: int) -> None:
        """Show one case (from the list, after saving a new one, or from the Counter's red box)."""
        self.case = self.store.repo.get_lost_case(case_id)
        self._candidates = None
        self._hide_full_id()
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
        )
        for tile, value in zip(self.told_tiles, values):
            tile.set(value or s.UNKNOWN)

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
        id_number = s.IdNumber.FULL if self.id_shown else s.IdNumber.HIDDEN
        for step in repo.lost_steps(case.id):
            code = s.item_label(repo.get_loan(step.loan_id)) if step.loan_id else None
            text = s.step_text(step, case, code, total, id_number)
            self.visits_layout.addWidget(_visit_item(s.stamp_day(step.at), text))

        self._fill_proof_rows(self.proof_rows)
        for show_id in (self.proof_show_id, self.closed_show_id):
            show_id.setVisible(case.proof is not None and not self.id_shown)
        title, text = s.closed_text(case, total) if not case.is_open else ("", "")
        self.closed_card.title.setText(title)
        self.closed_text.setText(text)
        self._fill_proof_rows(self.closed_rows)
        line = calc.paper_line(loan.pawn_date, loan.original_amount) if loan else ""
        self.found_text.setText(
            s.FOUND_DETAIL.format(line=line, number=case.number) if loan else s.FOUND_DETAIL_NO_LOAN.format(number=case.number)
        )
        self.not_found_card.title.setText(s.NOT_FOUND_QUESTION.format(number=case.number))
        if loan is not None:
            self._check_id_name()

    def _fill_case_matches(self, searching: bool) -> None:
        clear_layout(self.case_matches_layout)
        self.case_matches = []
        found = []
        if searching:
            case = self.case
            if self._candidates is None:
                self._candidates = candidates(self.store.repo)
            found = possible_matches(case.customer_name, case.address, case.told, self._candidates) or []
            for match in found:
                card = MatchCard(match)
                card.picked.connect(self.link)
                self.case_matches.append(card)
                self.case_matches_layout.addWidget(card)
        self.case_matches_title.setVisible(searching)
        self.case_no_matches.setVisible(searching and not found)

    def _fill_proof_rows(self, layout: QVBoxLayout) -> None:
        clear_layout(layout)
        proof = self.case.proof
        if proof is None:
            return
        number = proof.id_number if self.id_shown else s.hidden_id_number(proof.id_number)
        values = (proof.id_name, number, proof.village_head, proof.village, fd(proof.letter_date), s.YES)
        rows = list(zip(s.PROOF_ROWS, values))
        if proof.name_reason:
            rows.append((s.PROOF_REASON_ROW, proof.name_reason))
        for caption, value in rows:
            row = Row(caption)
            row.set(value)
            row.value.setWordWrap(True)
            layout.addWidget(row)

    def _show_full_id(self) -> None:
        self.id_shown = True
        self._fill_case()

    def _hide_full_id(self) -> None:
        self.id_shown = False
        for show_id in (self.proof_show_id, self.closed_show_id):
            show_id.reset()

    def _set_mode(self, mode: str) -> None:
        """The right column: the next step's card, a visit and Other, or one step's form."""
        self.mode = mode
        if mode == PROOF:
            for box in (self.id_name_input, self.id_number_input, self.village_head_input, self.village_input):
                box.clear()
            self.letter_date_input.clear()
            self.reason_input.clear()
            self.signed_box.setChecked(False)
        for box, error in ((self.proof_password, self.proof_error), (self.redeem_password, self.redeem_error),
                           (self.not_found_password, self.not_found_error)):
            box.clear()
            error.hide()
        self._fill_case()
        if mode == REDEEM:
            self._fill_redeem()
        self._show_mode()
        focus = {PROOF: self.id_name_input, REDEEM: self.redeem_password, NOT_FOUND: self.not_found_password,
                 RECEIPT_FOUND: self.found_yes}.get(mode)
        if focus is not None:
            focus.setFocus()
            self.case_scroll.ensureWidgetVisible(focus, 0, 80)

    def _show_mode(self) -> None:
        case, mode = self.case, self.mode
        idle = mode == IDLE
        self.proof_next.setVisible(idle and case.status is CaseStatus.FOUND)
        self.proof_done.setVisible(idle and case.status is CaseStatus.PROOF)
        self.visit_card.setVisible(idle and case.is_open)
        self.other_card.setVisible(idle and case.is_open)
        self.not_found_row.setVisible(case.status is CaseStatus.SEARCHING)
        self.found_card.setVisible(mode == RECEIPT_FOUND)
        self.not_found_card.setVisible(mode == NOT_FOUND)
        self.proof_form.setVisible(mode == PROOF)
        self.redeem_card.setVisible(mode == REDEEM)
        self.done_card.setVisible(mode == DONE)
        self.closed_card.setVisible(not case.is_open and mode != DONE)

    def _check_id_name(self) -> None:
        """Proof: the name on the ID card against the loan's name, as it is typed."""
        if self.case is None or self.case.loan_id is None:
            return
        loan_name = self.store.repo.get_loan(self.case.loan_id).customer_name
        typed = self.id_name_input.text().strip()
        ok = bool(typed) and same_name(typed, loan_name)
        self.name_ok.set(s.SAME_NAME.format(name=loan_name) if ok else "", "success")
        self.name_bad_title.setText(s.OTHER_NAME.format(name=loan_name))
        self.name_bad.setVisible(bool(typed) and not ok)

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
        problem = problem or self._come_back_problem(self.visit_date, self.store.today())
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

    def confirm_receipt_found(self) -> None:
        self._close(CaseStatus.RECEIPT_FOUND)

    def confirm_not_found(self) -> None:
        problem = password_problem(self.store, self.not_found_password.text(), s.PASSWORD_TO_CLOSE)
        if problem:
            set_message(self.not_found_error, problem, "danger")
            self.not_found_password.clear()
            self.not_found_password.setFocus()
            return
        self._close(CaseStatus.NOT_FOUND)

    def _close(self, outcome: CaseStatus) -> None:
        try:
            self.store.close_lost_case(self.case.id, outcome)
        except RepoError as error:
            log.warning("Could not close %s: %s", self.case.number, error)
        self.mode = IDLE
        self._reload_case()

    def save_proof(self) -> None:
        today = self.store.today()
        boxes = (self.id_name_input, self.id_number_input, self.village_head_input, self.village_input)
        missing = [name for name, box in zip(s.PROOF_MISSING_FIELDS, boxes) if not box.text().strip()]
        letter = self.letter_date_input.value()
        if letter is None:
            missing.append(s.PROOF_MISSING_FIELDS[4])
        if missing:
            return self._proof_problem(s.PROOF_MISSING.format(fields=", ".join(missing)))
        if letter > today:
            return self._proof_problem(s.LETTER_DATE_FUTURE, self.letter_date_input)
        reason = self.reason_input.toPlainText().strip()
        if self.name_bad.isVisibleTo(self.proof_form) and not reason:
            return self._proof_problem(s.PROOF_NEEDS_REASON, self.reason_input)
        if not self.signed_box.isChecked():
            return self._proof_problem(s.PROOF_NEEDS_SIGNED, self.signed_box)
        problem = password_problem(self.store, self.proof_password.text(), s.PASSWORD_TO_PROOF)
        if problem:
            self.proof_password.clear()
            return self._proof_problem(problem, self.proof_password)
        proof = Proof(
            id_name=self.id_name_input.text().strip(), id_number=self.id_number_input.text().strip(),
            village_head=self.village_head_input.text().strip(), village=self.village_input.text().strip(),
            letter_date=letter, signed=True, name_reason=reason or None,
        )
        try:
            self.store.record_lost_proof(self.case.id, proof)
        except RepoError as error:
            return self._proof_problem(s.SAVE_FAILED.format(reason=error))
        log.info("Proof recorded for %s", self.case.number)
        self.mode = IDLE
        self._reload_case()

    def _proof_problem(self, text: str, focus: QWidget | None = None) -> None:
        set_message(self.proof_error, text, "danger")
        if focus is not None:
            focus.setFocus()

    def redeem(self) -> None:
        problem = password_problem(self.store, self.redeem_password.text(), s.PASSWORD_TO_REDEEM)
        if problem:
            set_message(self.redeem_error, problem, "danger")
            self.redeem_password.clear()
            self.redeem_password.setFocus()
            return
        try:
            result = self.store.redeem_without_receipt(self.case.id, expected_total=self.redeem_total)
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
        self.done_letter.setText(s.KEEP_LETTER.format(number=self.case.number))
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
        if page == LIST:
            self._fill_list()
        elif page == NEW:
            self._candidates = candidates(self.store.repo)
            self._update_new_matches()
        elif self.case is not None:
            self.case = self.store.repo.get_lost_case(self.case.id)
            if self.mode != DONE and not self.case.is_open:
                self.mode = IDLE  # closed meanwhile: its form no longer applies
            self._fill_case()
            if self.mode == REDEEM:
                self._fill_redeem()
            self._show_mode()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        if not event.spontaneous():
            self._data_changed()

    def hideEvent(self, event: QHideEvent) -> None:
        """Another tab: the full ID number is hidden again, like a locked tab locks."""
        super().hideEvent(event)
        if not event.spontaneous() and self.id_shown:
            self._hide_full_id()
            self._fill_case()
