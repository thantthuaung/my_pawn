# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Counter screen (spec 6.2): find the loan, check the receipt, collect the money,
or send it to be counted while serving the next customer (spec 3.12).

Layout, top to bottom: the "Receipts for the boss" strip (one row of cards), the
"Money to count" strip (only while something is waiting), then two columns. The left column finds the loan and picks the customer. The
right column shows the loan; it scrolls, but the Total to collect box is
pinned under it so the total and the main button are always in view.
The look follows design/mockup/counter.html.
"""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from html import escape

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QResizeEvent, QShowEvent
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from pawnshop import calc
from pawnshop.calc import Interest, MonthsReason, NewStartReason, RateBand
from pawnshop.repo import (
    NOTE_LONGEST,
    ActionResult,
    CancelledAddMoney,
    CountJob,
    LineState,
    Loan,
    NotActive,
    PaidAhead,
    QuoteChanged,
    ReceiptLine,
    ReceiptWithBoss,
    ReportedLost,
    RepoError,
    Status,
    Transaction,
    TxType,
    WaitingToBeCounted,
    WriteJob,
    case_number,
)
from pawnshop.ui import icons
from pawnshop.ui import strings as s
from pawnshop.ui.date_picker import DateInput
from pawnshop.ui.boss_check import ASK, OK, PASSWORD, BossOk
from pawnshop.ui.cancel_payment import CancelPaymentBox, cancelled_text
from pawnshop.ui.lock import password_box, password_problem
from pawnshop.ui.paper_payments import PaperPage
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import (
    SECONDARY,
    TEXT,
    TONES,
    Batches,
    ButtonRow,
    Card,
    Chip,
    ClickableCard,
    ConfirmPanel,
    FitScrollArea,
    MoneyInput,
    Notice,
    OneLine,
    Row,
    SuffixField,
    Switch,
    Tile,
    button,
    clear_layout,
    field,
    label,
    message,
    rich,
    scroll_area,
    set_message,
    set_prop,
    tab_after,
    tabular,
)

REDEEM, RENEW, PARTIAL, ADD = "redeem", "renew", "partial", "add_money"
NOW, LATER = "now", "later"  # Add money: the interest now, or later (spec 3.14)
RECEIPT_LINES_SHOWN = 2  # "Check the receipt" shows the last 2 lines until "Show all"
LONG_TOTAL = 10_000_000  # from here the total's digits are smaller, to fit beside the buttons at 1366 wide
TYPE_CHIPS = {  # every payment type (11 Dec 2026), though receipts for the boss are only these three
    TxType.PAWN: "info", TxType.REDEEM: "active", TxType.RENEW: "renew", TxType.PARTIAL: "partial",
    TxType.ADD_MONEY: "add", TxType.FORFEIT: "danger",
}

fd = calc.format_date
ks = calc.format_ks
log = logging.getLogger("pawnshop")


def loan_chips(loan: Loan, today: date) -> list[tuple[str, str]]:
    """A loan's status chips: the Counter's cards and its loan, and a loan's page in History and Admin.
    An active loan past its 1-year date that isn't forfeited yet has a red one (11 Dec 2026): in
    Active's place, or beside the others (from the day after "Forfeits after …", spec 10.5)."""
    special = []
    if loan.special_rate and loan.status is Status.ACTIVE:
        special = [(s.CHIP_SPECIAL.format(rate=calc.format_rate(loan.current_rate)), "renew")]
    past = [(s.CHIP_PAST_YEAR, "danger")] if past_year(loan, today) else []
    if loan.reported_lost:
        return [(s.CHIP_REPORTED_LOST.format(number=loan.lost_case_number), "danger"), *past, *special]
    if loan.status is Status.DONE:
        return [(s.CHIP_DONE_NO_RECEIPT if loan.redeemed_without_receipt else s.CHIP_DONE, "done")]
    if loan.status is Status.FORFEITED:
        return [(s.CHIP_FORFEITED, "danger")]
    if loan.count_number is not None:
        return [(s.CHIP_WAITING_COUNT.format(n=loan.count_number), "warning"), *past, *special]
    if loan.has_open_job:
        return [(s.CHIP_WITH_BOSS, "warning"), *past, *special]
    return [*(past or [(s.CHIP_ACTIVE, "active")]), *special]


def past_year(loan: Loan, today: date) -> bool:
    """An active loan past its 1-year date ("Forfeits after …"): it may be forfeited (spec 10.5)."""
    return loan.status is Status.ACTIVE and calc.can_forfeit(loan.forfeit_from_date, today)


def bold(text: str) -> str:
    return f"<b style='color:{TEXT}'>{escape(text)}</b>"


class PastYearBox(QWidget):
    """At the top of a loan past its 1-year date (spec 6.2): a red warning, and the boss's
    password in place, which allows this one payment. Allowed, it turns orange. Once the
    boss has a phone (spec 6.12), his phone is asked instead."""

    allowed = Signal()

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.notice = Notice("danger", size="small")
        self.allow_button = button(s.PAST_YEAR_ALLOW, icon="lock", icon_size=16)
        self.allow_button.setProperty("variant", "compact")
        self.notice.layout().addWidget(self.allow_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addWidget(self.notice)
        self.ask = QWidget()
        ask = QVBoxLayout(self.ask)
        ask.setContentsMargins(0, 0, 0, 0)
        ask.setSpacing(8)
        self.ask_label = label(s.PAST_YEAR_ASK, "fieldLabel", wrap=True)
        ask.addWidget(self.ask_label)
        self.password_row = QWidget()
        row = QHBoxLayout(self.password_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.password = password_box()
        row.addWidget(self.password, 1)
        self.cancel_button = button(s.CANCEL)
        self.yes_button = button(s.ALLOW, "primary")
        row.addWidget(self.cancel_button)
        row.addWidget(self.yes_button)
        ask.addWidget(self.password_row)
        self.error = message("", "danger")
        self.error.hide()
        ask.addWidget(self.error)
        layout.addWidget(self.ask)
        self.loan: Loan | None = None
        self.boss_ok = BossOk(store, self.ask_password, self.close_ask,
                              password_widgets=[self.ask_label, self.password_row])
        layout.addWidget(self.boss_ok.panel)
        self.allow_button.clicked.connect(self.ask_password)
        self.cancel_button.clicked.connect(self.close_ask)
        self.yes_button.clicked.connect(self.check)
        self.password.returnPressed.connect(self.check)
        self.password.textEdited.connect(self.error.hide)
        self.close_ask()
        self.hide()

    def show_for(self, loan: Loan, allowed: bool) -> None:
        if self.loan is None or loan.id != self.loan.id:
            self.boss_ok.close()  # another loan: not for it
        self.loan = loan
        since = fd(loan.forfeitable_from)
        if allowed:
            self.notice.set(s.PAST_YEAR_ALLOWED.format(date=since), "warning")
            self.close_ask()
        else:
            self.notice.set(s.PAST_YEAR_WARNING.format(date=since), "danger")
        self.allow_button.setVisible(not allowed and not self.ask.isVisibleTo(self)
                                     and not self.boss_ok.panel.isVisibleTo(self))
        self.show()

    def ask_password(self) -> None:
        self.allow_button.hide()
        self.password.clear()
        self.error.hide()
        loan = self.loan
        # The PC says what the phone says, the item number too (11 Dec 2026)
        how = self.boss_ok.check(s.ACTION_PAST_YEAR.format(loan=s.loan_label(loan.item_code, loan.customer_name)), loan.id)
        if how == OK:
            self.allowed.emit()
        elif how == PASSWORD:
            self.ask.show()
            self.password.setFocus()

    def close_ask(self) -> None:
        self.password.clear()
        self.error.hide()
        self.ask.hide()
        self.boss_ok.close()
        self.allow_button.show()

    def check(self) -> None:
        problem = password_problem(self.store, self.password.text(), s.PAST_YEAR_NEEDS_PASSWORD)
        if problem:
            set_message(self.error, problem, "danger")
            self.password.clear()
            self.password.setFocus()
            return
        self.allowed.emit()


class LostBlock(QFrame):
    """The red box that takes Collect's place when the receipt was reported lost, or when
    an old receipt shows up for a loan redeemed without it (counter.html: showLostBlock,
    showOldReceipt). It links to the case."""

    open_case = Signal(int)

    def __init__(self):
        super().__init__()
        self.setObjectName("lostBlock")
        self.case_id: int | None = None
        row = QHBoxLayout(self)
        row.setContentsMargins(24, 24, 24, 24)
        row.setSpacing(16)
        row.addWidget(icons.icon_label("alert", TONES["danger"], 30), 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(8)
        self.title = label("", "lostTitle", wrap=True)
        self.text = label("", "lostText", wrap=True)
        self.instruction = label("", "lostDo", wrap=True)
        for widget in (self.title, self.text, self.instruction):
            texts.addWidget(widget)
        self.button = button("", "dangerOutline")
        texts.addSpacing(4)
        texts.addWidget(self.button, 0, Qt.AlignmentFlag.AlignLeft)
        row.addLayout(texts, 1)
        self.button.clicked.connect(lambda: self.open_case.emit(self.case_id))
        self.hide()

    def set(self, title: str, text: str, instruction: str, case_id: int) -> None:
        self.title.setText(title)
        self.text.setText(text)
        self.instruction.setText(instruction)
        self.case_id = case_id
        self.button.setText(s.OPEN_CASE.format(number=case_number(case_id)))
        self.show()


# ------------------------------------------------- "Receipts for the boss" strip


class JobCard(QFrame):
    """One receipt waiting for the boss, with the Given back check.

    `short()`: the window is short, so the question takes the place of the first line and
    the "Boss writes" box (the question shows the line) and No and Yes stay in view (spec 6.2)."""

    def __init__(
        self, job: WriteJob, store: Store, on_resize: Callable[[], None], fresh: bool, short: Callable[[], bool],
        on_cancelled: Callable[[WriteJob, CancelledAddMoney], None] | None = None, result: str | None = None,
    ):
        super().__init__()
        self.setObjectName("jobCard")
        self.setProperty("fresh", fresh)
        self.job, self.store, self.on_resize, self.short = job, store, on_resize, short
        self.on_cancelled = on_cancelled
        self.line = calc.paper_line(job.line_date, job.line_amount)
        self.adds_money = job.type is TxType.ADD_MONEY
        if result is not None:  # cancelled: what to do now, until OK (spec 3.14)
            self._build_result(result)
            return

        # The mockup's card, made shorter: Given back sits on the top row, so the
        # Renew / Partial payment chip moves up into the "Boss writes" box.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(8)
        top = QHBoxLayout()
        top.setSpacing(10)
        number = label(str(job.job_number), "num")
        number.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(number)
        # The name, then the item on a line of its own (11 Dec 2026: in one wrapped label, its
        # Burmese item type took a whole Noto Sans Myanmar line, too tall for the strip at 690).
        names = QVBoxLayout()
        names.setSpacing(0)
        names.addWidget(label(job.customer_name, "jobName", wrap=True))
        names.addWidget(label(s.item_label(job), "jobName"))
        top.addLayout(names, 1)
        self.given_back_button = button(s.GIVEN_BACK, icon="check")
        top.addWidget(self.given_back_button)
        layout.addLayout(top)

        self.first_line = QWidget()
        first_row = QHBoxLayout(self.first_line)
        first_row.setContentsMargins(0, 0, 0, 0)
        first_row.setSpacing(8)
        first = calc.paper_line(job.first_line_date, job.first_line_amount)
        first_row.addWidget(rich(s.FIRST_LINE.format(line=bold(first)), "jobFirst"), 1)
        if job.job_date != store.today():
            first_row.addWidget(label(s.JOB_FROM_DAY.format(date=fd(job.job_date)), "small"))
        layout.addWidget(self.first_line)
        note = store.repo.get_transaction(job.transaction_id).note  # staff's note (11 Dec 2026)
        self.note = OneLine(s.NOTE_LINE.format(note=note), "jobNote") if note else None
        if self.note is not None:
            layout.addWidget(self.note)

        self.write_box = box = QFrame()
        box.setObjectName("writeBox")
        box_layout = QVBoxLayout(box)
        box_layout.setContentsMargins(12, 8, 12, 8)
        box_layout.setSpacing(0)
        caption = QHBoxLayout()
        caption.setSpacing(6)
        caption.addWidget(label(s.BOSS_WRITES, "writeCaption"))
        self.cancel_button = None
        if self.adds_money:
            # The money he gives with the line, and his Cancel: in this row, so the card is no
            # taller than the others (a short window's strip has room for only so much).
            self.give = tabular(label(s.JOB_GIVES.format(money=ks(job.money_given)), "writeGive"))
            caption.addWidget(self.give)
            caption.addStretch()
            self.cancel_button = button(s.CANCEL_ADD_MONEY, "link", icon="lock", icon_size=14)
            self.cancel_button.setProperty("variant", "compact")
            caption.addWidget(self.cancel_button)
        else:
            caption.addStretch()
            caption.addWidget(Chip(s.TYPE_NAMES[job.type], TYPE_CHIPS.get(job.type, "neutral")))
        box_layout.addLayout(caption)
        box_layout.addWidget(tabular(label(self.line, "writeLine")))
        layout.addWidget(box)

        self.confirm = ConfirmPanel(s.YES_GIVEN_BACK, s.NO_BACK_TO_BOSS)
        layout.addWidget(self.confirm)
        self.given_back_button.clicked.connect(self._ask)
        self.confirm.cancelled.connect(self._back_to_boss)
        self.confirm.confirmed.connect(lambda: self.store.give_back(self.job.id))

        self.cancel_ask = None
        if self.adds_money:
            self._build_cancel(layout)

    def _build_cancel(self, layout: QVBoxLayout) -> None:
        """Until it is given back, the boss can cancel an Add money with the password, in place:
        one line (what to do, or what went wrong) and one row, so the card hardly grows."""
        self.cancel_ask = QFrame()
        self.cancel_ask.setObjectName("confirmPanel")
        ask = QVBoxLayout(self.cancel_ask)
        ask.setContentsMargins(12, 10, 12, 12)
        ask.setSpacing(8)
        self.cancel_error = label(s.CANCEL_ADD_ASK, "cancelNote")  # the question, or what went wrong
        ask.addWidget(self.cancel_error)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.cancel_password = password_box()
        row.addWidget(self.cancel_password, 1)
        self.cancel_no = button(s.CANCEL_ADD_NO)
        self.cancel_yes = button(s.CANCEL_ADD_YES, "primary")
        row.addWidget(self.cancel_no)
        row.addWidget(self.cancel_yes)
        ask.addLayout(row)
        layout.addWidget(self.cancel_ask)
        self.cancel_ask.hide()
        # Once the boss has a phone (spec 6.12): asked on it (no QR: a card has little room).
        self.cancel_ok = BossOk(self.store, self._cancel, lambda: self._keep(), password_widgets=[self.cancel_ask],
                                compact=True)
        self.cancel_ok.panel.resized.connect(self.on_resize)
        layout.addWidget(self.cancel_ok.panel)
        self.cancel_button.clicked.connect(self._ask_cancel)
        self.cancel_no.clicked.connect(lambda: self._keep())  # not clicked's own True/False as `focus`
        self.cancel_yes.clicked.connect(self._cancel)
        self.cancel_password.returnPressed.connect(self._cancel)
        self.cancel_password.textEdited.connect(lambda _: self._say(s.CANCEL_ADD_ASK))

    def _say(self, text: str, problem: bool = False) -> None:
        self.cancel_error.setText(text)
        set_prop(self.cancel_error, "error", problem)

    def _build_result(self, text: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 14)
        layout.setSpacing(10)
        top = QHBoxLayout()
        top.setSpacing(10)
        number = label(str(self.job.job_number), "num")
        number.setAlignment(Qt.AlignmentFlag.AlignCenter)
        top.addWidget(number)
        name = s.NAME_AND_BOX.format(name=self.job.customer_name, code=s.item_label(self.job))
        top.addWidget(label(name, "jobName", wrap=True), 1)
        # OK where the other cards have Given back: no taller than they are, so the strip fits short
        # windows even with Burmese names, whose lines are taller (28 Nov 2026)
        self.ok_button = button(s.CANCELLED_ADD_OK, "primary")
        top.addWidget(self.ok_button, 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)
        self.result_text = label(text, "jobResult", wrap=True)
        layout.addWidget(self.result_text)
        layout.addStretch()
        self.given_back_button = self.cancel_button = None

    def tab_widgets(self) -> list[QWidget]:
        if self.given_back_button is None:
            return [self.ok_button]
        widgets = [self.given_back_button, self.confirm.no_button, self.confirm.yes_button]
        if self.cancel_button is not None:
            widgets += [self.cancel_button, self.cancel_password, self.cancel_no, self.cancel_yes]
        return widgets

    def _ask(self) -> None:
        self.given_back_button.hide()
        if self.cancel_ask is not None:
            self._keep(focus=False)
        if self.short():
            self.first_line.hide()
            self.write_box.hide()
        if self.adds_money:
            question = s.GIVEN_BACK_QUESTION_ADD.format(line=self.line, money=ks(self.job.money_given))
        else:
            question = s.GIVEN_BACK_QUESTION.format(line=self.line)
        self.confirm.ask(question)
        self.on_resize()

    def _back_to_boss(self) -> None:
        self.first_line.show()
        self.write_box.show()
        self.given_back_button.show()
        self.given_back_button.setFocus()
        self.on_resize()

    def _ask_cancel(self) -> None:
        self.given_back_button.hide()
        if self.short():  # as Given back's question: the card hardly grows
            self.first_line.hide()
            self.write_box.hide()
        self.cancel_password.clear()
        self._say(s.CANCEL_ADD_ASK)
        if self.cancel_ok.phones():
            self._cancel()  # his phone is asked
            return
        self.cancel_ask.show()
        self.cancel_password.setFocus()
        self.on_resize()

    def _keep(self, focus: bool = True) -> None:
        self.cancel_ask.hide()
        self.cancel_ok.close()
        self.cancel_password.clear()
        if focus:  # back from the cancel's question (not Given back's, which shows its own)
            self.given_back_button.show()
            self.first_line.show()
            self.write_box.show()
        if focus:
            self.cancel_button.setFocus()
        self.on_resize()

    def _cancel(self) -> None:
        job = self.job
        action = s.ACTION_CANCEL_ADD.format(loan=s.loan_label(job.item_code, job.customer_name),
                                           money=ks(job.money_given))
        how = self.cancel_ok.check(action, job.loan_id)
        if how == ASK:
            self.on_resize()
            return
        if how == PASSWORD:
            self.cancel_ask.show()
            problem = password_problem(self.store, self.cancel_password.text(), s.CANCEL_ADD_NEEDS_PASSWORD)
            if problem:
                self._say(problem, problem=True)
                self.cancel_password.clear()
                self.cancel_password.setFocus()
                return
        try:
            cancelled = self.store.cancel_add_money(self.job.id, s.CANCEL_ADD_REASON)
        except RepoError as error:
            self._say(s.SAVE_FAILED.format(reason=error), problem=True)
            self.cancel_error.setWordWrap(True)
            self.on_resize()
            return
        log.info("Add money cancelled by the boss: %s (receipt No. %s)", self.job.item_code, self.job.job_number)
        if self.on_cancelled is not None:
            self.on_cancelled(self.job, cancelled)


class JobStrip(QWidget):
    """The receipts for the boss to write, oldest first.

    Full strip: one row of cards; more than fit scroll sideways, with "+n more".
    Its Hide link folds it into a slim bar with the count ("3 receipts for the
    boss · Show"), and clicking the bar opens it again, at any window size.
    Until staff choose, short windows (`compact`) start with the bar, so the
    search and the customer cards fit, and tall windows with the full strip.
    The choice is kept until the tray is empty again. The main window moves the
    bar into its header row (move_bar_to), where it costs no height.
    """

    MIN_CARD_WIDTH = 400  # cards share the row, like the mockup's grid; never narrower, so "No, back to boss" fits

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.compact = False
        self.user_open: bool | None = None  # Show (True) or Hide (False) pressed; None: by window height
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.bar = self._build_bar()
        outer.addWidget(self.bar)
        self.panel = QFrame()
        self.panel.setObjectName("strip")
        outer.addWidget(self.panel)
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(24, 16, 24, 16)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(14)
        tray = QLabel()
        tray.setObjectName("iconBox")
        tray.setFixedSize(44, 44)
        tray.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tray.setPixmap(icons.pixmap("tray", TONES["warning"], 24))
        header.addWidget(tray)
        heading = QVBoxLayout()
        heading.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(10)
        self.title = label(s.STRIP_TITLE, "h2")
        title_row.addWidget(self.title)
        self.count = label("", "countBadge")
        self.count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_row.addWidget(self.count)
        title_row.addStretch()
        heading.addLayout(title_row)
        heading.addWidget(label(s.STRIP_SUBTITLE, "secondary"))
        header.addLayout(heading, 1)
        self.more = label("", "secondaryStrong")
        header.addWidget(self.more, 0, Qt.AlignmentFlag.AlignBottom)
        self.hide_button = button(s.STRIP_HIDE, "link")
        header.addWidget(self.hide_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(header)

        self.empty = label(s.STRIP_EMPTY, "stripEmpty")
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(self.empty)
        self.row_widget = QWidget()
        self.row = QHBoxLayout(self.row_widget)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(12)
        self.scroll = scroll_area(self.row_widget, horizontal=True)
        layout.addWidget(self.scroll)
        # Cards a batch at a time as the row is scrolled sideways, before the stretch at the end.
        self.batches = Batches(
            self.scroll, self._job_card, lambda card, _: self.row.insertWidget(self.row.count() - 1, card, 0, Qt.AlignmentFlag.AlignTop),
            horizontal=True,
        )
        self.batches.added.connect(self._cards_added)
        bar = self.scroll.horizontalScrollBar()
        bar.valueChanged.connect(self.update_more)
        bar.rangeChanged.connect(self.update_more)
        self.cards: list[JobCard] = []
        self.results: dict[int, tuple[WriteJob, str]] = {}  # an Add money just cancelled: what to do now, until OK
        self._seen: set[int] | None = None  # job ids already shown, to spot the one just added
        self._fresh: int | None = None
        self.bar.clicked.connect(self.expand)
        self.hide_button.clicked.connect(self.collapse)
        store.jobs_changed.connect(self.refresh)
        store.day_changed.connect(self.refresh)
        self.refresh()

    def _build_bar(self) -> ClickableCard:
        """3 receipts for the boss · Show"""
        bar = ClickableCard("stripBar")
        row = QHBoxLayout(bar)
        row.setContentsMargins(6, 6, 10, 6)
        row.setSpacing(6)
        tray = QLabel()
        tray.setObjectName("barIcon")
        tray.setFixedSize(32, 32)
        tray.setAlignment(Qt.AlignmentFlag.AlignCenter)
        tray.setPixmap(icons.pixmap("tray", TONES["warning"], 18))
        row.addWidget(tray)
        self.bar_text = label("", "barText")
        row.addWidget(self.bar_text)
        self.bar_dot = label("·", "barDot")
        row.addWidget(self.bar_dot)
        self.bar_show = label(s.STRIP_SHOW, "barAction")
        row.addWidget(self.bar_show)
        row.addStretch()
        return bar

    def move_bar_to(self, layout: QHBoxLayout) -> None:
        """Put the slim bar in the window's header row; the strip then holds only the full strip."""
        self.layout().removeWidget(self.bar)
        layout.addWidget(self.bar)
        self._show_mode()

    def set_compact(self, compact: bool) -> None:
        if compact != self.compact:
            self.compact = compact
            # A short window: less room around the cards, as the Counter's cards have (11 Dec 2026:
            # an Add money card asking the boss, with its item type in Burmese, didn't fit at 690).
            self.panel.layout().setContentsMargins(24, 10 if compact else 16, 24, 10 if compact else 16)
            self.panel.layout().setSpacing(8 if compact else 12)
            self._show_mode()

    def expand(self) -> None:
        """Show: the full strip."""
        self.user_open = True
        self._show_mode()
        self.hide_button.setFocus()  # Tab goes on to the first Given back

    def collapse(self) -> None:
        """Hide: the slim bar."""
        self.user_open = False
        self._show_mode()
        self.bar.setFocus()

    def is_full(self) -> bool:
        """The full strip is showing, not the bar."""
        return self.user_open if self.user_open is not None else not self.compact

    def _show_mode(self) -> None:
        full = self.is_full()
        self.panel.setVisible(full)
        self.bar.setVisible(not full)
        if self.bar.parentWidget() is not self:  # the bar is in the header: nothing left here
            self.setVisible(full)
        if full:
            self._fit()

    def refresh(self) -> None:
        had_receipts = bool(self.cards)
        jobs = self.store.repo.open_write_jobs()  # oldest first
        shown = [job for job, _ in self.results.values()] + jobs
        if had_receipts and not shown:
            self.user_open = None  # the tray is empty: back to the size's own choice
        ids = {job.id for job in jobs}
        if self._seen is not None and ids - self._seen:
            self._fresh = max(ids - self._seen)  # just collected: highlighted like in the mockup
        self._seen = ids
        self.count.setText(str(len(jobs)))
        set_prop(self.count, "empty", not jobs)
        clear_layout(self.row)
        self.row.addStretch()
        self.cards = []
        self.batches.reset(shown)
        self.empty.setVisible(not shown)
        self.scroll.setVisible(bool(shown))

        self.bar_text.setText(s.strip_bar(len(jobs)) if jobs else s.STRIP_BAR_EMPTY)
        set_prop(self.bar_text, "empty", not jobs)
        self._show_mode()
        self._fit()

    def _available(self) -> int:
        """Width for the cards: inside the panel's border and margins (worked out
        from this widget's width, as the panel may be hidden or not resized yet)."""
        self.panel.ensurePolished()
        margins = self.panel.layout().contentsMargins()
        return self.width() - 2 * self.panel.frameWidth() - margins.left() - margins.right()

    def card_width(self) -> int:
        """As many cards as fit side by side share the row."""
        gap, available = self.row.spacing(), self._available()
        columns = max(1, (available + gap) // (self.MIN_CARD_WIDTH + gap))
        return max(self.MIN_CARD_WIDTH, (available - gap * (columns - 1)) // columns)

    def _fit(self) -> None:
        """As tall as the tallest card, plus the sideways scroll bar only when it is needed.

        Worked out from the card sizes, because Qt may not have laid out new cards yet.
        """
        width = self.card_width()
        height = 0
        for card in self.cards:
            card.setFixedWidth(width)
            card.ensurePolished()
            height = max(height, card.sizeHint().height(), card.heightForWidth(width))
        total = len(self.cards) * width + max(0, len(self.cards) - 1) * self.row.spacing()
        bar = self.scroll.horizontalScrollBar().sizeHint().height() if total > self._available() else 0
        self.scroll.setFixedHeight(height + bar)
        QTimer.singleShot(0, self.update_more)

    def _job_card(self, job: WriteJob) -> JobCard:
        result = self.results.get(job.id)
        card = JobCard(
            job, self.store, self._fit, job.id == self._fresh, lambda: self.compact, self._cancelled,
            result[1] if result else None,
        )
        if result is not None:
            card.ok_button.clicked.connect(lambda: self.forget(job.id))
        self.cards.append(card)
        return card

    def _cancelled(self, job: WriteJob, cancelled: CancelledAddMoney) -> None:
        """The boss cancelled an Add money: its card says so (and to give the interest back) until OK."""
        text = s.CANCELLED_ADD.format(name=cancelled.customer_name, code=s.item_label_en(cancelled))
        if cancelled.interest:
            text += " " + s.CANCELLED_ADD_INTEREST.format(interest=ks(cancelled.interest), name=cancelled.customer_name)
        self.results[job.id] = (job, text)
        self.user_open = True  # open while it says what to do, even if the tray is now empty
        self.refresh()
        card = next((card for card in self.cards if card.job.id == job.id), None)
        if card is not None:
            card.ok_button.setFocus()

    def forget(self, job_id: int) -> None:
        if self.results.pop(job_id, None) is not None:
            self.refresh()

    def _cards_added(self) -> None:
        tab_after(self.hide_button, [widget for card in self.cards for widget in card.tab_widgets()])
        if self.is_full():
            self._fit()

    def hidden_cards(self) -> int:
        """How many cards are not fully in view (those not made yet too)."""
        left = self.scroll.horizontalScrollBar().value()
        right = left + self.scroll.viewport().width()
        made = sum(1 for card in self.cards if card.x() < left or card.x() + card.width() > right)
        return made + self.batches.left()

    def update_more(self) -> None:
        hidden = self.hidden_cards() if self.cards else 0
        self.more.setText(s.STRIP_MORE.format(n=hidden) if hidden else "")

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self._fit)


# ------------------------------------------------------- "Money to count" strip


class CountCard(QFrame):
    """One payment waiting to be counted, with Counted ✓ and Cancel; or, for a moment
    after either (`result`), what became of it, in the same place and with no buttons."""

    def __init__(self, job: CountJob, today: date, fresh: bool, result: str | None):
        super().__init__()
        self.setObjectName("jobCard")
        self.setProperty("fresh", fresh)
        self.job = job
        self.result = result
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 5, 10, 5)
        row.setSpacing(12)
        texts = QVBoxLayout()
        texts.setSpacing(2)
        top = QHBoxLayout()
        top.setSpacing(8)
        top.addWidget(label(s.COUNT_NUMBER.format(n=job.job_number), "countNumber"))
        top.addWidget(label(job.customer_name, "jobName", wrap=True), 1)
        if job.job_date != today:
            top.addWidget(label(s.JOB_FROM_DAY.format(date=fd(job.job_date)), "small"))
        top.addWidget(Chip(s.TYPE_NAMES[job.type], TYPE_CHIPS.get(job.type, "neutral")))
        texts.addLayout(top)
        self.code = self.amount = self.counted_button = self.cancel_button = None
        if result is None:
            details = QHBoxLayout()
            details.setSpacing(12)
            # The item number from Send to count (11 Dec 2026; from 24 Nov only after Counted ✓)
            self.code = label(s.item_label(job), "countCode")
            details.addWidget(self.code)
            self.amount = tabular(label(s.COUNT_AMOUNT.format(total=ks(job.total)), "countAmount"))
            details.addWidget(self.amount)
            details.addStretch()
            texts.addLayout(details)
            row.addLayout(texts, 1)
            buttons = QVBoxLayout()
            buttons.setSpacing(0)
            self.counted_button = button(s.COUNTED, "primary")
            self.cancel_button = button(s.COUNT_CANCEL, "link")
            for widget in (self.counted_button, self.cancel_button):
                widget.setProperty("variant", "compact")
                # By mouse, the cursor stays where the other staff member is typing.
                widget.setFocusPolicy(Qt.FocusPolicy.TabFocus)
                buttons.addWidget(widget)
            row.addLayout(buttons)
        else:
            texts.addWidget(label(result, "countResult", wrap=True))
            row.addLayout(texts, 1)

    def tab_widgets(self) -> list[QWidget]:
        return [] if self.counted_button is None else [self.counted_button, self.cancel_button]


class CountStrip(QFrame):
    """The payments sent to be counted, oldest first, in one row (spec 3.12). It shows
    only while there is something in it. After Counted ✓ or Cancel the card stays for a
    moment saying what happened, so the others don't move under the mouse and a
    double-click can't press the next card's button."""

    MIN_CARD_WIDTH = 500  # cards share the row; never narrower than this
    RESULT_MS = 10_000  # how long a card says what happened
    focus_left = Signal()  # the keyboard was on a button that has gone

    def __init__(self, store: Store, tab_anchor: QWidget):
        """`tab_anchor`: its buttons come after this in the Tab order."""
        super().__init__()
        self.setObjectName("strip")
        self.store, self.tab_anchor = store, tab_anchor
        self.results: dict[int, tuple[CountJob, str]] = {}  # job id -> the job and what happened
        self.cards: list[CountCard] = []
        self._seen: set[int] | None = None  # job ids already shown, to spot the one just sent
        self._fresh: int | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 6, 16, 6)
        outer.setSpacing(8)
        self.columns = QHBoxLayout()
        self.columns.setSpacing(14)
        self.heading = QWidget()
        heading = QVBoxLayout(self.heading)
        heading.setContentsMargins(0, 0, 0, 0)
        heading.setSpacing(2)
        title_row = QHBoxLayout()
        title_row.setSpacing(8)
        self.title = label(s.COUNT_STRIP_TITLE, "h3")
        title_row.addWidget(self.title)
        self.count = label("", "countBadge")
        self.count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        title_row.addWidget(self.count)
        heading.addLayout(title_row)
        self.more = label("", "secondaryStrong")
        heading.addWidget(self.more)
        heading.addStretch()
        self.columns.addWidget(self.heading)
        self.row_widget = QWidget()
        self.row = QHBoxLayout(self.row_widget)
        self.row.setContentsMargins(0, 0, 0, 0)
        self.row.setSpacing(10)
        self.scroll = scroll_area(self.row_widget, horizontal=True)
        self.columns.addWidget(self.scroll, 1)
        outer.addLayout(self.columns)
        self.error = message("", "danger")
        self.error.hide()
        outer.addWidget(self.error)
        self.batches = Batches(
            self.scroll, self._card, lambda card, _: self.row.insertWidget(self.row.count() - 1, card, 0, Qt.AlignmentFlag.AlignTop),
            horizontal=True,
        )
        self.batches.added.connect(self._cards_added)
        bar = self.scroll.horizontalScrollBar()
        bar.valueChanged.connect(self.update_more)
        bar.rangeChanged.connect(self.update_more)
        store.counts_changed.connect(self.refresh)
        store.day_changed.connect(self.refresh)
        self.refresh()

    def refresh(self) -> None:
        waiting = self.store.repo.waiting_count_jobs()  # oldest first
        ids = {job.id for job in waiting}
        if self._seen is not None and ids - self._seen:
            self._fresh = max(ids - self._seen)
        self._seen = ids
        self.count.setText(str(len(waiting)))
        set_prop(self.count, "empty", not waiting)
        clear_layout(self.row)
        self.row.addStretch()
        self.cards = []
        shown = waiting + [job for job, _ in self.results.values()]
        self.batches.reset(sorted(shown, key=lambda job: (job.job_date, job.job_number)))
        self.setVisible(bool(shown))
        self._fit()

    def _card(self, job: CountJob) -> CountCard:
        result = self.results.get(job.id)
        card = CountCard(job, self.store.today(), job.id == self._fresh, result[1] if result else None)
        if result is None:
            card.counted_button.clicked.connect(lambda: self._counted(card))
            card.cancel_button.clicked.connect(lambda: self._cancel(card))
        self.cards.append(card)
        return card

    def _cards_added(self) -> None:
        tab_after(self.tab_anchor, [widget for card in self.cards for widget in card.tab_widgets()])
        self._fit()

    def _counted(self, card: CountCard) -> None:
        had_focus = card.isAncestorOf(QApplication.focusWidget())
        job = card.job
        try:
            result = self.store.count_job_counted(job.id)
        except RepoError as error:
            set_message(self.error, s.COUNT_FAILED.format(n=job.job_number, reason=error), "danger")
            return
        text = s.COUNT_SAVED_REDEEM if result.write_job is None else s.COUNT_SAVED_TRAY.format(n=result.write_job.job_number)
        self._finished(job, text, had_focus)

    def _cancel(self, card: CountCard) -> None:
        had_focus = card.isAncestorOf(QApplication.focusWidget())
        job = card.job
        try:
            self.store.cancel_count_job(job.id)
        except RepoError as error:
            set_message(self.error, s.COUNT_FAILED.format(n=job.job_number, reason=error), "danger")
            return
        self._finished(job, s.COUNT_CANCELLED, had_focus)

    def _finished(self, job: CountJob, text: str, had_focus: bool) -> None:
        self.error.hide()
        self.results[job.id] = (job, text)
        QTimer.singleShot(self.RESULT_MS, self, lambda: self.forget(job.id))
        self.refresh()
        if had_focus:
            self.focus_left.emit()

    def forget(self, job_id: int) -> None:
        """The moment is over: its card goes."""
        if self.results.pop(job_id, None) is not None:
            self.refresh()

    def _available(self) -> int:
        """Width for the cards, worked out from this widget's width (the row may not be laid out yet)."""
        self.ensurePolished()
        margins = self.layout().contentsMargins()
        return (
            self.width() - 2 * self.frameWidth() - margins.left() - margins.right()
            - self.heading.sizeHint().width() - self.columns.spacing()
        )

    def card_width(self) -> int:
        gap, available = self.row.spacing(), self._available()
        columns = max(1, (available + gap) // (self.MIN_CARD_WIDTH + gap))
        return max(self.MIN_CARD_WIDTH, (available - gap * (columns - 1)) // columns)

    def _fit(self) -> None:
        """As tall as the tallest card, plus the sideways scroll bar only when it is needed."""
        width = self.card_width()
        height = 0
        for card in self.cards:
            card.setFixedWidth(width)
            card.ensurePolished()
            height = max(height, card.sizeHint().height(), card.heightForWidth(width))
        total = len(self.cards) * width + max(0, len(self.cards) - 1) * self.row.spacing()
        bar = self.scroll.horizontalScrollBar().sizeHint().height() if total > self._available() else 0
        self.scroll.setFixedHeight(height + bar)
        QTimer.singleShot(0, self, self.update_more)

    def update_more(self) -> None:
        left = self.scroll.horizontalScrollBar().value()
        right = left + self.scroll.viewport().width()
        hidden = sum(1 for card in self.cards if card.x() < left or card.x() + card.width() > right) + self.batches.left()
        self.more.setText(s.STRIP_MORE.format(n=hidden) if hidden else "")

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event: QShowEvent) -> None:
        super().showEvent(event)
        QTimer.singleShot(0, self, self._fit)


# ---------------------------------------------------------------- the screen


class CounterScreen(QWidget):
    open_case = Signal(int)  # "Open case LR-12" on the red lost-receipt box

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.loan: Loan | None = None
        self._lines: list[ReceiptLine] = []
        self._transactions: list[Transaction] = []
        self.receipt_expanded = False
        self.mode = REDEEM
        self.renew_months: Decimal | None = None
        self._month_keys: list[Decimal] | None = None
        self._last_search: tuple | None = None
        self.allowed_past_loan: int | None = None  # past its 1-year date: the boss allowed this payment
        self.past_year_ok: int | None = None  # ... and the OK it carries (a change-log row)
        self.result_cards: list[ClickableCard] = []
        self._quote_total: int | None = None
        self._confirm_detail = ""
        self._action: tuple[str, object] | None = None
        self.compact = False  # a short window: see _set_compact

        self.outer = QVBoxLayout(self)
        outer = self.outer
        self.strip = JobStrip(store)
        outer.addWidget(self.strip)
        self.count_strip = CountStrip(store, self.strip.hide_button)
        self.count_strip.focus_left.connect(self._back_to_work)
        outer.addWidget(self.count_strip)
        columns = QHBoxLayout()
        columns.setSpacing(24)
        columns.addWidget(self._build_left())
        columns.addWidget(self._build_right(), 1)
        outer.addLayout(columns, 1)

        store.jobs_changed.connect(self._data_changed)
        store.loans_changed.connect(self._data_changed)
        store.day_changed.connect(self._day_changed)
        self._apply_spacing()

    # ------------------------------------------------------- short windows

    SHORT = 900  # below this height (1366×768 gives about 620) the screen is "compact"

    def _set_compact(self, compact: bool) -> None:
        """Short windows: the receipts strip becomes a slim bar and the spacing
        tightens, so the search and the customer cards fit without scrolling.
        Tall windows keep the full strip and the mockup's spacing."""
        if compact == self.compact:
            return
        self.compact = compact
        self.strip.set_compact(compact)
        self._apply_spacing()
        if self._last_search:
            self._show_results()  # the customer cards take the new spacing

    def _apply_spacing(self) -> None:
        compact = self.compact
        gap = 10 if compact else 20
        self.outer.setContentsMargins(32, gap, 32, gap)
        self.outer.setSpacing(gap)
        self.left_layout.setSpacing(gap)
        padding = 14 if compact else 24
        for card in (self.find_card, self.pick_card):
            card.body.setContentsMargins(24, padding, 24, padding)
        self.find_card.body.setSpacing(7 if compact else 14)  # 7, not 10: room for its title in Burmese (11 Dec 2026)
        self.pick_card.body.setSpacing(8 if compact else 14)
        self.cards_layout.setSpacing(6 if compact else 10)

    # ---------------------------------------------------------- left column

    def _build_left(self) -> QWidget:
        column = QWidget()
        layout = QVBoxLayout(column)
        layout.setContentsMargins(0, 0, 0, 0)
        self.left_layout = layout

        find = Card(s.FIND_TITLE)
        self.find_card = find
        # Empty, with the cursor in it: a pawn date is never today, so there is no useful default.
        self.date_input = DateInput(None, today=self.store.today)
        self.amount_input = MoneyInput()
        inputs = QHBoxLayout()
        inputs.setSpacing(12)
        inputs.addLayout(field(s.ORIGINAL_DATE, self.date_input), 1)
        inputs.addLayout(field(s.ORIGINAL_AMOUNT, SuffixField(self.amount_input, s.KS)), 1)
        find.body.addLayout(inputs)
        self.search_button = button(s.SEARCH, "primary", icon="search", icon_size=20)
        self.search_button.setObjectName("searchButton")
        find.body.addWidget(self.search_button)
        self.find_message = Notice("warning")
        find.body.addWidget(self.find_message)
        layout.addWidget(find)

        pick = Card(s.PICK_TITLE)
        self.pick_card = pick
        self.pick_prompt = label(s.PICK_WAITING, "secondary", wrap=True)
        pick.body.addWidget(self.pick_prompt)
        self.no_match = Notice("warning")
        pick.body.addWidget(self.no_match)
        self.results_head = QWidget()
        head = QVBoxLayout(self.results_head)
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(2)
        self.match_count = label("", "secondaryStrong", wrap=True)
        self.pick_hint = label(s.PICK_HINT, "small", wrap=True)
        head.addWidget(self.match_count)
        head.addWidget(self.pick_hint)
        self.results_head.hide()
        pick.body.addWidget(self.results_head)
        cards = QWidget()
        self.cards_layout = QVBoxLayout(cards)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(10)
        self.cards_layout.addStretch()
        results = scroll_area(cards)
        pick.body.addWidget(results, 1)
        layout.addWidget(pick, 1)
        # Cards a batch at a time (a first line many loans share), before the stretch at the end.
        self.result_batches = Batches(
            results, self._loan_card, lambda card, _: self.cards_layout.insertWidget(self.cards_layout.count() - 1, card)
        )
        self.result_batches.added.connect(self._results_added)

        self.search_button.clicked.connect(self.search)
        self.date_input.submitted.connect(self._date_entered)
        self.date_input.picked.connect(self.amount_input.setFocus)  # the amount is next
        self.amount_input.returnPressed.connect(self.search)

        area = FitScrollArea(column)  # scrolls instead of squashing if space is short
        area.setFixedWidth(440)  # the mockup's widest; room for the date and amount side by side
        return area

    def _date_entered(self) -> None:
        """Enter in the date box: with no amount yet, on to the amount box, as Tab (Search,
        or Enter in the empty amount box, finds every loan from that day); else Search."""
        if self.date_input.value() is not None and not self.amount_input.value():
            self.find_message.hide()
            self.amount_input.setFocus()
            return
        self.search()

    def search(self) -> None:
        """By the receipt's first line: the date and amount, or the date alone (every loan
        from that day; the cards come a batch at a time, so a busy day is quick too)."""
        day = self.date_input.value()
        if day is None:
            self.find_message.set(s.ENTER_DATE, "warning")
            self.date_input.setFocus()
            return
        amount = self.amount_input.value() or None
        self.find_message.hide()
        self._last_search = (day, amount)
        self.loan = None
        self.stack.setCurrentWidget(self.start_page)
        self._show_results(focus=True)

    def _show_results(self, focus: bool = False) -> None:
        day, amount = self._last_search
        loans = self.store.repo.find_loans(day, amount)
        clear_layout(self.cards_layout)
        self.cards_layout.addStretch()
        self.result_cards = []
        self.result_batches.reset(loans)
        self.pick_prompt.hide()
        if loans:
            self.no_match.hide()
            self.match_count.setText(s.matches(len(loans), day, amount))
            self.results_head.show()
        else:
            self.results_head.hide()
            go_live = self.store.repo.go_live_date()
            if go_live and day < go_live:  # an old loan, still in the paper book (spec 10.6)
                self.no_match.set(s.BEFORE_GO_LIVE_COUNTER.format(date=fd(go_live)), "warning")
            elif amount is None:
                self.no_match.set(s.NO_MATCH_DAY.format(date=fd(day)), "warning", s.NO_MATCH_DAY_CHECK)
            else:
                self.no_match.set(s.NO_MATCH.format(date=fd(day), amount=ks(amount)), "warning", s.NO_MATCH_CHECK)
        self._mark_selected()
        if focus and self.result_cards:
            self.result_cards[0].setFocus()

    def _loan_card(self, loan: Loan) -> ClickableCard:
        card = ClickableCard("loanCard")
        card.loan_id = loan.id
        layout = QVBoxLayout(card)
        layout.setContentsMargins(18, 10 if self.compact else 16, 18, 10 if self.compact else 16)
        layout.setSpacing(2 if self.compact else 4)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(label(loan.customer_name, "cardName", wrap=True), 1)
        chips = loan_chips(loan, self.store.today())
        roomy = len(chips) == 1 and loan.count_number is None  # otherwise they get a row of their own
        for text, kind in chips if roomy else ():
            top.addWidget(Chip(text, kind), 0, Qt.AlignmentFlag.AlignTop)
        layout.addLayout(top)
        if not roomy:
            own_row = QHBoxLayout()
            own_row.setSpacing(6)
            for text, kind in chips:
                own_row.addWidget(Chip(text, kind))
            own_row.addStretch()
            layout.addLayout(own_row)
        layout.addWidget(label(loan.address, "address", wrap=True))
        by_day = self._last_search is not None and self._last_search[1] is None  # each card shows its amount
        about = s.CARD_AMOUNT.format(amount=ks(loan.original_amount), description=loan.description)
        layout.addWidget(label(about if by_day else loan.description, "small", wrap=True))
        card.clicked.connect(lambda loan_id=loan.id: self.pick(loan_id))
        self.result_cards.append(card)
        return card

    def _results_added(self) -> None:
        tab_after(self.search_button, self.result_cards)
        self._mark_selected()

    def _mark_selected(self) -> None:
        for card in self.result_cards:
            set_prop(card, "selected", self.loan is not None and card.loan_id == self.loan.id)

    def pick(self, loan_id: int) -> None:
        self.cancelled_note.hide()
        self.loan = self.store.repo.get_loan(loan_id)
        self.allowed_past_loan = None  # a new payment: past its 1-year date, the boss allows it again
        self.past_year.close_ask()
        self.mode = REDEEM
        self.mode_control.set_current(REDEEM)
        self.renew_months = None
        self._month_keys = None
        self.receipt_expanded = False
        self.payoff_input.setText("")
        self.note_input.clear()  # a new customer's payment: a note of its own
        self._reset_add_money()
        self._fill_loan()
        self.stack.setCurrentWidget(self.loan_page)
        self.loan_scroll.verticalScrollBar().setValue(0)
        self._mark_selected()
        if self.main_button.isVisibleTo(self):
            self.main_button.setFocus()

    # --------------------------------------------------------- right column

    def _build_right(self) -> QWidget:
        self.stack = QStackedWidget()
        self.start_page = self._build_start()

        content = QWidget()
        self.loan_grid = QGridLayout(content)
        self.loan_grid.setContentsMargins(0, 0, 0, 0)
        self.loan_grid.setSpacing(20)
        self.summary_card = self._build_summary()
        self.receipt_card = self._build_receipt()
        self.collect_area = QWidget()
        collect = QVBoxLayout(self.collect_area)
        collect.setContentsMargins(0, 0, 0, 0)
        # Spec 3.15: today's payment on this loan, and its Cancel (the wrong loan)
        self.cancel_box = CancelPaymentBox(self.store)
        self.cancel_box.cancelled.connect(self._payment_cancelled)
        collect.addWidget(self.cancel_box)
        self.collect_card = self._build_collect()
        collect.addWidget(self.collect_card)
        self.done_notice = Notice("neutral", size="large")
        collect.addWidget(self.done_notice)
        self._wide: bool | None = None
        self._arrange(wide=False)
        self.loan_scroll = scroll_area(content)
        self.loan_page = QWidget()
        page = QVBoxLayout(self.loan_page)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(12)
        # At the top, always in view: an item past its 1-year date (spec 6.2).
        self.past_year = PastYearBox(self.store)
        self.past_year.allowed.connect(self._past_year_allowed)
        page.addWidget(self.past_year)
        page.addWidget(self.loan_scroll, 1)
        page.addWidget(self._build_total())  # pinned: always in view
        # In Total to collect's place, so it is in view too: a receipt reported lost,
        # or an old receipt of a loan redeemed without it.
        self.lost_block = LostBlock()
        self.lost_block.open_case.connect(self.open_case)
        page.addWidget(self.lost_block)
        self.waiting_notice = Notice("warning")  # there too: the money is being counted
        page.addWidget(self.waiting_notice)

        self.result_card = Card()
        self.result_card.body.setSpacing(16)
        self.result_page = scroll_area(self.result_card)

        self.paper_page = PaperPage(self.store)  # stage 6: payments taken on paper
        self.paper_page.back.connect(self.next_customer)
        self.paper_scroll = scroll_area(self.paper_page)
        for widget in (self.start_page, self.loan_page, self.result_page, self.paper_scroll):
            self.stack.addWidget(widget)
        self.paper_button.clicked.connect(self.open_paper)
        # Above it: a payment just cancelled on the wrong loan, and what to do now (spec 3.15), while
        # the Counter is cleared for the next customer
        right = QWidget()
        column = QVBoxLayout(right)
        column.setContentsMargins(0, 0, 0, 0)
        column.setSpacing(12)
        self.cancelled_note = Notice("success", size="large")
        self.cancelled_note.hide()
        column.addWidget(self.cancelled_note)
        column.addWidget(self.stack, 1)
        return right

    def _build_start(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        card = QFrame()
        card.setObjectName("startCard")
        body = QVBoxLayout(card)
        body.setContentsMargins(32, 56, 32, 56)
        body.setSpacing(10)
        body.addWidget(icons.icon_label("receipt", SECONDARY, 44, 1.6), 0, Qt.AlignmentFlag.AlignHCenter)
        title = label(s.START_TITLE, "startTitle")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        body.addWidget(title)
        hint = label(s.START_HINT, "startHint", wrap=True)
        hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # Centred at 440px wide, like the mockup. Qt sizes a centred, wrapping label
        # as one line, so give it the height of the wrapped text.
        hint.setFixedWidth(440)
        hint.ensurePolished()
        hint.setMinimumHeight(hint.heightForWidth(440))
        body.addWidget(hint, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(card)
        # Stage 6 (25 Nov 2026): payments taken on paper while the PC was off, entered later
        paper = QHBoxLayout()
        paper.setSpacing(10)
        self.paper_button = button(s.PAPER_LINK, "link")
        paper.addWidget(self.paper_button)
        paper.addWidget(label(s.PAPER_LINK_HINT, "secondary"))
        paper.addStretch()
        layout.addSpacing(8)
        layout.addLayout(paper)
        layout.addStretch()
        return page

    def open_paper(self) -> None:
        """Enter payments taken on paper: the page in place of the loan (the boss's OK for each day)."""
        self.cancelled_note.hide()
        self.stack.setCurrentWidget(self.paper_scroll)
        self.paper_page.day_input.start_typing()

    WIDE = 1240  # right column width from which Collect (with its four actions, spec 3.14) fits beside the summary

    def _arrange(self, wide: bool) -> None:
        """Narrow: summary, receipt and Collect stacked. Wide: Collect in its own column."""
        if wide == self._wide:
            return
        self._wide = wide
        grid = self.loan_grid
        for card in (self.summary_card, self.receipt_card, self.collect_area):
            grid.removeWidget(card)
        for index in range(4):
            grid.setRowStretch(index, 0)
            grid.setColumnStretch(index % 2, 0)
        top = Qt.AlignmentFlag.AlignTop
        grid.addWidget(self.summary_card, 0, 0, top)
        grid.addWidget(self.receipt_card, 1, 0, top)
        if wide:
            grid.addWidget(self.collect_area, 0, 1, 2, 1, top)
            grid.setColumnStretch(1, 1)
            grid.setRowStretch(1, 1)
        else:
            grid.addWidget(self.collect_area, 2, 0, top)
            grid.setRowStretch(2, 1)
        grid.setColumnStretch(0, 1)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._arrange(self.stack.width() >= self.WIDE)
        self._set_compact(self.height() < self.SHORT)

    def _fill_loan(self) -> None:
        self._lines = self.store.repo.receipt_lines(self.loan.id)
        self._transactions = self.store.repo.transactions_for_loan(self.loan.id)
        self._fill_summary()
        self._fill_receipt()
        self._refresh_collect()

    def _closed_on(self) -> date | None:
        """The day a done or forfeited loan was closed."""
        if self.loan.done_date:
            return self.loan.done_date
        closing = [t for t in self._transactions if t.type in (TxType.REDEEM, TxType.FORFEIT)]
        return closing[-1].business_date if closing else None

    # -------------------------------------------------------------- summary

    def _build_summary(self) -> QWidget:
        card = Card()
        card.body.setSpacing(20)
        # The item, big, so it can be fetched while the money is counted (spec 3.12).
        self.item_band = QFrame()
        self.item_band.setObjectName("itemBand")
        band = QHBoxLayout(self.item_band)
        band.setContentsMargins(16, 8, 16, 8)
        band.setSpacing(14)
        band.addWidget(icons.icon_label("package", TEXT, 32, 1.6))
        band_texts = QVBoxLayout()
        band_texts.setSpacing(0)
        self.item_caption = label(s.ITEM_CAPTION, "fetchCaption")
        self.item_code = label("", "itemCode")
        band_texts.addWidget(self.item_caption)
        band_texts.addWidget(self.item_code)
        band.addLayout(band_texts, 1)
        card.body.addWidget(self.item_band)
        top = QHBoxLayout()
        top.setSpacing(12)
        who = QVBoxLayout()
        who.setSpacing(4)
        self.sum_name = label("", "h1", wrap=True)
        self.sum_address = label("", "summaryAddress", wrap=True)
        self.sum_description = label("", "secondary", wrap=True)
        for widget in (self.sum_name, self.sum_address, self.sum_description):
            who.addWidget(widget)
        top.addLayout(who, 1)
        status = QVBoxLayout()
        status.setSpacing(6)
        self.sum_chips = QHBoxLayout()
        self.sum_chips.setSpacing(6)
        status.addLayout(self.sum_chips)
        self.sum_forfeit = label("", "small")
        self.sum_forfeit.setAlignment(Qt.AlignmentFlag.AlignRight)
        status.addWidget(self.sum_forfeit)
        self.special_switch = Switch(s.SPECIAL_RATE)
        status.addWidget(self.special_switch, 0, Qt.AlignmentFlag.AlignRight)
        status.addStretch()
        top.addLayout(status)
        card.body.addLayout(top)
        card.body.addWidget(self._build_special_ask())
        tiles = QHBoxLayout()
        tiles.setSpacing(12)
        self.tile_original = Tile(s.TILE_ORIGINAL)
        self.tile_current = Tile(s.TILE_CURRENT)
        self.tile_rate = Tile(s.TILE_RATE)
        self.tile_from = Tile(s.TILE_COUNTING_FROM)
        for tile in (self.tile_original, self.tile_current, self.tile_rate, self.tile_from):
            tiles.addWidget(tile, 1)
        card.body.addLayout(tiles)
        return card

    def _build_special_ask(self) -> QWidget:
        """The boss's password, in place, every time the switch is pressed (spec 3.13)."""
        self.special_ask = QWidget()
        ask = QVBoxLayout(self.special_ask)
        ask.setContentsMargins(0, 0, 0, 0)
        ask.setSpacing(8)
        self.special_ask_title = label("", "fieldLabel")
        ask.addWidget(self.special_ask_title)
        self.special_row = QWidget()
        row = QHBoxLayout(self.special_row)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(10)
        self.special_password = password_box()
        row.addWidget(self.special_password, 1)
        self.special_cancel_button = button(s.CANCEL)
        self.special_yes_button = button("", "primary")
        row.addWidget(self.special_cancel_button)
        row.addWidget(self.special_yes_button)
        ask.addWidget(self.special_row)
        self.special_error = message("", "danger")
        self.special_error.hide()
        ask.addWidget(self.special_error)
        # Once the boss has a phone (spec 6.12): asked on it, in place of the password.
        self.special_ok = BossOk(self.store, self._ask_special, self._special_cancelled,
                                 password_widgets=[self.special_ask_title, self.special_row])
        ask.addWidget(self.special_ok.panel)
        self.special_ask.hide()
        self.special_switch.clicked.connect(self._ask_special)
        self.special_cancel_button.clicked.connect(self._special_cancelled)
        self.special_yes_button.clicked.connect(self._check_special)
        self.special_password.returnPressed.connect(self._check_special)
        self.special_password.textEdited.connect(self.special_error.hide)
        return self.special_ask

    def _close_special_ask(self) -> None:
        self.special_password.clear()
        self.special_error.hide()
        self.special_ok.close()
        self.special_ask.hide()

    def _ask_special(self) -> None:
        loan = self.loan
        on = not loan.special_rate
        self.special_ask_title.setText(s.SPECIAL_ASK_ON if on else s.SPECIAL_ASK_OFF)
        self.special_yes_button.setText(s.SPECIAL_TURN_ON if on else s.SPECIAL_TURN_OFF)
        self.special_password.clear()
        self.special_error.hide()
        template = s.ACTION_SPECIAL_ON if on else s.ACTION_SPECIAL_OFF
        action = template.format(loan=s.loan_label(loan.item_code, loan.customer_name))
        how = self.special_ok.check(action, loan.id)  # the PC says what the phone says (11 Dec 2026)
        if how == OK:  # approved on the boss's phone
            self._set_special()
            return
        self.special_ask.show()
        if how == PASSWORD:
            self.special_password.setFocus()

    def _special_cancelled(self) -> None:
        self.special_switch.setFocus()  # first: hiding what has the focus scrolls the page to the next box
        self._close_special_ask()

    def _check_special(self) -> None:
        problem = password_problem(self.store, self.special_password.text(), s.SPECIAL_NEEDS_PASSWORD)
        if problem:
            set_message(self.special_error, problem, "danger")
            self.special_password.clear()
            self.special_password.setFocus()
            return
        self._set_special()

    def _set_special(self) -> None:
        """The boss said yes (the password, or his phone): the switch goes over."""
        self.special_switch.setFocus()  # first: hiding what has the focus scrolls the page to the next box
        try:
            self.store.set_special_rate(self.loan.id, not self.loan.special_rate, s.SPECIAL_REASON_COUNTER)
        except RepoError as error:
            self.special_password.clear()
            set_message(self.special_error, s.SAVE_FAILED.format(reason=error), "danger")
            self.special_password.setFocus()
            return
        self._close_special_ask()

    def _fill_summary(self) -> None:
        loan = self.loan
        self._close_special_ask()
        self.item_code.setText(s.item_label(loan))
        # The item number shows as soon as the loan is picked, in every action (11 Dec 2026; from
        # 24 Nov it showed only once the money was collected). "Fetch the item" after a redeem stays.
        self.item_band.show()
        self.special_switch.set_on(loan.special_rate)
        self.special_switch.setVisible(loan.status is Status.ACTIVE)
        self.special_switch.setEnabled(loan.count_number is None)  # the figures being counted can't change
        self.sum_name.setText(loan.customer_name)
        self.sum_address.setText(loan.address)
        self.sum_description.setText(loan.description)
        clear_layout(self.sum_chips)
        self.sum_chips.addStretch()
        for text, kind in loan_chips(loan, self.store.today()):
            self.sum_chips.addWidget(Chip(text, kind, "medium"), 0, Qt.AlignmentFlag.AlignTop)
        closed_on = self._closed_on() if loan.status is not Status.ACTIVE else None
        if loan.status is Status.ACTIVE:
            self.sum_forfeit.setText(s.FORFEITS.format(date=fd(loan.forfeit_date)))
        else:
            self.sum_forfeit.setText(s.CLOSED.format(date=fd(closed_on)) if closed_on else "")
        self.sum_forfeit.setVisible(bool(self.sum_forfeit.text()))

        settings = self.store.repo.rate_settings()
        low = calc.rate_band(loan.current_amount, settings) is RateBand.LOW
        band = (s.RATE_BAND_LOW if low else s.RATE_BAND_HIGH).format(threshold=ks(settings.threshold))
        if loan.special_rate:
            band = s.RATE_BAND_SPECIAL
        paid_ahead = calc.is_paid_ahead(loan.current_start_date, self.store.today())
        self.tile_original.set(calc.paper_line(loan.pawn_date, loan.original_amount))
        self.tile_current.set(s.AMOUNT_KS.format(amount=ks(loan.current_amount)))
        self.tile_rate.set(calc.format_rate(loan.current_rate), band)
        self.tile_from.set(fd(loan.current_start_date), s.PAID_AHEAD_TILE if paid_ahead else "")

    # -------------------------------------------------------------- receipt

    def _build_receipt(self) -> QWidget:
        card = Card()
        card.body.setSpacing(12)
        top = QHBoxLayout()
        top.setSpacing(10)
        top.addWidget(icons.icon_label("receipt", TEXT, 22))
        top.addWidget(label(s.RECEIPT_TITLE, "h3"))
        top.addStretch()
        self.show_all_button = button("", "link")
        top.addWidget(self.show_all_button)
        card.body.addLayout(top)
        self.receipt_hint = label("", "secondary", wrap=True)
        card.body.addWidget(self.receipt_hint)
        self.receipt_layout = QVBoxLayout()
        self.receipt_layout.setSpacing(8)
        card.body.addLayout(self.receipt_layout)
        self.show_all_button.clicked.connect(self._toggle_receipt)
        return card

    def _toggle_receipt(self) -> None:
        self.receipt_expanded = not self.receipt_expanded
        self._fill_receipt()

    def _line_label(self, index: int) -> str:
        """Pawned / Renewed 2 months · paid 27,500 / Partial payment · paid 253,500"""
        if index == 0:
            return s.LINE_PAWNED
        # receipt_lines() lists the renewals, partial payments and money added in saving order, like this.
        payments = [t for t in self._transactions if t.type in (TxType.RENEW, TxType.PARTIAL, TxType.ADD_MONEY)]
        if index - 1 >= len(payments):
            return ""
        payment = payments[index - 1]
        total = ks(payment.total_paid or 0)
        if payment.type is TxType.RENEW:
            return s.LINE_RENEWED.format(months=s.months_text(payment.months_paid or Decimal(0)), total=total)
        if payment.type is TxType.ADD_MONEY:
            return s.LINE_ADD_MONEY.format(money=ks(payment.money_given or 0))
        return s.LINE_PARTIAL.format(total=total)

    def _fill_receipt(self) -> None:
        clear_layout(self.receipt_layout)
        active = self.loan.status is Status.ACTIVE
        written = [i for i, line in enumerate(self._lines) if line.state is LineState.WRITTEN]
        last_written = written[-1] if written and active else None
        waiting = any(line.state is LineState.WAITING for line in self._lines)
        if not active:
            self.receipt_hint.setText(s.RECEIPT_HINT_CLOSED)
        else:
            self.receipt_hint.setText(s.RECEIPT_HINT_WAITING if waiting else s.RECEIPT_HINT)
        first_shown = 0 if self.receipt_expanded else max(0, len(self._lines) - RECEIPT_LINES_SHOWN)
        self.receipt_states: list[str] = []  # of the lines shown
        for index, line in enumerate(self._lines):
            if index < first_shown:
                continue
            if line.state is LineState.WAITING:
                state, tag = "waiting", (s.WAITING_LINE, "warning", "tray")
            elif line.state is LineState.NOT_WRITTEN:
                state, tag = "not_written", (s.NOT_WRITTEN_LINE, "neutral", "alert")
            elif index == last_written:
                state, tag = "last", (s.LAST_LINE, "success", "check")
            else:
                state, tag = "normal", None
            self.receipt_layout.addWidget(self._receipt_line(line, self._line_label(index), state, tag))
            self.receipt_states.append(state)
        many = len(self._lines) > RECEIPT_LINES_SHOWN
        self.show_all_button.setVisible(many)
        self.show_all_button.setText(
            s.RECEIPT_SHOW_FEWER if self.receipt_expanded else s.RECEIPT_SHOW_ALL.format(n=len(self._lines))
        )

    def _receipt_line(
        self, line: ReceiptLine, text: str, state: str, tag: tuple[str, str, str] | None
    ) -> QFrame:
        frame = QFrame()
        frame.setObjectName("receiptLine")
        frame.setProperty("state", state)
        row = QHBoxLayout(frame)
        row.setContentsMargins(14, 12, 14, 12)
        row.setSpacing(16)
        paper = tabular(label(calc.paper_line(line.line_date, line.amount), "lineText"))
        paper.setMinimumWidth(210)
        row.addWidget(paper)
        row.addWidget(label(text, "lineLabel", wrap=True), 1)
        if tag:
            text, tone, icon_name = tag
            tag_row = QHBoxLayout()
            tag_row.setSpacing(6)
            tag_row.addWidget(icons.icon_label(icon_name, TONES[tone] if tone != "neutral" else SECONDARY, 18))
            tag_label = label(text, "lineTag")
            tag_label.setProperty("tone", tone)
            tag_row.addWidget(tag_label)
            row.addLayout(tag_row)
        return frame

    # -------------------------------------------------------------- collect

    def _build_collect(self) -> QWidget:
        card = Card()
        card.body.setSpacing(20)
        header = QHBoxLayout()
        header.addWidget(label(s.COLLECT_TITLE, "h2"))
        header.addStretch()
        self.mode_control = ButtonRow("segment")
        self.mode_control.set_options(
            [(REDEEM, s.MODE_REDEEM), (RENEW, s.MODE_RENEW), (PARTIAL, s.MODE_PARTIAL), (ADD, s.MODE_ADD_MONEY)], REDEEM
        )
        header.addWidget(self.mode_control)
        card.body.addLayout(header)
        self.collect_message = Notice("warning")
        card.body.addWidget(self.collect_message)

        self.rows_widget = QWidget()
        rows = QVBoxLayout(self.rows_widget)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(0)
        self.r_from = Row(s.ROW_COUNTING_FROM)
        self.r_today = Row(s.ROW_TODAY)
        self.r_passed = Row(s.ROW_TIME_PASSED)
        self.r_owed = Row(s.ROW_MONTHS_OWED, emphasis="bold")
        self.month_buttons = ButtonRow("month")
        self.r_months = Row(s.ROW_RENEW_FOR, self.month_buttons)
        self.r_exact = Row(s.ROW_EXACT)
        self.r_interest = Row(s.ROW_INTEREST, emphasis="big")
        self.r_loan = Row(s.ROW_LOAN_AMOUNT, emphasis="bold")
        self.r_new_date = Row(s.ROW_NEW_DATE, emphasis="strong")
        self.payoff_input = MoneyInput()
        self.payoff_input.setObjectName("payoff")
        self.payoff_input.setPlaceholderText("Amount")
        self.r_payoff = Row(s.ROW_PAYING_OFF, SuffixField(self.payoff_input, s.KS), error=True)
        self.r_new_amount = Row(s.ROW_NEW_AMOUNT, emphasis="bold")
        self.r_partial_date = Row(s.ROW_PARTIAL_DATE, emphasis="bold")
        self.added_input = MoneyInput()  # Add money (spec 3.14)
        self.added_input.setObjectName("added")
        self.added_input.setPlaceholderText("Amount")
        self.r_added = Row(s.ROW_ADD_HOW_MUCH, SuffixField(self.added_input, s.KS), error=True)
        self.pay_when = ButtonRow("segment")
        self.pay_when.set_options([(NOW, s.PAY_NOW), (LATER, s.PAY_LATER)], None)  # staff choose, every time
        self.r_pay_when = Row(s.ROW_PAY_WHEN, self.pay_when)
        self.r_new_line = Row(s.ROW_NEW_LINE, emphasis="strong")
        # Staff's short note, saved with the payment, in every action (11 Dec 2026)
        self.note_input = QLineEdit()
        self.note_input.setObjectName("paymentNote")
        self.note_input.setPlaceholderText(s.PAYMENT_NOTE_PLACEHOLDER)
        self.note_input.setMaxLength(NOTE_LONGEST)
        self.note_input.setProperty("scrollsText", True)  # a long note scrolls along in its box
        self.r_note = Row(s.PAYMENT_NOTE_FIELD, self.note_input)
        self.rate_warning = message("", "warning")
        self.boss_note = Notice("warning", icon="tray", size="small")
        self.boss_note.set(s.BOSS_WRITES_NOTE, "warning", s.BOSS_WRITES_NOTE_MORE)
        self.mode_rows = [
            self.r_months, self.r_added, self.r_pay_when, self.r_exact, self.r_interest, self.r_loan,
            self.r_new_date, self.r_payoff, self.r_new_amount, self.r_partial_date, self.r_new_line,
        ]
        for widget in (
            self.r_from, self.r_today, self.r_passed, self.r_owed, self.r_months, self.r_added, self.r_pay_when,
            self.r_exact, self.r_interest, self.r_loan, self.r_new_date, self.r_payoff, self.r_new_amount,
            self.r_partial_date, self.r_new_line, self.r_note,
        ):
            rows.addWidget(widget)
        # The two notes sit in holders that add the gap above them; show and hide the holders.
        self.rate_warning_holder = self._holder(self.rate_warning, 10)
        self.boss_note_holder = self._holder(self.boss_note, 14)
        rows.addWidget(self.rate_warning_holder)
        rows.addWidget(self.boss_note_holder)
        card.body.addWidget(self.rows_widget)

        self.mode_control.changed.connect(self._mode_changed)
        self.month_buttons.changed.connect(self._months_changed)
        self.payoff_input.value_changed.connect(self._refresh_collect)
        self.payoff_input.returnPressed.connect(self._ask_confirm)
        self.added_input.value_changed.connect(self._refresh_collect)
        self.added_input.returnPressed.connect(self._ask_confirm)
        self.pay_when.changed.connect(lambda _: self._refresh_collect())
        self.note_input.returnPressed.connect(self._ask_confirm)
        return card

    def _reset_add_money(self) -> None:
        """A new customer: no amount, and neither way of paying the interest chosen."""
        self.added_input.setText("")
        self.pay_when.set_options([(NOW, s.PAY_NOW), (LATER, s.PAY_LATER)], None)

    @staticmethod
    def _holder(widget: QWidget, top: int) -> QWidget:
        holder = QWidget()
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(0, top, 0, 0)
        layout.addWidget(widget)
        holder.hide()
        return holder

    def _build_total(self) -> QWidget:
        """Total to collect, in a white card: the big total and its rounding chip on the
        left; what happens next and the main button (or its confirm) on the right."""
        self.total_box = QFrame()
        self.total_box.setObjectName("totalCard")
        wrapper = QVBoxLayout(self.total_box)
        wrapper.setContentsMargins(8, 8, 8, 8)
        inner = QFrame()
        inner.setObjectName("totalBox")
        wrapper.addWidget(inner)
        row = QHBoxLayout(inner)
        row.setContentsMargins(18, 14, 18, 14)
        row.setSpacing(16)

        left = QVBoxLayout()
        left.setSpacing(4)
        left.addWidget(label(s.TOTAL_TITLE, "totalCaption"))
        amount = QHBoxLayout()
        amount.setSpacing(8)
        self.total_value = tabular(label("", "total"), spacing=98)
        amount.addWidget(self.total_value, 0, Qt.AlignmentFlag.AlignBaseline)
        self.total_ks = label(s.KS, "totalKs")
        amount.addWidget(self.total_ks, 0, Qt.AlignmentFlag.AlignBaseline)
        amount.addStretch()
        left.addLayout(amount)
        self.total_chip = Chip(size="medium")
        left.addWidget(self.total_chip)
        self.total_give = label("", "totalGive", wrap=True)  # Add money: what the boss gives
        self.total_give.hide()
        left.addWidget(self.total_give)
        left.addStretch()
        row.addLayout(left, 1)

        action = QWidget()  # as wide as its two buttons need, at least half the row
        action.setMaximumWidth(560)
        action_layout = QVBoxLayout(action)
        action_layout.setContentsMargins(0, 0, 0, 0)
        action_layout.setSpacing(12)
        self.next_text = label("", "totalNext", wrap=True)
        action_layout.addWidget(self.next_text)
        action_layout.addStretch()
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.main_button = button("", "primary")
        self.main_button.setObjectName("mainButton")
        buttons.addWidget(self.main_button, 1)
        self.send_button = button(s.SEND_TO_COUNT)
        self.send_button.setObjectName("sendButton")
        buttons.addWidget(self.send_button)
        action_layout.addLayout(buttons)
        self.confirm = ConfirmPanel(s.YES_COLLECTED, s.GO_BACK, size="large")
        action_layout.addWidget(self.confirm)
        row.addWidget(action, 1)
        self.main_button.clicked.connect(self._ask_confirm)
        self.send_button.clicked.connect(self._send_to_count)
        self.confirm.confirmed.connect(self._collect)
        self.confirm.cancelled.connect(self._confirm_cancelled)
        return self.total_box

    def _mode_changed(self, mode: str) -> None:
        self.mode = mode
        self._refresh_collect()

    def _months_changed(self, months: Decimal) -> None:
        self.renew_months = months
        self._refresh_collect()

    def _refresh_collect(self) -> None:
        """Fill Collect for the chosen loan and mode (it runs again on every key
        typed in the payoff box). The rows the mode uses are shown at the end and
        only the others hidden: hiding the payoff row, even for a moment, would
        take the cursor out of the box after every key."""
        if self.loan is None:
            return
        self._rows_shown: set[QWidget] = set()
        self._fill_collect()
        for row in self.mode_rows:
            row.setVisible(row in self._rows_shown)

    def _show_row(self, row: Row) -> None:
        self._rows_shown.add(row)

    def _fill_collect(self) -> None:
        loan = self.loan
        today = self.store.today()
        self.cancel_box.show_for(loan)
        self.confirm.hide()
        self.main_button.show()
        self.send_button.show()
        self.next_text.show()
        self.item_caption.setText(s.ITEM_CAPTION)
        self._action = self._quote_total = None
        self._confirm_detail = ""
        self._confirm_question: str | None = None
        self._large_add = False
        self.total_give.hide()
        self.send_button.setVisible(self.mode != ADD)  # no Send to count for Add money (spec 3.14)
        self.boss_note.set(s.BOSS_WRITES_NOTE, "warning", s.BOSS_WRITES_NOTE_MORE)
        self.collect_message.hide()
        self.rate_warning_holder.hide()
        self.boss_note_holder.hide()
        self.lost_block.hide()
        self.waiting_notice.hide()
        self.past_year.hide()

        if loan.reported_lost:  # no Redeem, Renew or Partial payment for it (spec 3.10)
            self.collect_card.hide()
            self.total_box.hide()
            self.done_notice.hide()
            case = self.store.repo.get_lost_case(loan.lost_case)
            text = s.LOST_BLOCK_TEXT.format(date=s.stamp_day(case.opened_at), name=case.customer_name, number=case.number)
            self.lost_block.set(s.LOST_BLOCK_TITLE, text, s.LOST_BLOCK_DO, case.id)
            return
        if loan.status is not Status.ACTIVE:
            self.collect_card.hide()
            self.total_box.hide()
            if loan.redeemed_without_receipt:  # this receipt is no longer valid
                self.done_notice.hide()
                self._show_old_receipt()
            else:
                self.done_notice.set(self._closed_text(), "neutral", s.NOTHING_TO_COLLECT)
            return
        if loan.count_number is not None:  # it can't be paid again until counted or cancelled (spec 3.12)
            self.collect_card.hide()
            self.total_box.hide()
            self.done_notice.hide()
            self.waiting_notice.set(s.WAITING_COUNT_TITLE.format(n=loan.count_number), "warning", s.WAITING_COUNT_DO)
            return
        self.done_notice.hide()
        self.collect_card.show()
        self.total_box.show()
        if self._past_year():
            self.past_year.show_for(loan, allowed=self.allowed_past_loan == loan.id)

        owed = calc.months_owed(loan.current_start_date, today)
        self.r_from.set(fd(loan.current_start_date))
        self.r_today.set(fd(today))
        self.r_passed.set(s.time_passed(owed))
        self.r_owed.set(s.months_text(owed.months), s.months_reason(owed, loan.current_start_date))
        open_jobs = self.store.repo.open_jobs_for_loan(loan.id)

        if self.mode == REDEEM:
            quote = self.store.repo.quote_redeem(loan, today)
            self._show_interest(quote.interest)
            self.r_loan.set(s.AMOUNT_KS.format(amount=ks(loan.current_amount)))
            self._show_row(self.r_loan)
            if open_jobs:
                self.collect_message.set(s.RECEIPT_WITH_BOSS_WARNING, "warning")
            self._show_total(quote.total, quote.interest, s.NEXT_REDEEM, s.BUTTON_REDEEM, s.CONFIRM_REDEEM)
            self._action = (REDEEM, None)
            return

        if open_jobs:  # renew, partial payment and add money wait for the receipt (spec 3.9)
            self._blocked(s.RECEIPT_WITH_BOSS_BLOCKED.format(n=open_jobs[0].job_number))
            return

        if self.mode == ADD:
            self._fill_add_money(owed)
            return

        if self.mode == RENEW:
            options = calc.renew_options(owed)
            if not options:
                self._blocked(s.ALREADY_PAID_UNTIL.format(date=fd(loan.current_start_date)))
                return
            keys = [option.months for option in options]
            if keys != self._month_keys:
                self._month_keys = keys
                self.renew_months = keys[-1]  # "All" until staff choose otherwise
                self.month_buttons.set_options(
                    [(option.months, s.renew_option_label(option)) for option in options],
                    self.renew_months,
                )
                # Made now, so put in the Tab order after Redeem | Renew | Partial, before Collect.
                tab_after(list(self.mode_control.buttons.values())[-1], list(self.month_buttons.buttons.values()))
            some = self.renew_months != owed.months
            self.r_months.set(
                detail=s.RENEW_PAYING_SOME.format(months=s.months_text(self.renew_months), owed=s.months_text(owed.months))
                if some
                else s.RENEW_PAYING_ALL.format(owed=s.months_text(owed.months))
            )
            self._show_row(self.r_months)
            quote = self.store.repo.quote_renew(loan, today, self.renew_months)
            self._show_interest(quote.interest)
            if quote.new_start_reason is NewStartReason.WHOLE_MONTHS_FROM_START:
                if some:
                    template = s.RENEW_SOME_MONTHS
                else:
                    template = s.RENEW_WHOLE_MONTHS if quote.new_start != today else s.RENEW_WHOLE_MONTHS_TODAY
                reason = template.format(
                    months=s.months_text(quote.months_paid), start=fd(loan.current_start_date)
                )
            else:
                reason = s.RENEW_HALF_MONTH
            self.r_new_date.set(fd(quote.new_start), reason)
            self._show_row(self.r_new_date)
            self.boss_note_holder.show()
            line = calc.paper_line(quote.new_start, loan.current_amount)
            self._show_total(
                quote.total, quote.interest, s.NEXT_RENEW.format(line=line), s.BUTTON_RENEW,
                s.CONFIRM_RENEW.format(date=fd(quote.new_start)),
            )
            self._action = (RENEW, quote.months_paid)
            return

        # Partial payment
        interest = calc.interest_for(loan.current_amount, loan.current_rate, owed.months)
        self._show_interest(interest)
        self._show_row(self.r_payoff)
        self.boss_note_holder.show()
        paid = self.payoff_input.value()
        if paid is None or not 0 < paid < loan.current_amount:
            self.r_payoff.set(detail=s.PAYING_OFF_INVALID if paid else s.PAYING_OFF_HINT)
            self._show_total(None, interest, s.PAYING_OFF_HINT, s.BUTTON_PARTIAL)
            return
        quote = self.store.repo.quote_partial(loan, today, paid)
        self.r_payoff.set()
        new_rate = calc.format_rate(quote.new_rate)
        self.r_new_amount.set(s.NEW_AMOUNT.format(amount=ks(quote.new_amount), rate=new_rate))
        self._show_row(self.r_new_amount)
        if quote.new_start_reason is NewStartReason.PAID_AHEAD_KEPT:
            self.r_partial_date.set(fd(quote.new_start), s.PARTIAL_PAID_AHEAD.format(date=fd(quote.new_start)))
        else:
            self.r_partial_date.set(s.PARTIAL_TODAY.format(date=fd(quote.new_start)))
        self._show_row(self.r_partial_date)
        if quote.rate_changed:
            self._show_rate_change(quote.new_amount, quote.new_rate)
        line = calc.paper_line(quote.new_start, quote.new_amount)
        self._show_total(
            quote.total, interest,
            s.NEXT_PARTIAL.format(amount=ks(quote.new_amount), rate=new_rate, line=line),
            s.BUTTON_PARTIAL,
            s.CONFIRM_PARTIAL.format(amount=ks(quote.new_amount), rate=new_rate),
        )
        self._action = (PARTIAL, paid)

    def _show_rate_change(self, new_amount: int, new_rate: Decimal) -> None:
        loan = self.loan
        settings = self.store.repo.rate_settings()
        low = calc.rate_band(new_amount, settings) is RateBand.LOW
        band = (s.RATE_BAND_LOW_TEXT if low else s.RATE_BAND_HIGH_TEXT).format(threshold=ks(settings.threshold))
        template = s.RATE_CHANGES_SPECIAL if loan.special_rate else s.RATE_CHANGES
        self.rate_warning.setText(template.format(
            band=band,
            direction=s.RATE_UP if new_rate > loan.current_rate else s.RATE_DOWN,
            old=calc.format_rate(loan.current_rate),
            new=calc.format_rate(new_rate),
        ))
        self.rate_warning_holder.show()

    def _fill_add_money(self, owed: calc.MonthsOwed) -> None:
        """Add money (spec 3.14): how much more, and the interest now or later; the boss
        writes the new line and gives the money. Never while paid ahead."""
        loan, today = self.loan, self.store.today()
        if owed.reason is MonthsReason.PAID_AHEAD:
            self._blocked(s.ADD_PAID_AHEAD.format(date=fd(loan.current_start_date)))
            return
        self._show_row(self.r_added)
        self._show_row(self.r_pay_when)
        self.boss_note.set(s.ADD_BOSS_NOTE, "warning", s.ADD_BOSS_NOTE_MORE)
        self.boss_note_holder.show()
        added, when = self.added_input.value(), self.pay_when.current()
        self.r_added.set(detail=None if added else s.ADD_HOW_MUCH_HINT)
        self.r_pay_when.set(detail=None if when else s.PAY_WHEN_HINT)
        if not added:
            self._show_total(None, None, s.ADD_HOW_MUCH_HINT, s.BUTTON_ADD_NOW)
            return
        if when is None:
            self._show_total(None, None, s.NEXT_ADD_CHOOSE, s.BUTTON_ADD_NOW)
            return
        now = when == NOW
        quote = self.store.repo.quote_add_money(loan, today, added, now)
        if now:
            self._show_interest(quote.interest)
            reason = s.ADD_LINE_TODAY
        else:
            self.r_interest.set(s.ADD_NO_INTEREST, s.ADD_NO_INTEREST_DETAIL.format(date=fd(quote.new_start)))
            self._show_row(self.r_interest)
            reason = s.ADD_LINE_KEPT.format(amount=ks(quote.new_amount), date=fd(quote.new_start))
        rate = calc.format_rate(quote.new_rate)
        self.r_new_amount.set(s.NEW_AMOUNT.format(amount=ks(quote.new_amount), rate=rate))
        self._show_row(self.r_new_amount)
        line = calc.paper_line(quote.new_start, quote.new_amount)
        self.r_new_line.set(line, reason)
        self._show_row(self.r_new_line)
        if quote.rate_changed:
            self._show_rate_change(quote.new_amount, quote.new_rate)
        limit = self.store.repo.large_amount()
        self._large_add = quote.new_amount > limit  # asked like Night entry's large amounts (spec 6.4)
        if self._large_add:
            self.collect_message.set(s.ADD_LARGE.format(amount=ks(quote.new_amount), limit=ks(limit)), "warning")
        money = ks(added)
        self._show_total(
            quote.total, quote.interest,
            (s.NEXT_ADD_NOW if now else s.NEXT_ADD_LATER).format(line=line, money=money),
            s.BUTTON_ADD_NOW if now else s.BUTTON_ADD_LATER.format(money=money),
            s.CONFIRM_ADD_DETAIL.format(amount=ks(quote.new_amount), rate=rate, money=money, line=line),
        )
        self.total_give.setText(s.ADD_GIVE.format(name=loan.customer_name, money=money))
        self.total_give.show()
        self._confirm_question = (
            s.CONFIRM_ADD_NOW.format(total=ks(quote.total), name=loan.customer_name) if now
            else s.CONFIRM_ADD_LATER.format(money=money, name=loan.customer_name)
        )
        self._action = (ADD, (added, now))

    def _show_old_receipt(self) -> None:
        case = self.store.repo.get_lost_case(self.loan.lost_case)
        proof = case.proof
        if proof is None:  # since 16 Nov 2026 the shop checks the proof on paper
            text = s.OLD_RECEIPT_TEXT_PAPER.format(number=case.number)
        else:
            text = s.OLD_RECEIPT_TEXT.format(
                number=case.number, name=proof.id_name, id_number=s.hidden_id_number(proof.id_number),
                head=proof.village_head, village=proof.village, date=fd(proof.letter_date),
            )
        title = s.OLD_RECEIPT_TITLE.format(date=fd(self._closed_on() or self.loan.done_date))
        self.lost_block.set(title, text, s.OLD_RECEIPT_DO, case.id)

    def _closed_text(self) -> str:
        """Redeemed on 2 Oct 2026 · paid 468,500 Ks / Forfeited on 1 Nov 2027"""
        closed_on = self._closed_on()
        if self.loan.status is Status.FORFEITED:
            return s.LOAN_FORFEITED.format(date=fd(closed_on)) if closed_on else s.LOAN_FORFEITED_NO_DATE
        redeems = [t for t in self._transactions if t.type is TxType.REDEEM]
        day = fd(closed_on) if closed_on else ""
        if redeems and redeems[-1].total_paid is not None:
            return s.LOAN_DONE.format(date=day, total=ks(redeems[-1].total_paid))
        return s.LOAN_DONE_NO_PAYMENT.format(date=day)

    def _show_interest(self, interest: Interest) -> None:
        self.r_exact.set(s.AMOUNT_KS.format(amount=ks(interest.exact)), calc.interest_formula(interest))
        self.r_interest.set(
            s.AMOUNT_KS.format(amount=ks(interest.collected)), s.ROUNDING_RULE, chip=s.rounding_text(interest)
        )
        self._show_row(self.r_exact)
        self._show_row(self.r_interest)

    def _show_total(
        self, total: int | None, interest: Interest | None, next_text: str, button_text: str, confirm_detail: str = ""
    ) -> None:
        self._quote_total = total
        self._confirm_detail = confirm_detail
        self.total_value.setText(s.NO_TOTAL if total is None else ks(total))
        set_prop(self.total_value, "long", total is not None and total >= LONG_TOTAL)
        self.total_ks.setVisible(total is not None)
        if total is None:
            self.total_chip.hide()
        elif interest is None:  # Add money, interest paid later
            self.total_chip.set(s.ADD_NOTHING_NOW, "neutral")
        else:
            self.total_chip.set(*s.rounding_total_text(interest))
        self.next_text.setText(next_text)
        self.main_button.setText(button_text.format(total=s.NO_TOTAL if total is None else ks(total)))
        self.main_button.setEnabled(total is not None and not self._past_year_blocked())
        self.send_button.setEnabled(total is not None and not self._past_year_blocked())
        if self._past_year_blocked():
            self.next_text.setText(s.PAST_YEAR_NEXT)

    def _past_year(self) -> bool:
        """An active loan past its 1-year date ("Forfeits after …"): it may be forfeited (spec 10.5)."""
        return self.loan is not None and past_year(self.loan, self.store.today())

    def _past_year_blocked(self) -> bool:
        """Collect and Send to count wait for the boss, for this loan and this payment only."""
        return self._past_year() and self.allowed_past_loan != self.loan.id

    def _boss_ok(self) -> int | None:
        """The boss's OK that goes with this payment, if given for this loan (the database
        refuses a payment past the 1-year date without one)."""
        return self.past_year_ok if self.allowed_past_loan == self.loan.id else None

    def _past_year_allowed(self) -> None:
        """The boss's password: this payment may be taken. In the change log and History."""
        try:
            ok = self.store.allow_past_forfeit_payment(self.loan.id, s.PAST_YEAR_REASON)
        except RepoError as error:
            set_message(self.past_year.error, s.SAVE_FAILED.format(reason=error), "danger")
            return
        log.info("Boss allowed a payment past the 1-year date: %s", self.loan.item_code)
        self.allowed_past_loan, self.past_year_ok = self.loan.id, ok
        self._refresh_collect()
        if self.main_button.isEnabled():
            self.main_button.setFocus()

    def _blocked(self, text: str) -> None:
        self.collect_message.set(text, "warning")
        self.total_box.hide()

    # -------------------------------------------------------- confirm, save

    def _ask_confirm(self) -> None:
        if self._action is None or self._quote_total is None or self._past_year_blocked():
            return
        self.main_button.hide()
        self.send_button.hide()
        self.next_text.hide()
        later = self._action[0] == ADD and self._quote_total == 0
        self.confirm.yes_button.setText(s.YES_ADD_LATER if later else s.YES_COLLECTED)
        self.confirm.ask(
            self._confirm_question or s.CONFIRM_COLLECT.format(total=ks(self._quote_total), name=self.loan.customer_name),
            self._confirm_detail,
        )
        if self._large_add:  # a very large new amount: No first, as Night entry asks
            self.confirm.no_button.setFocus()

    def _confirm_cancelled(self) -> None:
        self.main_button.show()
        self.send_button.setVisible(self.mode != ADD)
        self.next_text.show()
        self.main_button.setFocus()

    def _send_to_count(self) -> None:
        """Saves no payment: a counting job, and the Counter clears for the next customer (spec 3.12).
        Not for Add money: the boss gives the money with the new line (spec 3.14)."""
        if self._action is None or self._quote_total is None or self._past_year_blocked() or self._action[0] == ADD:
            return
        kind, value = self._action
        try:
            self.store.send_to_count(
                self.loan.id, TxType(kind), expected_total=self._quote_total,
                months_paid=value if kind == RENEW else None,
                principal_paid=value if kind == PARTIAL else None,
                past_year_ok=self._boss_ok(), note=self.note_input.text(),
            )
        except QuoteChanged:
            self._reload_loan()
            self.collect_message.set(s.QUOTE_CHANGED, "danger")
            return
        except (ReceiptWithBoss, NotActive, ReportedLost, WaitingToBeCounted):
            self._reload_loan()  # the screen now shows why
            return
        except RepoError as error:
            self._reload_loan()
            self.collect_message.set(s.SAVE_FAILED.format(reason=error), "danger")
            return
        self.next_customer()

    def _back_to_work(self) -> None:
        """The keyboard was on a Counted ✓ or Cancel that has gone."""
        if self.loan is None:
            self.date_input.start_typing()
        elif self.main_button.isVisibleTo(self):
            self.main_button.setFocus()

    def _collect(self) -> None:
        loan, total, (kind, value) = self.loan, self._quote_total, self._action
        note = self.note_input.text()
        try:
            if kind == REDEEM:
                result = self.store.redeem(loan.id, expected_total=total, past_year_ok=self._boss_ok(), note=note)
            elif kind == RENEW:
                result = self.store.renew(loan.id, months_paid=value, expected_total=total, past_year_ok=self._boss_ok(),
                                          note=note)
            elif kind == ADD:
                added, now = value
                result = self.store.add_money(
                    loan.id, added=added, pay_now=now, expected_total=total, past_year_ok=self._boss_ok(), note=note
                )
            else:
                result = self.store.partial_payment(
                    loan.id, principal_paid=value, expected_total=total, past_year_ok=self._boss_ok(), note=note
                )
        except QuoteChanged:
            self._reload_loan()
            self.collect_message.set(s.QUOTE_CHANGED, "danger")
            return
        except (ReceiptWithBoss, NotActive, ReportedLost, PaidAhead):
            self._reload_loan()  # the screen now shows why
            return
        except RepoError as error:
            self._reload_loan()
            self.collect_message.set(s.SAVE_FAILED.format(reason=error), "danger")
            return
        self._show_result(kind, loan, result)

    def _reload_loan(self) -> None:
        self.loan = self.store.repo.get_loan(self.loan.id)
        self._fill_loan()

    def _payment_cancelled(self, done) -> None:
        """Spec 3.15: what staff do now; the rest cleared as for the next customer, so the loan
        (Active again) isn't left open, ready to be collected by mistake."""
        self.next_customer()
        title, body = cancelled_text(done)
        self.cancelled_note.set(title, "success", body)
        self.cancelled_note.show()

    def _show_result(self, kind: str, loan: Loan, result: ActionResult) -> None:
        self.allowed_past_loan = None  # the payment the boss allowed is taken
        body = self.result_card.body
        clear_layout(body)
        transaction = result.transaction
        if kind == REDEEM:
            title = s.SAVED_REDEEM
        elif kind == RENEW:
            title = s.SAVED_RENEW.format(months=s.months_text(transaction.months_paid))
        elif kind == ADD:
            title = s.SAVED_ADD_MONEY
        else:
            title = s.SAVED_PARTIAL
        heading = QHBoxLayout()
        heading.setSpacing(12)
        heading.addWidget(icons.icon_label("check", TONES["success"], 30))
        heading.addWidget(label(title, "resultTitle", wrap=True), 1)
        body.addLayout(heading)
        if kind != ADD:
            collected = s.COLLECTED.format(total=ks(transaction.total_paid), name=loan.customer_name)
        elif transaction.total_paid:
            collected = s.COLLECTED_ADD_NOW.format(total=ks(transaction.total_paid), name=loan.customer_name)
        else:
            collected = s.COLLECTED_ADD_LATER.format(name=loan.customer_name)
        body.addWidget(label(collected, "resultText", wrap=True))
        if kind == ADD:  # the boss gives the money, with the new line (spec 3.14)
            self.result_give = label(
                s.ADD_RESULT_GIVE.format(name=loan.customer_name, money=ks(transaction.money_given)), "resultGive",
                wrap=True,
            )
            body.addWidget(self.result_give)

        box = QFrame()
        box_row = QHBoxLayout(box)
        box_row.setContentsMargins(24, 24, 24, 24)
        box_row.setSpacing(20)
        texts = QVBoxLayout()
        texts.setSpacing(4)
        if kind == REDEEM:
            box.setObjectName("fetchBox")
            box_row.addWidget(icons.icon_label("package", TEXT, 44, 1.6))
            texts.addWidget(label(s.FETCH_ITEM, "fetchCaption"))
            self.result_big = label(s.item_label(loan), "fetchCode")
            texts.addWidget(self.result_big)
            after = label(s.CHECK_ITEM.format(description=loan.description), "resultText", wrap=True)
        else:
            job = result.write_job
            box.setObjectName("trayBox")
            box_row.addWidget(icons.icon_label("tray", TONES["warning"], 44, 1.8))
            texts.addWidget(label(s.TRAY, "trayCaption"))
            self.result_big = label(s.TRAY_NUMBER.format(n=job.job_number), "trayNumber")
            texts.addWidget(self.result_big)
            line = QHBoxLayout()
            line.setSpacing(5)
            line.addWidget(label(s.BOSS_WILL_WRITE, "resultText"))
            self.result_line = tabular(label(calc.paper_line(job.line_date, job.line_amount), "trayLine"))
            line.addWidget(self.result_line)
            line.addStretch()
            texts.addLayout(line)
            after = rich(s.DONT_WRITE, "resultText")
        box_row.addLayout(texts, 1)
        body.addWidget(box)
        body.addWidget(after)
        self.next_button = button(s.NEXT_CUSTOMER, "primary")
        self.next_button.setObjectName("nextButton")
        self.next_button.clicked.connect(self.next_customer)
        body.addWidget(self.next_button, 0, Qt.AlignmentFlag.AlignLeft)
        body.addStretch()
        self.stack.setCurrentWidget(self.result_page)
        self.next_button.setFocus()

    def what_is_open(self) -> list[str]:
        """What starting the app again would lose (Admin → Screens → App size, 11 Dec 2026)."""
        found = []
        if self.stack.currentWidget() is self.paper_scroll and self.paper_page.form.isEnabled():
            found.append(s.OPEN_COUNTER_PAPER)
        if self.loan is not None:
            found.append(s.OPEN_COUNTER_LOAN.format(name=self.loan.customer_name))
        elif self.date_input.edit.text().strip() or self.amount_input.text().strip():
            found.append(s.OPEN_COUNTER_SEARCH)
        asking = [card for card in self.strip.cards
                  if card.confirm.isVisibleTo(card) or (card.cancel_ask is not None and card.cancel_ask.isVisibleTo(card))]
        if asking:
            found.append(s.OPEN_COUNTER_STRIP)
        return found

    def next_customer(self) -> None:
        self.cancelled_note.hide()
        self.loan = None
        self.allowed_past_loan = None
        self._last_search = None
        clear_layout(self.cards_layout)
        self.cards_layout.addStretch()
        self.result_cards = []
        self.result_batches.reset([])  # no more cards from the last search as the list shrinks
        self.results_head.hide()
        self.no_match.hide()
        self.pick_prompt.show()
        self.find_message.hide()
        self.amount_input.setText("")
        self.note_input.clear()
        self.date_input.clear()
        self.stack.setCurrentWidget(self.start_page)
        self.date_input.start_typing()

    def showEvent(self, event: QShowEvent) -> None:
        """When the Counter opens (the app starts, or staff come back to the tab)
        with no customer chosen, the cursor waits in the Original date box."""
        super().showEvent(event)
        if not event.spontaneous() and self.loan is None:
            self.date_input.start_typing()

    # ----------------------------------------------------- keeping up to date

    def _data_changed(self) -> None:
        """Something was saved: refresh the loan on screen only if it changed,
        so an open confirm for another customer is not disturbed."""
        if self._last_search:
            self._show_results()
        if self.loan is None or self.stack.currentWidget() is not self.loan_page:
            return
        fresh = self.store.repo.get_loan(self.loan.id)
        if fresh != self.loan or self.store.repo.receipt_lines(fresh.id) != self._lines:
            self.loan = fresh
            self._fill_loan()

    def _day_changed(self) -> None:
        """The PC clock passed midnight: everything owed is counted again."""
        if self._last_search:
            self._show_results()
        if self.loan is not None and self.stack.currentWidget() is self.loan_page:
            self._reload_loan()
