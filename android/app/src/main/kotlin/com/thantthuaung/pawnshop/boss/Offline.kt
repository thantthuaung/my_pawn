// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.json.JSONObject
import java.time.Duration
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime

/**
 * Boss OK 0.3.0, stage 4: the phone's pages from its copy while the laptop isn't connected, and
 * how fresh the copy is (every page says it). No screens here: MainActivity words and draws it.
 *
 * - Fresh: "Up to date" only while connected, with the PC's newest change number and the last
 *   check agreed; "Updating…" while catching up; "Laptop not connected · copy from 2:14 PM"
 *   otherwise, amber if the copy is older than 15 minutes between the shop's opening and closing
 *   times (Admin; in the copy), grey outside them.
 * - Totals offline are the phone's own, worked out for the phone's date ("Totals for Fri 20 Nov").
 *   They are left out: if the copy's rules are newer than this Boss OK's ("Update Boss OK to see
 *   totals offline"), or if the phone's date looks wrong (before the laptop's last known time).
 *   Finding a loan and its details still work.
 */
class Offline(private val store: CopyStore, private val now: () -> LocalDateTime = LocalDateTime::now) {
    enum class Kind { UP_TO_DATE, UPDATING, NOT_CONNECTED, NO_COPY, LOOKING }

    /** How fresh the copy is: `copyFrom` (when it last had the PC's newest), `amber` (old while the shop is open). */
    data class Freshness(val kind: Kind, val copyFrom: LocalDateTime? = null, val amber: Boolean = false)

    enum class Blocked { RULES, DATE }

    private fun setting(key: String): String? = store.read { db ->
        db.query("SELECT value FROM settings WHERE key = ?", key).firstOrNull()?.get("value")?.toString()
    }

    private fun time(key: String, otherwise: LocalTime): LocalTime =
        setting(key)?.let { runCatching { LocalTime.parse(it) }.getOrNull() } ?: otherwise

    fun openingTime(): LocalTime = time("opening_time", LocalTime.of(9, 0))

    fun closingTime(): LocalTime = time("closing_time", LocalTime.of(18, 0))

    private fun stamp(text: String): LocalDateTime? =
        text.takeIf { it.isNotEmpty() }?.let { runCatching { LocalDateTime.parse(it, CopySync.STAMP) }.getOrNull() }

    /**
     * `connected`: the laptop answers (true), doesn't (false), not known yet (null). `pcLatest`: the
     * PC's newest change number as last heard (-1: not known); `checkOk`: the last full check agreed;
     * `caughtUpAt`: when the copy last had the PC's newest (the phone's clock). `heardAt`: when the
     * background connection last heard the PC's newest number: it hears it at least every 25
     * seconds while connected, so an older one may be out of date (the PC may have more now, from
     * while the phone was away): "Updating…" until it hears it again.
     */
    fun freshness(connected: Boolean?, pcLatest: Long, checkOk: Boolean, caughtUpAt: String, heardAt: String): Freshness {
        val state = store.state()
        val from = stamp(caughtUpAt) ?: state?.builtAt?.let(::stamp)
        val heard = stamp(heardAt)?.let { Duration.between(it, now()).seconds in -HEARD_SECONDS..HEARD_SECONDS } == true
        return when (connected) {
            true -> if (state != null && heard && pcLatest >= 0 && state.change >= pcLatest && checkOk) Freshness(Kind.UP_TO_DATE, from)
                else Freshness(Kind.UPDATING, from)
            null -> Freshness(Kind.LOOKING, from)
            false -> if (state == null) Freshness(Kind.NO_COPY) else Freshness(Kind.NOT_CONNECTED, from, amber(from))
        }
    }

    /** Older than 15 minutes, between today's opening and closing times. */
    private fun amber(from: LocalDateTime?): Boolean {
        val at = now()
        if (from == null) return true
        val open = at.toLocalTime() >= openingTime() && at.toLocalTime() < closingTime()
        return open && Duration.between(from, at).toMinutes() >= OLD_MINUTES
    }

    /** Why the phone's own totals can't be shown, or null. `pcRules`, `pcClock`: as the laptop last said. */
    fun totalsBlocked(pcRules: Int, pcClock: String): Blocked? {
        val rules = maxOf(pcRules, store.state()?.rules ?: 0)
        if (rules > Calc.RULES_VERSION) return Blocked.RULES
        val known = lastKnownTime(pcClock) ?: return null
        return if (now() < known.minusMinutes(CLOCK_SLACK_MINUTES)) Blocked.DATE else null
    }

    /**
     * The laptop's last known time: its own clock when it last answered. (Not the newest time on the
     * records: the sample data stamps the day's made-up payments later in the day than "now".)
     */
    fun lastKnownTime(pcClock: String): LocalDateTime? =
        pcClock.takeIf { it.isNotEmpty() }?.let { runCatching { LocalDateTime.parse(it, CopySync.STAMP) }.getOrNull() }

    /** The day the phone's totals are for: its own date. */
    fun today(): LocalDate = now().toLocalDate()

    private fun <T> answer(block: (Answers) -> T): T? = store.read { block(Answers(it)) }

    /** A loan's facts without the phone's own totals (today's total to redeem, its interest and months). */
    private fun withoutTotals(facts: JSONObject): JSONObject = facts.apply {
        remove("total"); remove("interest"); remove("months")
    }

    fun lookup(typed: String, blocked: Blocked?): JSONObject? =
        answer { it.lookup(typed, today()) }?.let { if (blocked != null) withoutTotals(it) else it }

    fun find(day: LocalDate, amount: Long?): JSONObject? = answer { it.find(day, amount) }

    fun loan(id: Long, blocked: Blocked?): JSONObject? =
        answer { it.loan(id, today()) }?.let { if (blocked != null) withoutTotals(it) else it }

    fun items(): JSONObject? = answer { it.items(today()) }

    fun item(id: Long): JSONObject? = answer { it.item(id) }

    /** The Today page from the copy; with totals blocked, without its figures (`blocked`: true). */
    fun todayPage(blocked: Blocked?): JSONObject? = answer { it.today(today()) }?.let { page ->
        if (blocked == null) page else page.put("blocked", true).put("collected", "").put("line", "")
    }

    companion object {
        const val OLD_MINUTES = 15L
        const val CLOCK_SLACK_MINUTES = 5L // the phone's clock may be a little behind the PC's
        const val HEARD_SECONDS = 45L // the laptop answers the background connection at least every 25 seconds
    }
}
