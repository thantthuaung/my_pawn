// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import java.math.BigDecimal
import java.math.RoundingMode
import java.time.LocalDate
import java.time.YearMonth
import java.time.temporal.ChronoUnit
import java.util.Locale

/**
 * The shop's rules (spec section 3), worked out exactly as the PC's pawnshop/calc.py does,
 * line for line (Boss OK 0.3.0): the phone works out today's total from its copy when the
 * laptop isn't connected. Pure functions of their inputs: no clock, no records.
 *
 * Money is whole kyat (Long); exact interest, rates and months are BigDecimal, as the PC's
 * Decimal. The spec's section 4 tables and 10,000 random loans (tests/shared/) are checked
 * against both, so the two can never disagree.
 */
object Calc {
    private val ZERO = BigDecimal.ZERO
    private val ONE = BigDecimal.ONE
    private val HALF = BigDecimal("0.5")
    private val HUNDRED = BigDecimal(100)
    private val THOUSAND = BigDecimal(1000)
    const val FORFEIT_AFTER_MONTHS = 12

    /**
     * The version of the rules and words this Boss OK works out on its own (the PC's live_copy.RULES).
     * One more whenever they change on the PC, together. Offline, a copy with newer rules than these
     * shows no totals ("Update Boss OK to see totals offline").
     */
    const val RULES_VERSION = 2 // 2 (24 Nov 2026): a cancelled payment is in no total

    // ------------------------------------------------------------ 3.1 Rates

    data class RateSettings(val rateLow: BigDecimal = BigDecimal("3"), val rateHigh: BigDecimal = BigDecimal("2.5"),
                            val threshold: Long = 2_000_000)

    fun pickRate(amount: Long, settings: RateSettings): BigDecimal =
        if (amount <= settings.threshold) settings.rateLow else settings.rateHigh

    fun specialRate(settings: RateSettings): BigDecimal =
        if (settings.rateHigh < settings.rateLow) settings.rateHigh else settings.rateLow

    fun loanRate(amount: Long, settings: RateSettings, special: Boolean = false): BigDecimal =
        if (special) specialRate(settings) else pickRate(amount, settings)

    // ------------------------------------------------------------ 3.2 Counting time

    /** The same day of the month, n months later; the last day of a shorter month. Always from `start`. */
    fun addMonths(start: LocalDate, n: Int): LocalDate {
        val index = start.monthValue - 1 + n
        val year = start.year + Math.floorDiv(index, 12)
        val month = Math.floorMod(index, 12) + 1
        return LocalDate.of(year, month, minOf(start.dayOfMonth, YearMonth.of(year, month).lengthOfMonth()))
    }

    /** The largest m with addMonths(start, m) <= today (start <= today). */
    fun wholeMonthsBetween(start: LocalDate, today: LocalDate): Int {
        var m = (today.year - start.year) * 12 + (today.monthValue - start.monthValue)
        if (addMonths(start, m) > today) m -= 1
        return m
    }

    enum class MonthsReason(val key: String) {
        PAID_AHEAD("paid_ahead"), FIRST_MONTH_FULL("first_month_full"), LEFTOVER_FREE("leftover_free"),
        LEFTOVER_HALF("leftover_half"), LEFTOVER_FULL("leftover_full"),
    }

    data class MonthsOwed(val months: BigDecimal, val wholeMonths: Int, val leftoverDays: Int, val reason: MonthsReason) {
        val isWhole: Boolean get() = months.compareTo(months.setScale(0, RoundingMode.DOWN)) == 0
    }

    fun isPaidAhead(start: LocalDate, today: LocalDate): Boolean = today < start

    fun monthsOwed(start: LocalDate, today: LocalDate): MonthsOwed {
        if (isPaidAhead(start, today)) return MonthsOwed(ZERO, 0, 0, MonthsReason.PAID_AHEAD)
        val m = wholeMonthsBetween(start, today)
        val leftover = ChronoUnit.DAYS.between(addMonths(start, m), today).toInt()
        return when {
            m == 0 -> MonthsOwed(ONE, 0, leftover, MonthsReason.FIRST_MONTH_FULL)
            leftover <= 1 -> MonthsOwed(BigDecimal(m), m, leftover, MonthsReason.LEFTOVER_FREE)
            leftover <= 10 -> MonthsOwed(BigDecimal(m).add(HALF), m, leftover, MonthsReason.LEFTOVER_HALF)
            else -> MonthsOwed(BigDecimal(m + 1), m, leftover, MonthsReason.LEFTOVER_FULL)
        }
    }

    // ------------------------------------------------------------ 3.3 Interest, rounding

    enum class RoundingDirection(val key: String) { UP("up"), DOWN("down"), NONE("none") }

    /** Current amount × rate% × months, with no rounding. */
    fun exactInterest(amount: Long, rate: BigDecimal, months: BigDecimal): BigDecimal =
        BigDecimal(amount).multiply(rate).multiply(months).divide(HUNDRED)

    /** To the nearest 500 Ks, judged on the part below 1,000. */
    fun roundInterest(exact: BigDecimal): Long {
        require(exact.signum() >= 0) { "interest cannot be negative, got $exact" }
        val (thousands, below) = exact.divideAndRemainder(THOUSAND)
        val add = when {
            below < BigDecimal(250) -> 0
            below < BigDecimal(500) -> 500
            below < BigDecimal(750) -> 500
            else -> 1000
        }
        return thousands.toLong() * 1000 + add
    }

    data class Interest(val amount: Long, val rate: BigDecimal, val months: BigDecimal, val exact: BigDecimal,
                        val collected: Long) {
        /** Collected minus exact: +200 means rounded up 200. */
        val difference: BigDecimal get() = BigDecimal(collected).subtract(exact)
        val direction: RoundingDirection get() = when (difference.signum()) {
            1 -> RoundingDirection.UP
            -1 -> RoundingDirection.DOWN
            else -> RoundingDirection.NONE
        }
    }

    fun interestFor(amount: Long, rate: BigDecimal, months: BigDecimal): Interest {
        val exact = exactInterest(amount, rate, months)
        return Interest(amount, rate, months, exact, roundInterest(exact))
    }

    // ------------------------------------------------------------ 3.4 Redeem

    data class RedeemQuote(val owed: MonthsOwed, val interest: Interest, val loanAmount: Long, val total: Long)

    fun quoteRedeem(amount: Long, rate: BigDecimal, start: LocalDate, today: LocalDate): RedeemQuote {
        require(amount > 0) { "amount must be more than 0, got $amount" }
        val owed = monthsOwed(start, today)
        val interest = interestFor(amount, rate, owed.months)
        return RedeemQuote(owed, interest, amount, amount + interest.collected)
    }

    // ------------------------------------------------------------ 3.5 Renew

    data class RenewOption(val months: BigDecimal, val isAll: Boolean)

    /** One option for each whole month, and "All" (which may include a half). Paid ahead: none. */
    fun renewOptions(owed: MonthsOwed): List<RenewOption> {
        val full = owed.months.toInt()
        val options = (1..full).map { RenewOption(BigDecimal(it), BigDecimal(it).compareTo(owed.months) == 0) }.toMutableList()
        if (!owed.isWhole) options += RenewOption(owed.months, true)
        return options
    }

    enum class NewStartReason(val key: String) {
        WHOLE_MONTHS_FROM_START("whole_months_from_start"), TODAY_HALF_MONTH("today_half_month"),
        TODAY_PARTIAL("today_partial"), PAID_AHEAD_KEPT("paid_ahead_kept"),
    }

    data class RenewQuote(val owed: MonthsOwed, val monthsPaid: BigDecimal, val interest: Interest, val newStart: LocalDate,
                          val newStartReason: NewStartReason, val total: Long)

    fun quoteRenew(amount: Long, rate: BigDecimal, start: LocalDate, today: LocalDate, monthsPaid: BigDecimal): RenewQuote {
        require(amount > 0) { "amount must be more than 0, got $amount" }
        val owed = monthsOwed(start, today)
        require(owed.reason != MonthsReason.PAID_AHEAD) { "already paid until $start, renew is not allowed" }
        require(renewOptions(owed).any { it.months.compareTo(monthsPaid) == 0 }) {
            "$monthsPaid months is not a renew option for ${owed.months} owed"
        }
        val interest = interestFor(amount, rate, monthsPaid)
        val whole = monthsPaid.compareTo(monthsPaid.setScale(0, RoundingMode.DOWN)) == 0
        return if (whole) RenewQuote(owed, monthsPaid, interest, addMonths(start, monthsPaid.toInt()),
            NewStartReason.WHOLE_MONTHS_FROM_START, interest.collected)
        else RenewQuote(owed, monthsPaid, interest, today, NewStartReason.TODAY_HALF_MONTH, interest.collected)
    }

    // ------------------------------------------------------------ 3.6 Partial payment

    data class PartialQuote(val owed: MonthsOwed, val interest: Interest, val principalPaid: Long, val total: Long,
                            val newAmount: Long, val newRate: BigDecimal, val rateChanged: Boolean, val newStart: LocalDate,
                            val newStartReason: NewStartReason)

    fun quotePartial(amount: Long, rate: BigDecimal, start: LocalDate, today: LocalDate, principalPaid: Long,
                     settings: RateSettings, special: Boolean = false): PartialQuote {
        require(amount > 0) { "amount must be more than 0, got $amount" }
        require(principalPaid in 1 until amount) { "paying off must be more than 0 and less than $amount, got $principalPaid" }
        val owed = monthsOwed(start, today)
        val interest = interestFor(amount, rate, owed.months)
        val newAmount = amount - principalPaid
        val newRate = loanRate(newAmount, settings, special)
        val (newStart, reason) = if (owed.reason == MonthsReason.PAID_AHEAD) start to NewStartReason.PAID_AHEAD_KEPT
            else today to NewStartReason.TODAY_PARTIAL
        return PartialQuote(owed, interest, principalPaid, interest.collected + principalPaid, newAmount, newRate,
            newRate.compareTo(rate) != 0, newStart, reason)
    }

    // ------------------------------------------------------------ 3.14 Add money

    data class AddMoneyQuote(val owed: MonthsOwed, val interest: Interest?, val total: Long, val moneyGiven: Long,
                             val newAmount: Long, val newRate: BigDecimal, val rateChanged: Boolean, val newStart: LocalDate)

    fun quoteAddMoney(amount: Long, rate: BigDecimal, start: LocalDate, today: LocalDate, added: Long, payNow: Boolean,
                      settings: RateSettings, special: Boolean = false): AddMoneyQuote {
        require(amount > 0) { "amount must be more than 0, got $amount" }
        require(added > 0) { "the money added must be more than 0, got $added" }
        require(!isPaidAhead(start, today)) { "paid until $start: money can't be added while paid ahead" }
        val owed = monthsOwed(start, today)
        val newAmount = amount + added
        val newRate = loanRate(newAmount, settings, special)
        val interest = if (payNow) interestFor(amount, rate, owed.months) else null
        return AddMoneyQuote(owed, interest, interest?.collected ?: 0, added, newAmount, newRate,
            newRate.compareTo(rate) != 0, if (payNow) today else start)
    }

    // ------------------------------------------------------------ 3.8 Forfeit

    fun forfeitDate(forfeitFrom: LocalDate): LocalDate = addMonths(forfeitFrom, FORFEIT_AFTER_MONTHS)

    /** The day after the forfeit date (spec 10.5). */
    fun canForfeitFrom(forfeitFrom: LocalDate): LocalDate = forfeitDate(forfeitFrom).plusDays(1)

    fun canForfeit(forfeitFrom: LocalDate, today: LocalDate): Boolean = today >= canForfeitFrom(forfeitFrom)

    // ------------------------------------------------------------ how the PC writes them

    private val MONTH_ABBR = listOf("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

    /** 10 Nov 2026 */
    fun formatDate(day: LocalDate): String = "${day.dayOfMonth} ${MONTH_ABBR[day.monthValue - 1]} ${day.year}"

    /** 455000 → 455,000 */
    fun formatKs(value: Long): String = String.format(Locale.US, "%,d", value)

    /** 17062.5 → 17,062.50 (whole: 27,300); rounded half to even, as the PC's Decimal. */
    fun formatKs(value: BigDecimal): String =
        if (value.compareTo(value.setScale(0, RoundingMode.DOWN)) == 0) formatKs(value.toLong())
        else String.format(Locale.US, "%,.2f", value.setScale(2, RoundingMode.HALF_EVEN))

    /** 3 → 3%, 2.5 → 2.5% */
    fun formatRate(rate: BigDecimal): String = plain(rate) + "%"

    /** 2 → 2, 1.5 → 1½, 0.5 → ½ */
    fun formatMonths(months: BigDecimal): String {
        val whole = months.toInt()
        if (months.compareTo(BigDecimal(whole)) == 0) return "$whole"
        require(months.subtract(BigDecimal(whole)).compareTo(HALF) == 0) { "months must be whole or a half, got $months" }
        return if (whole != 0) "$whole½" else "½"
    }

    /** The line the boss writes on the receipt: 10 Nov 2026 · 455,000 */
    fun paperLine(day: LocalDate, amount: Long): String = "${formatDate(day)} · ${formatKs(amount)}"

    /** A BigDecimal as the PC writes it plainly: 27300, 17062.5, 1.5, 0 (no trailing zeros). */
    fun plain(value: BigDecimal): String = value.stripTrailingZeros().toPlainString()
}
