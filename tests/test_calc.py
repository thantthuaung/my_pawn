# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Tests for pawnshop/calc.py.

The first half is every test case from section 4 of PAWN_SHOP_SPEC.md.
The second half covers edge cases and the assumptions in section 10.
"""
from datetime import date
from decimal import Decimal as D

import pytest

from pawnshop import calc
from pawnshop.calc import MonthsReason, NewStartReason, RateSettings, RoundingDirection

SETTINGS = RateSettings()
TODAY = date(2026, 10, 21)


def options(owed):
    return [(option.months, option.is_all) for option in calc.renew_options(owed)]


# ================================================= Section 4: rates


@pytest.mark.parametrize(
    "amount, rate",
    [
        (199_999, D("3")),
        (2_000_000, D("3")),
        (2_000_001, D("2.5")),
        (2_400_000, D("2.5")),
    ],
)
def test_rate(amount, rate):
    assert calc.pick_rate(amount, SETTINGS) == rate


# ========================================== Section 4: months owed


@pytest.mark.parametrize(
    "start, today, owed",
    [
        (date(2026, 10, 1), date(2026, 10, 1), D("1")),
        (date(2026, 10, 1), date(2026, 10, 20), D("1")),
        (date(2026, 10, 1), date(2026, 11, 1), D("1")),
        (date(2026, 10, 1), date(2026, 11, 2), D("1")),
        (date(2026, 10, 1), date(2026, 11, 3), D("1.5")),
        (date(2026, 10, 1), date(2026, 11, 11), D("1.5")),
        (date(2026, 10, 1), date(2026, 11, 12), D("2")),
        (date(2026, 9, 10), date(2026, 10, 21), D("2")),
        (date(2027, 1, 31), date(2027, 2, 28), D("1")),
        (date(2027, 1, 31), date(2027, 3, 31), D("2")),
        (date(2026, 11, 10), date(2026, 11, 1), D("0")),  # paid ahead
    ],
)
def test_months_owed(start, today, owed):
    assert calc.months_owed(start, today).months == owed


# ============================================= Section 4: rounding


@pytest.mark.parametrize(
    "exact, collected, difference",
    [
        ("27300", 27_500, "200"),
        ("13650", 13_500, "-150"),
        ("6450", 6_500, "50"),
        ("6150", 6_000, "-150"),
        ("15000", 15_000, "0"),
        ("17062.50", 17_000, "-62.50"),
        ("1249", 1_000, None),
        ("1250", 1_500, None),
        ("1749", 1_500, None),
        ("1750", 2_000, None),
        ("0", 0, None),
    ],
)
def test_rounding(exact, collected, difference):
    assert calc.round_interest(D(exact)) == collected
    if difference is not None:
        assert collected - D(exact) == D(difference)


# ============================================ Section 4: scenarios


def test_scenario_1_redeem():
    q = calc.quote_redeem(455_000, D("3"), date(2026, 9, 10), TODAY)
    assert q.owed.months == 2
    assert q.interest.rate == D("3")
    assert q.interest.exact == 27_300
    assert q.interest.collected == 27_500
    assert q.total == 482_500


def test_scenario_2_renew_all():
    q = calc.quote_renew(455_000, D("3"), date(2026, 9, 10), TODAY, 2)
    assert options(q.owed) == [(1, False), (2, True)]  # "1 month", "2 months · all"
    assert q.total == 27_500
    assert q.new_start == date(2026, 11, 10)
    assert calc.paper_line(q.new_start, 455_000) == "10 Nov 2026 · 455,000"


def test_scenario_3_renew_one_month():
    q = calc.quote_renew(455_000, D("3"), date(2026, 9, 10), TODAY, 1)
    assert q.interest.exact == 13_650
    assert q.total == 13_500
    assert q.new_start == date(2026, 10, 10)


def test_scenario_4_renew_with_half_month():
    start, today = date(2026, 10, 1), date(2026, 11, 5)
    owed = calc.months_owed(start, today)
    assert owed.months == D("1.5")
    assert options(owed) == [(1, False), (D("1.5"), True)]  # "1 month", "All 1½ months"

    one = calc.quote_renew(300_000, D("3"), start, today, 1)
    assert one.total == 9_000
    assert one.new_start == date(2026, 11, 1)

    all_ = calc.quote_renew(300_000, D("3"), start, today, D("1.5"))
    assert all_.total == 13_500
    assert all_.new_start == today


def test_scenario_5_partial_payment():
    q = calc.quote_partial(215_000, D("3"), date(2026, 9, 25), TODAY, 100_000, SETTINGS)
    assert q.owed.months == 1
    assert q.interest.exact == 6_450
    assert q.interest.collected == 6_500
    assert q.total == 106_500
    assert q.new_amount == 115_000
    assert q.new_rate == D("3")
    assert q.new_start == TODAY
    assert calc.paper_line(q.new_start, q.new_amount) == "21 Oct 2026 · 115,000"


def test_scenario_6_partial_payment_crossing_threshold():
    q = calc.quote_partial(2_400_000, D("2.5"), date(2026, 10, 1), TODAY, 500_000, SETTINGS)
    assert q.owed.months == 1
    assert q.interest.collected == 60_000
    assert q.total == 560_000
    assert q.new_amount == 1_900_000
    assert q.new_rate == D("3")
    assert q.rate_changed


def test_scenario_7_paid_ahead():
    start = date(2026, 11, 10)
    today = date(2026, 11, 1)

    redeem = calc.quote_redeem(455_000, D("3"), start, today)
    assert redeem.interest.collected == 0
    assert redeem.total == 455_000

    assert calc.renew_options(calc.months_owed(start, today)) == []  # renew disabled
    with pytest.raises(ValueError):
        calc.quote_renew(455_000, D("3"), start, today, 1)

    later = calc.quote_redeem(455_000, D("3"), start, date(2026, 11, 12))
    assert later.owed.months == 1
    assert later.interest.exact == 13_650
    assert later.interest.collected == 13_500


def test_scenario_8_forfeit_date():
    assert calc.forfeit_date(date(2026, 11, 10)) == date(2027, 11, 10)


# =============================================== Extra: add_months


@pytest.mark.parametrize(
    "start, n, expected",
    [
        (date(2027, 1, 31), 1, date(2027, 2, 28)),
        (date(2027, 1, 31), 2, date(2027, 3, 31)),  # not chained through 28 Feb
        (date(2028, 1, 31), 1, date(2028, 2, 29)),  # leap year
        (date(2026, 12, 15), 1, date(2027, 1, 15)),  # into next year
        (date(2026, 10, 31), 1, date(2026, 11, 30)),
        (date(2028, 2, 29), 12, date(2029, 2, 28)),
        (date(2026, 10, 1), 0, date(2026, 10, 1)),
    ],
)
def test_add_months(start, n, expected):
    assert calc.add_months(start, n) == expected


# ====================================== Extra: months owed reasons


@pytest.mark.parametrize(
    "today, reason, whole, leftover",
    [
        (date(2026, 9, 30), MonthsReason.PAID_AHEAD, 0, 0),
        (date(2026, 10, 1), MonthsReason.FIRST_MONTH_FULL, 0, 0),
        (date(2026, 10, 31), MonthsReason.FIRST_MONTH_FULL, 0, 30),
        (date(2026, 11, 2), MonthsReason.LEFTOVER_FREE, 1, 1),
        (date(2026, 11, 3), MonthsReason.LEFTOVER_HALF, 1, 2),
        (date(2026, 11, 11), MonthsReason.LEFTOVER_HALF, 1, 10),
        (date(2026, 11, 12), MonthsReason.LEFTOVER_FULL, 1, 11),
    ],
)
def test_months_owed_reason(today, reason, whole, leftover):
    owed = calc.months_owed(date(2026, 10, 1), today)
    assert (owed.reason, owed.whole_months, owed.leftover_days) == (reason, whole, leftover)


def test_time_passed_for_scenario_1():
    # Shown on screen as "1 month 11 days".
    owed = calc.months_owed(date(2026, 9, 10), TODAY)
    assert (owed.whole_months, owed.leftover_days) == (1, 11)


# ================================================== Extra: renew


def test_renew_options_whole_one_month():
    assert options(calc.months_owed(date(2026, 10, 1), date(2026, 10, 20))) == [(1, True)]


def test_renew_options_three_and_a_half():
    owed = calc.months_owed(date(2026, 6, 1), date(2026, 9, 5))
    assert owed.months == D("3.5")
    assert options(owed) == [(1, False), (2, False), (3, False), (D("3.5"), True)]


@pytest.mark.parametrize("months_paid", [0, D("0.5"), D("1.5"), 3])
def test_renew_rejects_months_not_offered(months_paid):
    with pytest.raises(ValueError):  # 2 months owed
        calc.quote_renew(455_000, D("3"), date(2026, 9, 10), TODAY, months_paid)


def test_renew_new_start_reasons():
    start, today = date(2026, 10, 1), date(2026, 11, 5)
    whole = calc.quote_renew(300_000, D("3"), start, today, 1)
    half = calc.quote_renew(300_000, D("3"), start, today, D("1.5"))
    assert whole.new_start_reason is NewStartReason.WHOLE_MONTHS_FROM_START
    assert half.new_start_reason is NewStartReason.TODAY_HALF_MONTH


def test_renew_all_can_move_start_past_today():
    q = calc.quote_renew(455_000, D("3"), date(2026, 9, 10), TODAY, 2)
    assert q.new_start > TODAY
    assert calc.is_paid_ahead(q.new_start, TODAY)


# ======================================== Extra: partial payment


@pytest.mark.parametrize("paid", [0, -1, 215_000, 300_000])
def test_partial_rejects_bad_amounts(paid):
    with pytest.raises(ValueError):
        calc.quote_partial(215_000, D("3"), date(2026, 9, 25), TODAY, paid, SETTINGS)


def test_partial_while_paid_ahead_keeps_start_date():
    # Assumption 10.2
    start = date(2026, 11, 10)
    q = calc.quote_partial(455_000, D("3"), start, date(2026, 11, 1), 100_000, SETTINGS)
    assert q.interest.collected == 0
    assert q.total == 100_000
    assert q.new_start == start
    assert q.new_start_reason is NewStartReason.PAID_AHEAD_KEPT


def test_partial_picks_rate_from_todays_settings():
    # Assumption 10.3: the owner changed the low rate to 4%. Interest owed
    # is still charged at the loan's stored 3%; the new amount gets 4%.
    new_settings = RateSettings(rate_low=D("4"))
    q = calc.quote_partial(215_000, D("3"), date(2026, 9, 25), TODAY, 100_000, new_settings)
    assert q.interest.exact == 6_450
    assert q.new_rate == D("4")
    assert q.rate_changed


def test_partial_same_band_rate_not_changed():
    q = calc.quote_partial(215_000, D("3"), date(2026, 9, 25), TODAY, 100_000, SETTINGS)
    assert not q.rate_changed


# ========================================== Extra: rates, rounding


def test_custom_rate_settings():
    settings = RateSettings(rate_low=D("3.5"), rate_high=D("2"), threshold=1_000_000)
    assert calc.pick_rate(1_000_000, settings) == D("3.5")
    assert calc.pick_rate(1_000_001, settings) == D("2")


@pytest.mark.parametrize(
    "amount, months, direction",
    [
        (455_000, D("2"), RoundingDirection.UP),  # 27,300 -> 27,500
        (455_000, D("1"), RoundingDirection.DOWN),  # 13,650 -> 13,500
        (500_000, D("1"), RoundingDirection.NONE),  # 15,000
    ],
)
def test_rounding_direction(amount, months, direction):
    assert calc.interest_for(amount, D("3"), months).direction is direction


def test_rounding_keeps_decimals_exact():
    interest = calc.interest_for(455_000, D("2.5"), D("1.5"))
    assert interest.exact == D("17062.5")
    assert interest.collected == 17_000
    assert interest.difference == D("-62.5")


@pytest.mark.parametrize(
    "value, x100",
    [
        (D("27300"), 2_730_000),
        (D("17062.5"), 1_706_250),
        (D("-62.5"), -6_250),
        (D("50000.025"), 5_000_003),  # 2,000,001 × 2.5%: rounded half up
        (D("-0.025"), -3),
        (D("0"), 0),
    ],
)
def test_x100_rounds_to_nearest_hundredth(value, x100):
    assert calc.to_x100(value) == x100


def test_from_x100():
    assert calc.from_x100(2_730_000) == D("27300")
    assert calc.from_x100(-6_250) == D("-62.5")


def test_saved_exact_plus_difference_equals_collected():
    # Even when the exact interest has 3 decimals, the saved values add up.
    interest = calc.interest_for(2_000_001, D("2.5"), D("1"))
    assert interest.exact == D("50000.025")
    exact_x100 = calc.to_x100(interest.exact)
    diff_x100 = calc.to_x100(interest.difference)
    assert exact_x100 + diff_x100 == interest.collected * 100


def test_negative_interest_rejected():
    with pytest.raises(ValueError):
        calc.round_interest(D("-1"))


@pytest.mark.parametrize("amount", [455_000.0, D("455000"), "455000", True])
def test_money_must_be_int(amount):
    with pytest.raises(TypeError):
        calc.quote_redeem(amount, D("3"), date(2026, 9, 10), TODAY)


# ================================================ Extra: forfeit


def test_can_forfeit_only_from_the_day_after_the_forfeit_date():
    """Spec 10.5: start 10 Nov 2026, forfeit date 10 Nov 2027, forfeited from 11 Nov 2027."""
    start = date(2026, 11, 10)
    assert calc.forfeit_date(start) == date(2027, 11, 10)
    assert calc.can_forfeit_from(start) == date(2027, 11, 11)
    assert not calc.can_forfeit(start, date(2027, 11, 9))
    assert not calc.can_forfeit(start, date(2027, 11, 10))  # on the forfeit date: not yet
    assert calc.can_forfeit(start, date(2027, 11, 11))


def test_can_forfeit_from_after_a_month_end_forfeit_date():
    assert calc.can_forfeit_from(date(2027, 2, 28)) == date(2028, 2, 29)  # forfeit date 28 Feb 2028
    assert calc.can_forfeit_from(date(2026, 12, 31)) == date(2028, 1, 1)


# ================================================ Extra: display


@pytest.mark.parametrize(
    "value, text",
    [
        (455_000, "455,000"),
        (0, "0"),
        (2_400_000, "2,400,000"),
        (D("17062.5"), "17,062.50"),
        (D("27300"), "27,300"),
        (D("-150"), "-150"),
    ],
)
def test_format_ks(value, text):
    assert calc.format_ks(value) == text


def test_format_helpers():
    assert calc.format_date(date(2026, 11, 10)) == "10 Nov 2026"
    assert calc.format_rate(D("3")) == "3%"
    assert calc.format_rate(D("2.50")) == "2.5%"
    assert calc.format_rate(D("30")) == "30%"
    assert calc.format_months(D("1.5")) == "1½"
    assert calc.format_months(D("0.5")) == "½"
    assert calc.format_months(D("2")) == "2"
    interest = calc.interest_for(455_000, D("3"), D("2"))
    assert calc.interest_formula(interest) == "455,000 × 3% × 2"
