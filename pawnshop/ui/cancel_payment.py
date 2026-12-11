# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The Counter: cancel a payment of today taken on the wrong loan (spec 3.15).

A customer with two receipts hands over the wrong one: staff redeem (or renew, or take a
partial payment on) loan B instead of A. On B's page, today's payment shows with "Cancel
it…": staff say why, the boss says OK on his phone (or the password, with no phone added),
and B is exactly as it was before. The payment stays in Reports and History, crossed out.
The box then says what to do: the money back (or used for her other loan), the receipt
back, and what is left for the boss (the item back in its box, a written line crossed out).
"""
from __future__ import annotations

import logging
from datetime import datetime

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLineEdit, QScrollArea, QVBoxLayout, QWidget

from pawnshop import calc
from pawnshop.repo import CancelledPayment, Loan, RepoError, Transaction, TxType
from pawnshop.ui import strings as s
from pawnshop.ui.boss_check import ASK, PASSWORD, BossOk
from pawnshop.ui.lock import password_problem
from pawnshop.ui.store import Store
from pawnshop.ui.widgets import button, field, label, message, password_box, set_message

log = logging.getLogger("pawnshop")


class CancelPaymentBox(QFrame):
    """Today's payment on this loan, and its Cancel (with the boss's OK)."""

    cancelled = Signal(object)  # CancelledPayment: the Counter shows the loan again, as it was

    def __init__(self, store: Store):
        super().__init__()
        self.store = store
        self.setObjectName("cancelBox")
        self.loan: Loan | None = None
        self.payment: Transaction | None = None
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        row = QHBoxLayout()
        row.setSpacing(12)
        self.today_line = label("", "caseText", wrap=True)
        row.addWidget(self.today_line, 1)
        self.open_button = button("", "dangerOutline")
        row.addWidget(self.open_button, 0, Qt.AlignmentFlag.AlignVCenter)
        layout.addLayout(row)
        self.why_not = label("", "secondary", wrap=True)  # today's payment, but it can't be cancelled here
        layout.addWidget(self.why_not)

        self.ask_box = QFrame()
        ask = QVBoxLayout(self.ask_box)
        ask.setContentsMargins(0, 4, 0, 0)
        ask.setSpacing(10)
        self.question = label("", "confirmTitle", wrap=True)
        self.detail = label("", "confirmDetail", wrap=True)
        ask.addWidget(self.question)
        ask.addWidget(self.detail)
        self.reason = QLineEdit()
        self.reason.setPlaceholderText(s.CANCEL_PAYMENT_REASON_HINT)
        ask.addLayout(field(s.CANCEL_PAYMENT_REASON, self.reason))
        self.password = password_box()
        self.password_holder = QWidget()  # only while no phone is added: then the boss's phone is asked
        holder = QVBoxLayout(self.password_holder)
        holder.setContentsMargins(0, 0, 0, 0)
        holder.addLayout(field(s.PASSWORD, self.password))
        self.password_holder.setMaximumWidth(360)
        ask.addWidget(self.password_holder)
        self.error = message("", "danger")
        self.error.hide()
        ask.addWidget(self.error)
        self.boss_ok = BossOk(store, self.confirm, password_widgets=[self.password_holder])
        ask.addWidget(self.boss_ok.panel)
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.back_button = button(s.GO_BACK)
        self.yes_button = button("", "primary")
        self.yes_button.setProperty("kind", "danger")
        buttons.addWidget(self.back_button)
        buttons.addWidget(self.yes_button)
        buttons.addStretch()
        ask.addLayout(buttons)
        layout.addWidget(self.ask_box)

        self.open_button.clicked.connect(self.open_ask)
        self.back_button.clicked.connect(self.close_ask)
        self.yes_button.clicked.connect(self.confirm)
        self.reason.textEdited.connect(lambda _: self.error.hide())
        self.password.textEdited.connect(lambda _: self.error.hide())
        self.password.returnPressed.connect(self.confirm)
        self.hide()

    def show_for(self, loan: Loan | None) -> None:
        """The loan the Counter shows: its payment of today, if any (and whether it can be cancelled)."""
        self.loan, self.payment = loan, None
        self.close_ask()
        if loan is None:
            self.hide()
            return
        payment, why = self.store.repo.cancellable_payment(loan.id, self.store.today())
        if payment is None and why is None:
            self.hide()
            return
        shown = payment or self._todays_latest(loan)
        if shown is None:
            self.hide()
            return
        at = datetime.fromisoformat(shown.created_at)
        self.today_line.setText(s.today_payment_line(shown.type, s.clock_time(at), calc.format_ks(shown.total_paid or 0)))
        self.payment = payment
        self.open_button.setText(s.CANCEL_PAYMENT_BUTTON[shown.type])
        self.open_button.setVisible(payment is not None)
        self.why_not.setText(s.CANT_CANCEL.format(why=why) if why else "")
        self.why_not.setVisible(bool(why))
        self.show()

    def _todays_latest(self, loan: Loan) -> Transaction | None:
        payments = [t for t in self.store.repo.transactions_for_loan(loan.id)
                    if not t.cancelled and t.business_date == self.store.today() and t.type is not TxType.PAWN]
        return payments[-1] if payments else None

    def open_ask(self) -> None:
        payment, loan = self.payment, self.loan
        if payment is None or loan is None:
            return
        code = s.item_label_en(loan)
        self.question.setText(s.CANCEL_PAYMENT_QUESTION[payment.type].format(code=code))
        self.detail.setText(s.CANCEL_PAYMENT_DETAIL.format(code=code, total=calc.format_ks(payment.total_paid or 0)))
        self.yes_button.setText(s.CANCEL_PAYMENT_YES[payment.type])
        self.reason.clear()
        self.password.clear()
        self.error.hide()
        self.boss_ok.prepare()  # the password box only while no phone is added
        self.open_button.hide()
        self.ask_box.show()
        self.reason.setFocus()
        QTimer.singleShot(0, self, self._scroll_into_view)  # once the page has made room for it

    def _scroll_into_view(self) -> None:
        """On a short screen the question opens below the edge: scroll to it, its buttons too."""
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None and self.ask_box.isVisible():
            area.ensureWidgetVisible(self.yes_button, 0, 24)
            area.ensureWidgetVisible(self.question, 0, 24)

    def close_ask(self) -> None:
        self.boss_ok.close()
        self.ask_box.hide()
        self.error.hide()
        self.open_button.setVisible(self.payment is not None)

    def confirm(self) -> None:
        payment, loan = self.payment, self.loan
        if payment is None or loan is None:
            return
        reason = self.reason.text().strip()
        if not reason:
            set_message(self.error, s.CANCEL_PAYMENT_NEEDS_REASON, "danger")
            self.reason.setFocus()
            return
        action = s.ACTION_CANCEL_PAYMENT[payment.type].format(
            loan=s.item_label_en(loan), total=calc.format_ks(payment.total_paid or 0), reason=reason)
        how = self.boss_ok.check(action, loan.id)
        if how == ASK:
            return
        if how == PASSWORD:
            problem = password_problem(self.store, self.password.text())
            if problem:
                set_message(self.error, problem, "danger")
                self.password.clear()
                self.password.setFocus()
                return
        try:
            done = self.store.cancel_payment(payment.id, reason)
        except RepoError as error:
            log.warning("Could not cancel payment %s: %s", payment.id, error)
            set_message(self.error, s.CANT_CANCEL.format(why=error), "danger")
            return
        log.info("Cancelled payment %s on %s: %s", payment.id, loan.item_code, reason)
        self.close_ask()
        self.cancelled.emit(done)


def cancelled_text(done: CancelledPayment) -> tuple[str, str]:
    """What was cancelled, and what staff do now: the money back (or for the customer's other loan),
    the receipt back, and the boss's part (the item back in its box, a written line crossed out)."""
    code = s.item_label_en(done)
    parts = [s.CANCELLED_GIVE_BACK.format(total=calc.format_ks(done.give_back), code=code)]
    if done.transaction.type is TxType.REDEEM:
        parts.append(s.CANCELLED_PUT_BACK_PHONE.format(code=code) if done.put_back else s.CANCELLED_PUT_BACK.format(code=code))
    elif done.line_written:
        tx = done.transaction
        parts.append(s.CANCELLED_CROSS_OUT.format(code=code, line=calc.paper_line(tx.new_start_date, tx.new_amount)))
    return s.CANCELLED_PAYMENT_DONE[done.transaction.type].format(code=code), " ".join(parts)
