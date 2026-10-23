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

from pawnshop.repo import Loan, Payment, Repo, TxType

FORFEIT_SOON_DAYS = 30
PAYMENT_TYPES = (TxType.REDEEM, TxType.RENEW, TxType.PARTIAL)


@dataclass(frozen=True)
class Totals:
    count: int
    interest: int  # collected (rounded)
    rounding: Decimal  # collected − exact: +200 means rounded up 200 in all
    loan_paid: int
    total: int


def totals(payments: Iterable[Payment]) -> Totals:
    payments = list(payments)
    transactions = [payment.transaction for payment in payments]
    return Totals(
        count=len(payments),
        interest=sum(t.interest_collected or 0 for t in transactions),
        rounding=sum((t.rounding_diff or Decimal(0) for t in transactions), Decimal(0)),
        loan_paid=sum(t.principal_paid or 0 for t in transactions),
        total=sum(t.total_paid or 0 for t in transactions),
    )


@dataclass(frozen=True)
class DayReport:
    day: date  # the day the report is for
    today: date  # the forfeit lists count from today, whatever day is chosen
    payments: list[Payment]  # redeem, renew and partial, in the order they were made
    new_loans: list[Loan]  # pawned on `day` (typed in at Night entry)
    forfeit_soon: list[Loan]  # 1-year date in the next 30 days
    past_forfeit: list[Loan]  # past the 1-year date (can be forfeited), still active
    go_live: date | None = None  # the totals are the app's only: older loans stay in the paper book

    @property
    def totals(self) -> Totals:
        return totals(self.payments)

    def of_type(self, tx_type: TxType | None) -> list[Payment]:
        """The payments of one type, or all of them for None."""
        return [p for p in self.payments if tx_type is None or p.transaction.type is tx_type]

    def count(self, tx_type: TxType) -> int:
        return len(self.of_type(tx_type))

    @property
    def new_loans_total(self) -> int:
        return sum(loan.original_amount for loan in self.new_loans)


def day_report(repo: Repo, day: date, today: date) -> DayReport:
    return DayReport(
        day=day,
        today=today,
        payments=repo.payments_on(day),
        new_loans=repo.loans_pawned_on(day),
        forfeit_soon=repo.loans_forfeit_soon(today, FORFEIT_SOON_DAYS),
        past_forfeit=repo.loans_past_forfeit(today),
        go_live=repo.go_live_date(),
    )
