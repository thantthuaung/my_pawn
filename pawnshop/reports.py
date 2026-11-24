# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The figures on the Reports screen and in the Excel file (spec 6.5).

Only reads the database; the money itself was worked out when it was collected,
so every figure here is a sum of what the transactions saved.
"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from pawnshop.db import item_code_order
from pawnshop.repo import Entry, ItemType, Loan, Payment, Repo, TxType

FORFEIT_SOON_DAYS = 30
PAYMENT_TYPES = (TxType.REDEEM, TxType.RENEW, TxType.PARTIAL, TxType.ADD_MONEY)


@dataclass(frozen=True)
class Totals:
    count: int
    interest: int  # collected (rounded)
    rounding: Decimal  # collected − exact: +200 means rounded up 200 in all
    loan_paid: int
    total: int
    money_given: int = 0  # Add money: what the boss gives the customers (spec 3.14)

    @property
    def net_cash(self) -> int:
        """Total collected − money given out: what the day leaves at the counter (spec 6.5)."""
        return self.total - self.money_given


def totals(payments: Iterable[Payment]) -> Totals:
    payments = list(payments)
    transactions = [payment.transaction for payment in payments]
    return Totals(
        count=len(payments),
        interest=sum(t.interest_collected or 0 for t in transactions),
        rounding=sum((t.rounding_diff or Decimal(0) for t in transactions), Decimal(0)),
        loan_paid=sum(t.principal_paid or 0 for t in transactions),
        total=sum(t.total_paid or 0 for t in transactions),
        money_given=sum(t.money_given or 0 for t in transactions),
    )


@dataclass(frozen=True)
class DayReport:
    day: date  # the day the report is for
    today: date  # the forfeit lists count from today, whatever day is chosen
    # redeem, renew, partial and add money, in the order they were made; a cancelled one stays in
    # the list, crossed out (spec 3.15), and is in no total or count
    payments: list[Payment]
    new_loans: list[Entry]  # with `day` as their pawn date, by item number: the Entry report
    forfeit_soon: list[Loan]  # 1-year date in the next 30 days
    past_forfeit: list[Loan]  # past the 1-year date (can be forfeited), still active
    go_live: date | None = None  # the totals are the app's only: older loans stay in the paper book

    @property
    def kept(self) -> list[Payment]:
        """The payments that stand: not the cancelled ones (spec 3.15)."""
        return [p for p in self.payments if not p.transaction.cancelled]

    @property
    def totals(self) -> Totals:
        return totals(self.kept)

    def of_type(self, tx_type: TxType | None) -> list[Payment]:
        """The payments of one type, or all of them for None (the cancelled ones too, crossed out)."""
        return [p for p in self.payments if tx_type is None or p.transaction.type is tx_type]

    def count(self, tx_type: TxType) -> int:
        """How many of one type stand (a cancelled one doesn't count)."""
        return len([p for p in self.kept if p.transaction.type is tx_type])

    @property
    def new_loans_total(self) -> int:
        return sum(entry.loan.original_amount for entry in self.new_loans)

    @property
    def money_lent(self) -> int:
        """The Entry report's Money lent: the new loans."""
        return self.new_loans_total

    # The Entry report.

    def entries(self, item_type: ItemType | None = None) -> list[Entry]:
        """The new loans of one item type, or all of them for None."""
        return [entry for entry in self.new_loans if item_type is None or entry.loan.item_type is item_type]

    def count_of_type(self, item_type: ItemType) -> int:
        return len(self.entries(item_type))

    @property
    def special_count(self) -> int:
        """How many had the special rate on the pawn day."""
        return sum(1 for entry in self.new_loans if entry.special_rate)


def day_report(repo: Repo, day: date, today: date) -> DayReport:
    return DayReport(
        day=day,
        today=today,
        payments=repo.payments_on(day),
        new_loans=sorted(
            repo.entries_on(day), key=lambda e: (item_code_order(e.loan.item_code, e.loan.pawn_date), e.loan.id)
        ),
        forfeit_soon=repo.loans_forfeit_soon(today, FORFEIT_SOON_DAYS),
        past_forfeit=repo.loans_past_forfeit(today),
        go_live=repo.go_live_date(),
    )
