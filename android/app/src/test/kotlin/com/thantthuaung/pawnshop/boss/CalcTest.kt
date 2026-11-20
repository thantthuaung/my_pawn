// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import java.math.BigDecimal
import java.time.LocalDate

/**
 * Boss OK 0.3.0: the phone's rules (Calc) give what the PC's pawnshop/calc.py gives: every
 * case of the spec's section 4 (tests/shared/section4.json, the PC's test_calc.py runs the same
 * file), and 10,000 loans made up at random with the PC's answers (calc_random.jsonl.gz).
 */
class CalcTest {
    private val section4 = Shared.json("section4.json")
    private val settings = section4.getJSONObject("settings").let {
        Calc.RateSettings(BigDecimal(it.getString("rate_low")), BigDecimal(it.getString("rate_high")), it.getLong("threshold"))
    }

    private fun day(text: String) = LocalDate.parse(text)

    private fun same(expected: String, actual: BigDecimal, what: String) =
        assertEquals(what, BigDecimal(expected).stripTrailingZeros(), actual.stripTrailingZeros())

    @Test
    fun section4Rates() {
        val rates = section4.getJSONArray("rates")
        for (i in 0 until rates.length()) {
            val case = rates.getJSONObject(i)
            same(case.getString("rate"), Calc.pickRate(case.getLong("amount"), settings), "rate for ${case.getLong("amount")}")
        }
    }

    @Test
    fun section4MonthsOwed() {
        val cases = section4.getJSONArray("months_owed")
        for (i in 0 until cases.length()) {
            val case = cases.getJSONObject(i)
            val owed = Calc.monthsOwed(day(case.getString("start")), day(case.getString("today")))
            same(case.getString("months"), owed.months, case.toString())
            assertEquals(case.optBoolean("paid_ahead"), owed.reason == Calc.MonthsReason.PAID_AHEAD)
        }
    }

    @Test
    fun section4Rounding() {
        val cases = section4.getJSONArray("rounding")
        for (i in 0 until cases.length()) {
            val case = cases.getJSONObject(i)
            val exact = BigDecimal(case.getString("exact"))
            assertEquals(case.toString(), case.getLong("collected"), Calc.roundInterest(exact))
            if (case.has("difference")) same(case.getString("difference"), BigDecimal(case.getLong("collected")).subtract(exact), "difference")
        }
    }

    @Test
    fun section4Scenarios() {
        val cases = section4.getJSONArray("scenarios")
        for (i in 0 until cases.length()) scenario(cases.getJSONObject(i))
    }

    private fun scenario(case: JSONObject) {
        val name = case.getString("name")
        val expect = case.getJSONObject("expect")
        if (case.getString("kind") == "forfeit") {
            assertEquals(name, expect.getString("forfeit_date"), Calc.forfeitDate(day(case.getString("start"))).toString())
            return
        }
        val amount = case.getLong("amount")
        val rate = BigDecimal(case.getString("rate"))
        val start = day(case.getString("start"))
        val today = day(case.getString("today"))
        val owed = Calc.monthsOwed(start, today)
        if (expect.has("options")) {
            val options = expect.getJSONArray("options")
            val got = Calc.renewOptions(owed)
            assertEquals(name, options.length(), got.size)
            for (j in 0 until options.length()) {
                same(options.getJSONArray(j).getString(0), got[j].months, name)
                assertEquals(name, options.getJSONArray(j).getBoolean(1), got[j].isAll)
            }
        }
        val interest: Calc.Interest
        val total: Long
        when (case.getString("kind")) {
            "redeem" -> Calc.quoteRedeem(amount, rate, start, today).let { interest = it.interest; total = it.total }
            "renew" -> {
                val months = BigDecimal(case.getString("months_paid"))
                if (expect.optBoolean("refused")) {
                    assertTrue(name, runCatching { Calc.quoteRenew(amount, rate, start, today, months) }.isFailure)
                    return
                }
                val quote = Calc.quoteRenew(amount, rate, start, today, months)
                interest = quote.interest
                total = quote.total
                assertEquals(name, expect.getString("new_start"), quote.newStart.toString())
                if (expect.has("paper_line")) assertEquals(name, expect.getString("paper_line"), Calc.paperLine(quote.newStart, amount))
            }
            else -> {
                val quote = Calc.quotePartial(amount, rate, start, today, case.getLong("principal_paid"), settings)
                interest = quote.interest
                total = quote.total
                assertEquals(name, expect.getLong("new_amount"), quote.newAmount)
                same(expect.getString("new_rate"), quote.newRate, name)
                assertEquals(name, expect.optBoolean("rate_changed"), quote.rateChanged)
                if (expect.has("new_start")) assertEquals(name, expect.getString("new_start"), quote.newStart.toString())
                if (expect.has("paper_line")) assertEquals(name, expect.getString("paper_line"), Calc.paperLine(quote.newStart, quote.newAmount))
            }
        }
        if (expect.has("months")) same(expect.getString("months"), owed.months, name)
        if (expect.has("exact")) same(expect.getString("exact"), interest.exact, name)
        if (expect.has("interest")) assertEquals(name, expect.getLong("interest"), interest.collected)
        if (expect.has("total")) assertEquals(name, expect.getLong("total"), total)
    }

    /** The 10,000 loans made up at random: every figure the PC works out, the phone works out the same. */
    @Test
    fun tenThousandRandomLoansAgreeWithThePc() {
        var count = 0
        for (line in Shared.lines("calc_random.jsonl.gz")) {
            val case = JSONObject(line)
            val e = case.getJSONObject("expect")
            val s = case.getJSONObject("settings").let {
                Calc.RateSettings(BigDecimal(it.getString("rate_low")), BigDecimal(it.getString("rate_high")), it.getLong("threshold"))
            }
            val amount = case.getLong("amount")
            val rate = BigDecimal(case.getString("rate"))
            val start = day(case.getString("start"))
            val today = day(case.getString("today"))
            val special = case.getBoolean("special")
            val where = "case ${count + 1}: $line"
            assertEquals(where, e.getString("pick_rate"), Calc.plain(Calc.pickRate(amount, s)))
            assertEquals(where, e.getString("loan_rate"), Calc.plain(Calc.loanRate(amount, s, special)))
            val owed = Calc.monthsOwed(start, today)
            val o = e.getJSONObject("owed")
            assertEquals(where, listOf(o.getString("months"), o.getInt("whole"), o.getInt("leftover"), o.getString("reason")),
                listOf(Calc.plain(owed.months), owed.wholeMonths, owed.leftoverDays, owed.reason.key))
            val redeem = Calc.quoteRedeem(amount, rate, start, today)
            assertEquals(where, listOf(e.getString("exact"), e.getLong("interest"), e.getString("difference"),
                e.getString("direction"), e.getLong("redeem_total")),
                listOf(Calc.plain(redeem.interest.exact), redeem.interest.collected, Calc.plain(redeem.interest.difference),
                    redeem.interest.direction.key, redeem.total))
            val renew = e.getJSONArray("renew")
            val options = Calc.renewOptions(owed)
            assertEquals(where, renew.length(), options.size)
            for (j in 0 until renew.length()) {
                val r = renew.getJSONObject(j)
                val quote = Calc.quoteRenew(amount, rate, start, today, options[j].months)
                assertEquals(where, listOf(r.getString("months"), r.getBoolean("all"), r.getString("months_text"), r.getLong("total"),
                    r.getString("new_start"), r.getString("reason")),
                    listOf(Calc.plain(options[j].months), options[j].isAll, Calc.formatMonths(options[j].months), quote.total,
                        quote.newStart.toString(), quote.newStartReason.key))
            }
            assertEquals(where, listOf(e.getString("forfeit_date"), e.getString("can_forfeit_from"), e.getBoolean("can_forfeit"),
                e.getBoolean("paid_ahead")),
                listOf(Calc.forfeitDate(start).toString(), Calc.canForfeitFrom(start).toString(), Calc.canForfeit(start, today),
                    Calc.isPaidAhead(start, today)))
            assertEquals(where, listOf(e.getString("format_ks"), e.getString("format_exact"), e.getString("format_rate"),
                e.getString("paper_line"), e.getString("add_months")),
                listOf(Calc.formatKs(amount), Calc.formatKs(redeem.interest.exact), Calc.formatRate(rate), Calc.paperLine(start, amount),
                    Calc.addMonths(start, case.getInt("months_to_add")).toString()))
            if (e.has("partial")) {
                val p = e.getJSONObject("partial")
                val quote = Calc.quotePartial(amount, rate, start, today, case.getLong("principal_paid"), s, special)
                assertEquals(where, listOf(p.getLong("total"), p.getLong("new_amount"), p.getString("new_rate"), p.getBoolean("rate_changed"),
                    p.getString("new_start"), p.getString("reason")),
                    listOf(quote.total, quote.newAmount, Calc.plain(quote.newRate), quote.rateChanged, quote.newStart.toString(),
                        quote.newStartReason.key))
            }
            for ((key, payNow) in listOf("add_now" to true, "add_later" to false)) {
                if (!e.has(key)) continue
                val a = e.getJSONObject(key)
                val quote = Calc.quoteAddMoney(amount, rate, start, today, case.getLong("added"), payNow, s, special)
                assertEquals(where, listOf(a.getLong("total"), a.getLong("new_amount"), a.getString("new_rate"), a.getBoolean("rate_changed"),
                    a.getString("new_start")),
                    listOf(quote.total, quote.newAmount, Calc.plain(quote.newRate), quote.rateChanged, quote.newStart.toString()))
            }
            count++
        }
        assertEquals(10_000, count)
    }
}
