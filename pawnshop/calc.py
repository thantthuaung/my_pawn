# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Business rules for the pawn shop (spec section 3).

Everything here is a pure function of its inputs: no Qt, no database and no
clock. "today" is always passed in, so the rules can be tested for any date.

Units:
- Loan amounts and collected money are whole kyat (int).
- Exact interest can have decimals, so it is a Decimal.
- Rates are percent per month as Decimal, e.g. Decimal("3") or Decimal("2.5").
- Months owed are Decimal: 0, 1, 1.5, 2, ...
"""
from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

ZERO = Decimal(0)
HALF = Decimal("0.5")
ONE = Decimal(1)

FORFEIT_AFTER_MONTHS = 12


def _check_kyat(value: object, name: str) -> None:
    """Money must be whole kyat as int, never float."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be whole kyat (int), got {value!r}")


def _check_amount(amount: int) -> None:
    _check_kyat(amount, "amount")
    if amount <= 0:
        raise ValueError(f"amount must be more than 0, got {amount}")


# --------------------------------------------------------------- 3.1 Rates


@dataclass(frozen=True)
class RateSettings:
    """The owner's rate settings, changeable in Admin."""

    rate_low: Decimal = Decimal("3")  # % per month when amount <= threshold
    rate_high: Decimal = Decimal("2.5")  # % per month when amount > threshold
    threshold: int = 2_000_000


class RateBand(Enum):
    LOW = "low"  # amount <= threshold
    HIGH = "high"  # amount > threshold


def rate_band(amount: int, settings: RateSettings) -> RateBand:
    return RateBand.LOW if amount <= settings.threshold else RateBand.HIGH


def pick_rate(amount: int, settings: RateSettings) -> Decimal:
    """Monthly rate for a loan of `amount` under the given settings.

    Use this only when a rate is being (re)picked: a new loan or a partial
    payment. Interest is always charged at the rate stored on the loan.
    """
    if rate_band(amount, settings) is RateBand.LOW:
        return settings.rate_low
    return settings.rate_high


def special_rate(settings: RateSettings) -> Decimal:
    """The boss's special rate (spec 3.13): the lower of the two rate settings."""
    return min(settings.rate_low, settings.rate_high)


def loan_rate(amount: int, settings: RateSettings, special: bool = False) -> Decimal:
    """The rate to give a loan of `amount`: the special rate if it has the switch on,
    otherwise picked from the amount."""
    return special_rate(settings) if special else pick_rate(amount, settings)


# --------------------------------------------------------- 3.2 Counting time


def add_months(start: date, n: int) -> date:
    """Same day of the month, n months later.

    Moved back to the last day of the month when that month is shorter:
    31 Jan + 1 = 28/29 Feb, and 31 Jan + 2 = 31 Mar (always counted from
    `start` itself, never by chaining).
    """
    index = start.month - 1 + n
    year, month = start.year + index // 12, index % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def whole_months_between(start: date, today: date) -> int:
    """Largest m with add_months(start, m) <= today. Needs start <= today."""
    m = (today.year - start.year) * 12 + (today.month - start.month)
    if add_months(start, m) > today:
        m -= 1
    return m


class MonthsReason(Enum):
    PAID_AHEAD = "paid_ahead"  # today is before the start date
    FIRST_MONTH_FULL = "first_month_full"  # still inside the first month
    LEFTOVER_FREE = "leftover_free"  # 0–1 leftover days
    LEFTOVER_HALF = "leftover_half"  # 2–10 leftover days
    LEFTOVER_FULL = "leftover_full"  # 11 or more leftover days


@dataclass(frozen=True)
class MonthsOwed:
    months: Decimal  # what is charged: 0, 1, 1.5, 2, ...
    whole_months: int  # m: full calendar months since the start date
    leftover_days: int  # days after those full months
    reason: MonthsReason

    @property
    def is_whole(self) -> bool:
        return self.months == self.months.to_integral_value()


def is_paid_ahead(start: date, today: date) -> bool:
    return today < start


def months_owed(start: date, today: date) -> MonthsOwed:
    if is_paid_ahead(start, today):
        return MonthsOwed(ZERO, 0, 0, MonthsReason.PAID_AHEAD)
    m = whole_months_between(start, today)
    leftover = (today - add_months(start, m)).days
    if m == 0:
        return MonthsOwed(ONE, 0, leftover, MonthsReason.FIRST_MONTH_FULL)
    if leftover <= 1:
        return MonthsOwed(Decimal(m), m, leftover, MonthsReason.LEFTOVER_FREE)
    if leftover <= 10:
        return MonthsOwed(m + HALF, m, leftover, MonthsReason.LEFTOVER_HALF)
    return MonthsOwed(Decimal(m + 1), m, leftover, MonthsReason.LEFTOVER_FULL)


# ---------------------------------------------------- 3.3 Interest, rounding


class RoundingDirection(Enum):
    UP = "up"
    DOWN = "down"
    NONE = "none"


def exact_interest(amount: int, rate: Decimal, months: Decimal) -> Decimal:
    """Current amount × rate% × months, with no rounding."""
    return Decimal(amount) * rate * months / 100


def round_interest(exact: Decimal) -> int:
    """Round to the nearest 500 Ks, judged on the part below 1,000."""
    if exact < 0:
        raise ValueError(f"interest cannot be negative, got {exact}")
    thousands, below = divmod(Decimal(exact), 1000)
    if below < 250:
        add = 0  # round down to the thousand
    elif below < 500:
        add = 500  # round up to 500
    elif below < 750:
        add = 500  # round down to 500
    else:
        add = 1000  # round up to the next thousand
    return int(thousands) * 1000 + add


@dataclass(frozen=True)
class Interest:
    amount: int
    rate: Decimal
    months: Decimal
    exact: Decimal
    collected: int

    @property
    def difference(self) -> Decimal:
        """Collected minus exact: +200 means rounded up 200."""
        return self.collected - self.exact

    @property
    def direction(self) -> RoundingDirection:
        if self.difference > 0:
            return RoundingDirection.UP
        if self.difference < 0:
            return RoundingDirection.DOWN
        return RoundingDirection.NONE


def interest_for(amount: int, rate: Decimal, months: Decimal) -> Interest:
    exact = exact_interest(amount, rate, months)
    return Interest(amount, rate, months, exact, round_interest(exact))


def to_x100(value: Decimal) -> int:
    """Hundredths of a kyat for saving, rounded to the nearest hundredth (half up)."""
    return int((Decimal(value) * 100).quantize(ONE, rounding=ROUND_HALF_UP))


def from_x100(value: int) -> Decimal:
    return Decimal(value) / 100


# ------------------------------------------------------------- 3.4 Redeem


@dataclass(frozen=True)
class RedeemQuote:
    owed: MonthsOwed
    interest: Interest
    loan_amount: int
    total: int


def quote_redeem(amount: int, rate: Decimal, start: date, today: date) -> RedeemQuote:
    """Collect the current amount plus the rounded interest (0 if paid ahead)."""
    _check_amount(amount)
    owed = months_owed(start, today)
    interest = interest_for(amount, rate, owed.months)
    return RedeemQuote(owed, interest, amount, amount + interest.collected)


# -------------------------------------------------------------- 3.5 Renew


@dataclass(frozen=True)
class RenewOption:
    months: Decimal
    is_all: bool


def renew_options(owed: MonthsOwed) -> list[RenewOption]:
    """One option per whole month, plus "All" (which may include a half).

    2 owed -> 1, 2 (all). 1½ owed -> 1, 1½ (all). Paid ahead -> none.
    """
    full = int(owed.months)
    options = [RenewOption(Decimal(n), n == owed.months) for n in range(1, full + 1)]
    if not owed.is_whole:
        options.append(RenewOption(owed.months, True))
    return options


class NewStartReason(Enum):
    WHOLE_MONTHS_FROM_START = "whole_months_from_start"  # renew whole months
    TODAY_HALF_MONTH = "today_half_month"  # renew including a half month
    TODAY_PARTIAL = "today_partial"  # partial payment
    PAID_AHEAD_KEPT = "paid_ahead_kept"  # partial payment while paid ahead


@dataclass(frozen=True)
class RenewQuote:
    owed: MonthsOwed
    months_paid: Decimal
    interest: Interest
    new_start: date
    new_start_reason: NewStartReason
    total: int


def quote_renew(
    amount: int, rate: Decimal, start: date, today: date, months_paid: Decimal | int
) -> RenewQuote:
    """Pay interest only, for one of the renew_options(). The amount stays."""
    _check_amount(amount)
    owed = months_owed(start, today)
    if owed.reason is MonthsReason.PAID_AHEAD:
        raise ValueError(f"already paid until {start}, renew is not allowed")
    months_paid = Decimal(months_paid)
    if months_paid not in [option.months for option in renew_options(owed)]:
        raise ValueError(f"{months_paid} months is not a renew option for {owed.months} owed")
    interest = interest_for(amount, rate, months_paid)
    if months_paid == months_paid.to_integral_value():
        new_start = add_months(start, int(months_paid))
        reason = NewStartReason.WHOLE_MONTHS_FROM_START
    else:
        new_start = today
        reason = NewStartReason.TODAY_HALF_MONTH
    return RenewQuote(owed, months_paid, interest, new_start, reason, interest.collected)


# ---------------------------------------------------- 3.6 Partial payment


@dataclass(frozen=True)
class PartialQuote:
    owed: MonthsOwed
    interest: Interest
    principal_paid: int
    total: int
    new_amount: int
    new_rate: Decimal
    rate_changed: bool
    new_start: date
    new_start_reason: NewStartReason


def quote_partial(
    amount: int,
    rate: Decimal,
    start: date,
    today: date,
    principal_paid: int,
    settings: RateSettings,
    special: bool = False,
) -> PartialQuote:
    """Pay all the rounded interest owed plus part of the loan.

    The new rate is picked from `settings`, which must be the settings in
    force today (assumption 10.3); a loan with the special rate keeps to the
    lower setting instead (spec 3.13). While paid ahead the start date is kept
    (assumption 10.2); otherwise it becomes today.
    """
    _check_amount(amount)
    _check_kyat(principal_paid, "principal_paid")
    if not 0 < principal_paid < amount:
        raise ValueError(
            f"paying off must be more than 0 and less than {amount}, got {principal_paid}"
        )
    owed = months_owed(start, today)
    interest = interest_for(amount, rate, owed.months)
    new_amount = amount - principal_paid
    new_rate = loan_rate(new_amount, settings, special)
    if owed.reason is MonthsReason.PAID_AHEAD:
        new_start, reason = start, NewStartReason.PAID_AHEAD_KEPT
    else:
        new_start, reason = today, NewStartReason.TODAY_PARTIAL
    return PartialQuote(
        owed=owed,
        interest=interest,
        principal_paid=principal_paid,
        total=interest.collected + principal_paid,
        new_amount=new_amount,
        new_rate=new_rate,
        rate_changed=new_rate != rate,
        new_start=new_start,
        new_start_reason=reason,
    )


# --------------------------------------------------- 3.14 Add money


@dataclass(frozen=True)
class AddMoneyQuote:
    """More money on the same item. `interest` is None when the customer pays it later."""

    owed: MonthsOwed
    interest: Interest | None
    total: int  # collected now: the interest, or 0
    money_given: int
    new_amount: int
    new_rate: Decimal
    rate_changed: bool
    new_start: date  # the new line's date: today, or the last line's when paid later


def quote_add_money(
    amount: int,
    rate: Decimal,
    start: date,
    today: date,
    added: int,
    pay_now: bool,
    settings: RateSettings,
    special: bool = False,
) -> AddMoneyQuote:
    """The customer takes `added` more on the same item (spec 3.14).

    Pay interest now: all the rounded interest owed on the current amount, and the
    new line is today's date with the new amount. Pay later: nothing now, and the
    new line keeps the last line's date, so the whole new amount counts from it.
    The interest is never taken out of the money given, and the two amounts never
    count from different dates. The rate is picked again from the new amount (the
    settings in force today), unless the loan has the special rate. Not while paid
    ahead: the new line would lose the months already paid, or lend for nothing.
    """
    _check_amount(amount)
    _check_kyat(added, "added")
    if added <= 0:
        raise ValueError(f"the money added must be more than 0, got {added}")
    if is_paid_ahead(start, today):
        raise ValueError(f"paid until {start}: money can't be added while paid ahead")
    owed = months_owed(start, today)
    new_amount = amount + added
    new_rate = loan_rate(new_amount, settings, special)
    if pay_now:
        interest = interest_for(amount, rate, owed.months)
        total, new_start = interest.collected, today
    else:
        interest, total, new_start = None, 0, start
    return AddMoneyQuote(
        owed=owed,
        interest=interest,
        total=total,
        money_given=added,
        new_amount=new_amount,
        new_rate=new_rate,
        rate_changed=new_rate != rate,
        new_start=new_start,
    )


# ------------------------------------------------------------- 3.8 Forfeit


def forfeit_date(forfeit_from: date) -> date:
    """One year after the loan's forfeit_from_date.

    That equals the current start date unless partial_resets_forfeit is off
    (spec 10.1).
    """
    return add_months(forfeit_from, FORFEIT_AFTER_MONTHS)


def can_forfeit_from(forfeit_from: date) -> date:
    """The first day the item can be forfeited: the day after the forfeit date
    (spec 10.5). Start 10 Nov 2026: forfeit date 10 Nov 2027, from 11 Nov 2027."""
    return forfeit_date(forfeit_from) + timedelta(days=1)


def can_forfeit(forfeit_from: date, today: date) -> bool:
    """True from the day after the forfeit date (spec 10.5). Never automatic."""
    return today >= can_forfeit_from(forfeit_from)


# ------------------------------------------------- Display (3.9 and screens)

# Fixed English month names, so the PC's language settings can't change them.
_MONTH_ABBR = ("Jan", "Feb", "Mar", "Apr", "May", "Jun",
               "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def format_date(d: date) -> str:
    """10 Nov 2026"""
    return f"{d.day} {_MONTH_ABBR[d.month - 1]} {d.year}"


def format_ks(value: int | Decimal) -> str:
    """455000 -> '455,000'. Decimal('17062.5') -> '17,062.50'."""
    if isinstance(value, int) or value == value.to_integral_value():
        return f"{int(value):,}"
    return f"{value:,.2f}"


def format_rate(rate: Decimal) -> str:
    """Decimal('3') -> '3%'. Decimal('2.5') -> '2.5%'."""
    return f"{rate.normalize():f}%"


def format_months(months: Decimal) -> str:
    """Decimal('2') -> '2'. Decimal('1.5') -> '1½'."""
    whole = int(months)
    if months == whole:
        return str(whole)
    if months - whole != HALF:
        raise ValueError(f"months must be whole or a half, got {months}")
    return f"{whole}½" if whole else "½"


def interest_formula(interest: Interest) -> str:
    """455,000 × 3% × 2"""
    return (f"{format_ks(interest.amount)} × {format_rate(interest.rate)}"
            f" × {format_months(interest.months)}")


def paper_line(line_date: date, amount: int) -> str:
    """The line the boss writes on the receipt: 10 Nov 2026 · 455,000"""
    return f"{format_date(line_date)} · {format_ks(amount)}"
