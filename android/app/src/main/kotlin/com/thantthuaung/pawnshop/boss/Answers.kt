// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.json.JSONArray
import org.json.JSONObject
import java.math.BigDecimal
import java.time.LocalDate
import java.time.LocalTime

/** The phone's copy of the records, read with the PC's own SQL (the copy has the PC's tables and columns). */
fun interface Rows {
    fun query(sql: String, vararg args: Any?): List<Map<String, Any?>>
}

/**
 * Boss OK 0.3.0: what the laptop answers (pawnshop/phone/app_storage.py), worked out on the
 * phone from its copy of the records, so Look up, a loan with today's total, Items to fetch
 * and Today still work while the laptop isn't connected. The same SQL as the PC, the same
 * rules (Calc) and the same words (Words): AnswersTest checks every answer against the PC's
 * on the same records, and they must be equal. Read-only: nothing here writes.
 */
class Answers(private val rows: Rows) {

    // ------------------------------------------------------------ reading the copy

    private fun one(sql: String, vararg args: Any?): Map<String, Any?>? = rows.query(sql, *args).firstOrNull()

    private fun long(row: Map<String, Any?>, key: String): Long? = (row[key] as Number?)?.toLong()

    private fun text(row: Map<String, Any?>, key: String): String? = row[key]?.toString()

    private fun setting(key: String): String? = one("SELECT value FROM settings WHERE key = ?", key)?.let { text(it, "value") }

    private class Loan(
        val id: Long, val itemCode: String, val itemType: String, val pawnDate: LocalDate, val originalAmount: Long,
        val customerName: String, val address: String, val description: String, val currentAmount: Long,
        val currentRate: BigDecimal, val currentStartDate: LocalDate, val forfeitFromDate: LocalDate, val status: String,
        val doneDate: LocalDate?, val hasOpenJob: Boolean, val lostCase: Long?, val lostCaseStatus: String?,
        val specialRate: Boolean, val countNumber: Long?,
    ) {
        val reportedLost: Boolean get() = lostCaseStatus == "found" || lostCaseStatus == "proof"
        val lostCaseNumber: String? get() = lostCase?.let { Words.caseNumber(it) }
        val redeemedWithoutReceipt: Boolean get() = lostCaseStatus == "redeemed"
        val active: Boolean get() = status == "active"
    }

    private fun loan(row: Map<String, Any?>) = Loan(
        long(row, "id")!!, text(row, "item_code")!!, text(row, "item_type")!!, LocalDate.parse(text(row, "pawn_date")),
        long(row, "original_amount")!!, text(row, "customer_name")!!, text(row, "address")!!, text(row, "description")!!,
        long(row, "current_amount")!!, BigDecimal(text(row, "current_rate")), LocalDate.parse(text(row, "current_start_date")),
        LocalDate.parse(text(row, "forfeit_from_date")), text(row, "status")!!, text(row, "done_date")?.let { LocalDate.parse(it) },
        (long(row, "has_open_job") ?: 0L) != 0L, long(row, "lost_case"), text(row, "lost_case_status"),
        (long(row, "special_rate") ?: 0L) != 0L, long(row, "count_number"),
    )

    private fun loans(where: String, vararg args: Any?): List<Loan> =
        rows.query("$LOAN_SELECT WHERE $where ORDER BY loans.id", *args).map { loan(it) }

    private fun loanByItemCode(code: String): Loan? =
        one("SELECT id FROM loans WHERE item_code = ? COLLATE NOCASE", code.trim())?.let { loans("loans.id = ?", long(it, "id")).firstOrNull() }

    private fun yearLetter(year: Int): String? = one("SELECT letter FROM item_series WHERE year = ?", year)?.let { text(it, "letter") }

    /** W-21, w21 or w 21 → W-21; 21 → this year's letter and 21 (as the PC's _wanted_code). */
    private fun wantedCode(typed: String, year: Int): String {
        val raw = SPACES.replace(typed, "").uppercase()
        if (raw.isNotEmpty() && raw.all { it.isDigit() }) {
            val letter = yearLetter(year)
            return if (letter != null) "$letter-${raw.toInt()}" else raw
        }
        val match = CODE.matchEntire(raw) ?: return raw
        return "${match.groupValues[1]}-${match.groupValues[2].toInt()}"
    }

    // ------------------------------------------------------------ Look up (by item number, by the first line)

    /** A loan by its item number (21 alone: this year's letter), with today's total to redeem. */
    fun lookup(typed: String, today: LocalDate): JSONObject {
        val code = wantedCode(typed, today.year)
        val found = loanByItemCode(typed) ?: loanByItemCode(code)
            ?: return JSONObject().put("found", false).put("code", code)
        val withBoss = one("SELECT COUNT(*) AS n $JOBS WHERE w.loan_id = ? AND w.given_back_at IS NULL", found.id)!!
            .let { long(it, "n")!! > 0 }
        val quote = if (found.active) quoteRedeem(found, today) else null
        return facts(found, withBoss, quote, today).put("found", true)
    }

    /** The loans of a receipt's first line (the date and the amount; the date alone: every loan that day). */
    fun find(day: LocalDate, amount: Long?): JSONObject {
        val found = if (amount == null) loans("pawn_date = ?", day.toString())
            else loans("pawn_date = ? AND original_amount = ?", day.toString(), amount)
        val goLive = setting("go_live_date")?.let { LocalDate.parse(it) }
        val answer = JSONObject().put("date", Calc.formatDate(day))
            .put("amount", if (amount != null && amount != 0L) Calc.formatKs(amount) else "")
            .put("matches", if (found.isNotEmpty()) Words.matches(found.size, day, amount) else "")
            .put("problem", "").put("hint", "")
            .put("loans", JSONArray(found.map { line(it) }))
        if (found.isEmpty()) {
            when {
                goLive != null && day < goLive -> answer.put("problem", Words.beforeGoLive(Calc.formatDate(goLive)))
                amount == null -> answer.put("problem", Words.noMatchDay(Calc.formatDate(day))).put("hint", Words.NO_MATCH_DAY_CHECK)
                else -> answer.put("problem", Words.noMatch(Calc.formatDate(day), Calc.formatKs(amount)))
                    .put("hint", Words.NO_MATCH_CHECK)
            }
        }
        return answer
    }

    /** One loan found by its first line (its id from `find`). */
    fun loan(id: Long, today: LocalDate): JSONObject {
        val found = loans("loans.id = ?", id).firstOrNull() ?: return JSONObject().put("found", false).put("code", "")
        val quote = if (found.active) quoteRedeem(found, today) else null
        return facts(found, found.hasOpenJob, quote, today).put("found", true)
    }

    private fun quoteRedeem(loan: Loan, today: LocalDate) =
        Calc.quoteRedeem(loan.currentAmount, loan.currentRate, loan.currentStartDate, today)

    /** The status as one short tag: (its colour's key, its words). */
    private fun tag(loan: Loan, withBoss: Boolean): Pair<String, String> = when {
        loan.reportedLost -> "lost" to Words.TAG_REPORTED_LOST
        loan.status == "done" -> "done" to (if (loan.redeemedWithoutReceipt) Words.CHIP_DONE_NO_RECEIPT else Words.CHIP_DONE)
        loan.status == "forfeited" -> "forfeited" to Words.CHIP_FORFEITED
        loan.countNumber != null -> "counting" to Words.TAG_COUNTING
        withBoss -> "with_boss" to Words.CHIP_WITH_BOSS
        else -> "active" to Words.CHIP_ACTIVE
    }

    private fun line(loan: Loan): JSONObject {
        val (key, tag) = tag(loan, loan.hasOpenJob)
        return JSONObject().put("id", loan.id).put("code", loan.itemCode).put("type", Words.ITEM_TYPES[loan.itemType])
            .put("type_key", loan.itemType).put("name", loan.customerName).put("amount", Calc.formatKs(loan.originalAmount))
            .put("tag", tag).put("tag_key", key)
    }

    private fun facts(loan: Loan, withBoss: Boolean, quote: Calc.RedeemQuote?, today: LocalDate): JSONObject {
        val notes = mutableListOf<String>()
        if (withBoss) notes += Words.CHIP_WITH_BOSS
        loan.countNumber?.let { notes += Words.chipWaitingCount(it) }
        if (loan.reportedLost) notes += Words.chipReportedLost(loan.lostCaseNumber!!)
        if (loan.redeemedWithoutReceipt) notes += Words.CHIP_DONE_NO_RECEIPT
        val pastYear = loan.active && Calc.canForfeit(loan.forfeitFromDate, today)
        if (pastYear) notes += Words.PAST_YEAR_NEXT
        val (tagKey, tag) = tag(loan, withBoss)
        val extra = mutableListOf<String>()
        if (withBoss && tagKey != "with_boss") extra += Words.CHIP_WITH_BOSS
        loan.countNumber?.let { extra += Words.chipWaitingCount(it) }
        if (loan.reportedLost) extra += Words.lostCaseNote(loan.lostCaseNumber!!)
        if (pastYear) extra += Words.PAST_YEAR_NEXT
        val rate = Calc.formatRate(loan.currentRate)
        val facts = JSONObject()
            .put("id", loan.id).put("tag", tag).put("tag_key", tagKey).put("extra", JSONArray(extra))
            .put("type_key", loan.itemType).put("code", loan.itemCode).put("type", Words.ITEM_TYPES[loan.itemType])
            .put("name", loan.customerName).put("address", loan.address).put("description", loan.description)
            .put("pawn_date", Calc.formatDate(loan.pawnDate)).put("original", Calc.formatKs(loan.originalAmount))
            .put("amount", Calc.formatKs(loan.currentAmount)).put("rate", if (loan.specialRate) Words.chipSpecial(rate) else rate)
            .put("status", Words.STATUS_NAMES[loan.status]).put("active", loan.active).put("notes", JSONArray(notes))
            .put("forfeit", Calc.formatDate(Calc.forfeitDate(loan.forfeitFromDate)))
            .put("closed", loan.doneDate?.let { Calc.formatDate(it) } ?: "")
        if (quote != null) {
            facts.put("total", Calc.formatKs(quote.total)).put("interest", Calc.formatKs(quote.interest.collected))
                .put("months", Words.monthsText(quote.owed.months))
        }
        return facts
    }

    // ------------------------------------------------------------ Items to fetch

    private class Item(
        val id: Long, val code: String, val itemType: String, val description: String, val name: String,
        val address: String, val totalPaid: Long, val principalPaid: Long, val interest: Long, val businessDate: LocalDate,
        val cameOutAt: String, val doneAt: String?, val doneBy: String?, val state: String, val paidAt: String?,
        val cancelledAt: String?, val countNumber: Long?,
    ) {
        val done: Boolean get() = doneAt != null

        /** When it got to its state: sent to count, paid or cancelled. */
        val stateAt: String get() = when {
            state == "cancelled" && cancelledAt != null -> cancelledAt
            state == "paid" && paidAt != null -> paidAt
            else -> cameOutAt
        }
    }

    private fun item(row: Map<String, Any?>): Item {
        val total = long(row, "total_paid") ?: 0L
        val principal = long(row, "principal_paid") ?: 0L
        val interest = long(row, "interest_collected") ?: maxOf(0L, total - principal)
        return Item(long(row, "id")!!, text(row, "snap_item_code")!!, text(row, "snap_item_type")!!, text(row, "description")!!,
            text(row, "snap_customer_name")!!, text(row, "snap_address")!!, total, principal, interest,
            LocalDate.parse(text(row, "business_date")), text(row, "came_out_at")!!, text(row, "done_at"), text(row, "done_by"),
            text(row, "state")!!, text(row, "paid_at"), text(row, "cancelled_at"), long(row, "job_number"))
    }

    private fun fetchItems(today: LocalDate): List<Item> = rows.query(
        "$FETCH_SELECT WHERE f.business_date >= ? OR f.done_at IS NULL" +
            " ORDER BY CASE WHEN f.business_date < ? THEN 0 ELSE 1 END, f.id DESC", today.toString(), today.toString(),
    ).map { item(it) }

    private fun itemLine(item: Item): JSONObject = JSONObject().put("id", item.id).put("code", item.code)
        .put("type", Words.ITEM_TYPES[item.itemType]).put("type_key", item.itemType).put("state", item.state)

    /** The Items page: today's, and earlier ones not done yet first. */
    fun items(today: LocalDate): JSONObject {
        val latest = long(one("SELECT COALESCE(MAX(buzz), 0) AS n FROM fetch_items")!!, "n")!!
        return JSONObject().put("today", Words.todayHeader(today)).put("latest", latest).put("items", JSONArray(
            fetchItems(today).map { item ->
                itemLine(item).put("done", item.done).put("earlier", item.businessDate < today)
                    .put("day", Calc.formatDate(item.businessDate)).put("time", Words.clockTime(Words.stamp(item.stateAt)))
            }))
    }

    /** One item's details, or null: not in the list. */
    fun item(id: Long): JSONObject? {
        val found = rows.query("$FETCH_SELECT WHERE f.id = ?", id).firstOrNull()?.let { item(it) } ?: return null
        return itemLine(found).put("description", found.description).put("name", found.name).put("address", found.address)
            .put("paid", Calc.formatKs(found.totalPaid)).put("loan", Calc.formatKs(found.principalPaid))
            .put("interest", Calc.formatKs(found.interest)).put("came_out", Words.logTime(found.cameOutAt))
            .put("done", found.done).put("done_by", found.doneBy ?: "").put("done_at", found.doneAt?.let { Words.logTime(it) } ?: "")
            .put("count", found.countNumber ?: 0L).put("paid_at", found.paidAt?.let { Words.logTime(it) } ?: "")
            .put("cancelled_at", found.cancelledAt?.let { Words.logTime(it) } ?: "")
    }

    // ------------------------------------------------------------ Today

    /** The day's figures, as the PC's closing.figures: Total collected as Reports works it out. */
    private fun figures(day: LocalDate): Words.Figures {
        // A payment cancelled on the wrong loan (the PC's database version 19) is in no total (rules version 2)
        val kept = if (hasColumn("transactions", "cancelled_at")) " AND t.cancelled_at IS NULL" else ""
        val payments = rows.query(
            "SELECT t.type, t.total_paid FROM transactions t JOIN loans l ON l.id = t.loan_id" +
                " WHERE t.business_date = ? AND t.type IN ('redeem', 'renew', 'partial', 'add_money')$kept ORDER BY t.id",
            day.toString())
        val collected = payments.sumOf { long(it, "total_paid") ?: 0L }
        val itemsOut = payments.count { text(it, "type") == "redeem" }.toLong()
        val withBoss = long(one("SELECT COUNT(*) AS n $JOBS WHERE w.given_back_at IS NULL")!!, "n")!!
        val notDone = fetchItems(day).count { !it.done }.toLong()
        val openCounts = long(one("SELECT COUNT(*) AS n FROM count_jobs WHERE status = 'waiting'")!!, "n")!!
        return Words.Figures(collected, itemsOut, withBoss, notDone, openCounts)
    }

    private fun hasColumn(table: String, column: String): Boolean =
        rows.query("PRAGMA table_info(\"$table\")").any { it["name"] == column }

    private fun closingTime(): LocalTime = try {
        setting("closing_time")?.let { LocalTime.parse(it) } ?: DEFAULT_CLOSING
    } catch (bad: Exception) {
        DEFAULT_CLOSING
    }

    /** The Today page, read-only: today's figures, and the closing summary's state. */
    fun today(today: LocalDate): JSONObject {
        val now = figures(today)
        val at = Words.clockTime(today.atTime(closingTime()))
        val page = JSONObject().put("today", Words.todayHeader(today)).put("collected", Calc.formatKs(now.collected))
            .put("nothing", now.collected == 0L).put("items_out", now.itemsOut).put("with_boss", now.withBoss)
            .put("not_done", now.notDone).put("open_counts", now.openCounts).put("line", Words.closingLine(now))
            .put("warning", Words.closingWarning(now)).put("closing_time", at)
        val latest = one("SELECT * FROM closing_summaries WHERE business_date = ? ORDER BY id DESC LIMIT 1", today.toString())
        page.put("sent", latest != null).put("summary", Words.todaySummaryGoes(at)).put("changed", "").put("said", "")
        if (latest != null) {
            val made = Words.clockTime(Words.stamp(text(latest, "made_at")!!))
            page.put("summary", if (text(latest, "why") == "app_closing") Words.todaySummarySentEarly(made) else Words.todaySummarySent(made))
            val said = Words.Figures(long(latest, "collected")!!, long(latest, "items_out")!!, long(latest, "with_boss")!!,
                long(latest, "not_done")!!, long(latest, "open_counts")!!)
            if (said.collected != now.collected || said.itemsOut != now.itemsOut) {
                page.put("changed", Words.todayChanged(made)).put("said", Words.summarySaid(said))
            }
        }
        return page
    }

    companion object {
        // Spaces of any language (Android's regex has no (?U) flag: the same on the phone and the Mac)
        private val SPACES = Regex("[\\s\\p{Z}]+")
        private val CODE = Regex("([A-Z]+)-?(\\p{Nd}+)")
        private val DEFAULT_CLOSING: LocalTime = LocalTime.of(18, 0)

        // The PC's own SQL (pawnshop/repo.py: LOAN_FIELDS, _JOB_SELECT, _FETCH_SELECT)
        const val LOAN_SELECT = "SELECT loans.*," +
            " EXISTS (SELECT 1 FROM write_jobs w WHERE w.loan_id = loans.id AND w.given_back_at IS NULL) AS has_open_job," +
            " (SELECT c.id FROM lost_cases c WHERE c.loan_id = loans.id ORDER BY c.id DESC LIMIT 1) AS lost_case," +
            " (SELECT c.status FROM lost_cases c WHERE c.loan_id = loans.id ORDER BY c.id DESC LIMIT 1) AS lost_case_status," +
            " (SELECT c.job_number FROM count_jobs c WHERE c.loan_id = loans.id AND c.status = 'waiting') AS count_number" +
            " FROM loans"
        const val JOBS = "FROM write_jobs w JOIN transactions t ON t.id = w.transaction_id JOIN loans l ON l.id = w.loan_id"
        const val FETCH_SELECT = "SELECT f.id, f.business_date, f.came_out_at, f.done_at, f.done_by, f.state, f.paid_at," +
            " f.cancelled_at, COALESCE(t.loan_id, c.loan_id) AS loan_id, COALESCE(t.snap_item_code, c.item_code) AS snap_item_code," +
            " COALESCE(t.snap_item_type, c.item_type) AS snap_item_type," +
            " COALESCE(t.snap_customer_name, c.customer_name) AS snap_customer_name," +
            " COALESCE(t.snap_address, l.address) AS snap_address, COALESCE(t.total_paid, c.total) AS total_paid," +
            " COALESCE(t.principal_paid, l.current_amount) AS principal_paid, t.interest_collected, c.job_number," +
            " l.description" +
            " FROM fetch_items f LEFT JOIN transactions t ON t.id = f.transaction_id" +
            " LEFT JOIN count_jobs c ON c.id = f.count_job_id JOIN loans l ON l.id = COALESCE(t.loan_id, c.loan_id)"
    }
}
