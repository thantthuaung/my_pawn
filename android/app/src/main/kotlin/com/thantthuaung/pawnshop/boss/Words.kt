// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import java.math.BigDecimal
import java.time.LocalDate
import java.time.LocalDateTime

/**
 * The PC's own words for what Boss OK shows (pawnshop/ui/strings.py), so a page from the
 * phone's copy (Boss OK 0.3.0) reads exactly as the same page from the laptop. AnswersTest
 * checks the phone's answers against the PC's, word for word, on the same records.
 */
object Words {
    val ITEM_TYPES = mapOf("normal" to "Normal", "small_box" to "Small box", "package" to "Package")
    private val WEEKDAYS = listOf("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

    const val CHIP_ACTIVE = "Active"
    const val CHIP_WITH_BOSS = "Receipt with boss"
    const val CHIP_DONE = "Done"
    const val CHIP_FORFEITED = "Forfeited"
    const val CHIP_DONE_NO_RECEIPT = "Done · no receipt"
    const val TAG_COUNTING = "Counting"
    const val TAG_REPORTED_LOST = "Receipt reported lost"
    const val PAST_YEAR_NEXT = "Past its 1-year date: the boss allows the payment first."
    val STATUS_NAMES = mapOf("active" to CHIP_ACTIVE, "done" to CHIP_DONE, "forfeited" to CHIP_FORFEITED)

    fun chipReportedLost(number: String) = "Receipt reported lost ($number)"
    fun chipWaitingCount(n: Long) = "Waiting to be counted: Count $n"
    fun chipSpecial(rate: String) = "Special $rate"
    fun lostCaseNote(number: String) = "Lost-receipt case $number"
    fun caseNumber(caseId: Long) = "LR-$caseId"

    fun noMatch(day: String, amount: String) = "No loan found for $day and $amount."
    const val NO_MATCH_CHECK = "Check the date and amount on the first line of the receipt."
    fun noMatchDay(day: String) = "No loan found for $day."
    const val NO_MATCH_DAY_CHECK = "Check the date on the first line of the receipt."
    fun beforeGoLive(day: String) = "This receipt is from before the app started on $day. Use the paper book."

    /** 3 loans match 10 Sep 2026 · 455,000; by the date alone, … · any amount */
    fun matches(n: Int, day: LocalDate, amount: Long?): String {
        val found = if (n == 1) "1 loan matches" else "$n loans match"
        return if (amount == null) "$found ${Calc.formatDate(day)} · any amount" else "$found ${Calc.paperLine(day, amount)}"
    }

    /** 1 month, 2 months, 1½ months, ½ month, 0 months */
    fun monthsText(months: BigDecimal): String =
        "${Calc.formatMonths(months)} ${if (months.signum() > 0 && months <= BigDecimal.ONE) "month" else "months"}"

    /** Wed 21 Oct 2026 */
    fun todayHeader(day: LocalDate): String = "${WEEKDAYS[day.dayOfWeek.value - 1]} ${Calc.formatDate(day)}"

    /** 9:15 PM */
    fun clockTime(moment: LocalDateTime): String {
        val hour = if (moment.hour % 12 == 0) 12 else moment.hour % 12
        return "$hour:${"%02d".format(moment.minute)} ${if (moment.hour < 12) "AM" else "PM"}"
    }

    /** "2026-10-21 21:15:00" → 21 Oct 2026 · 9:15 PM */
    fun logTime(stamp: String): String {
        val moment = stamp(stamp)
        return "${Calc.formatDate(moment.toLocalDate())} · ${clockTime(moment)}"
    }

    fun stamp(text: String): LocalDateTime = LocalDateTime.parse(text.trim().replace(' ', 'T'))

    // ------------------------------------------------------------ the closing summary and Today (0.2.4)

    fun itemsOutText(count: Long) = when (count) { 0L -> "no items out"; 1L -> "1 item out"; else -> "$count items out" }

    fun receiptsWithYouText(count: Long) = when (count) {
        0L -> "no receipts with you"; 1L -> "1 receipt still with you"; else -> "$count receipts still with you"
    }

    fun collectedText(collected: Long) = if (collected != 0L) "collected ${Calc.formatKs(collected)} Ks" else "nothing collected yet"

    data class Figures(val collected: Long, val itemsOut: Long, val withBoss: Long, val notDone: Long, val openCounts: Long)

    fun closingLine(f: Figures): String {
        val parts = mutableListOf(collectedText(f.collected))
        if (f.collected != 0L || f.itemsOut != 0L) parts += itemsOutText(f.itemsOut)
        parts += receiptsWithYouText(f.withBoss)
        return "Today: " + parts.joinToString(" · ")
    }

    fun closingWarning(f: Figures): String {
        val parts = mutableListOf<String>()
        if (f.notDone != 0L) parts += if (f.notDone == 1L) "1 item to fetch not marked Done" else "${f.notDone} items to fetch not marked Done"
        if (f.openCounts != 0L) parts += if (f.openCounts == 1L) "1 count still open" else "${f.openCounts} counts still open"
        return parts.joinToString(" · ")
    }

    fun summarySaid(f: Figures): String {
        val parts = mutableListOf(collectedText(f.collected))
        if (f.collected != 0L || f.itemsOut != 0L) parts += itemsOutText(f.itemsOut)
        return "The summary said: " + parts.joinToString(" · ")
    }

    fun todaySummaryGoes(time: String) = "The closing summary goes at $time."
    fun todaySummarySent(time: String) = "Closing summary sent at $time."
    fun todaySummarySentEarly(time: String) = "Closing summary sent at $time, as the PC app closed."
    fun todayChanged(time: String) = "Changed after the summary at $time"
}
