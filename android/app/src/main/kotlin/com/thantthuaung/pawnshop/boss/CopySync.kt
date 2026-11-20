// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.json.JSONObject
import java.io.ByteArrayInputStream
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.LocalTime
import java.time.format.DateTimeFormatter

/** What the phone remembers about its copy, besides the copy itself (Saved keeps it). */
interface CopyMarks {
    var contactAt: String // the last time the laptop answered ("" never)
    var caughtUpAt: String // the last time the copy was known to have the PC's newest ("copy from 2:14 PM")
    var checkedAt: String // the last full check, and whether it agreed
    var checkOk: Boolean
    var checkedApp: Long // Boss OK's version at the last full check
    var checkedPc: String // the PC app's build at the last full check
    var deletedOn: String // the day the copy deleted itself (90 days away), until the PC is told
}

/** What the copy asks the laptop (API 5; the phone link's /app/copy/…). */
interface CopyLink {
    fun changes(after: Long, generation: String, limit: Int): JSONObject
    fun full(reason: String, had: CopyStore.State?, newest: String): ByteArray
    fun fingerprint(change: Long, mine: String): JSONObject
    fun deleted(on: String, reason: String)
}

/**
 * Boss OK 0.3.0: keeping the phone's copy up to date with the laptop (spec 6.12).
 *
 * - The laptop answers the buzz's wait the moment a change is saved; the copy then asks for the
 *   changes after its number until it has the newest (a quick check each time it gets there).
 *   A first copy, another generation (the PC was upgraded or restored), too far behind, or a
 *   check that doesn't agree: a fresh full copy (the old one kept as "Copy before the refresh").
 * - The full check (the fingerprint against the PC's): after every app update (Boss OK's or the
 *   PC's), and every night at closing time; if the phone isn't on the shop Wi-Fi then, the next
 *   time it connects. Once it agrees at night, that night's copy is saved (the newest 7 kept).
 * - 90 days without reaching the laptop: the copy deletes itself (a warning from 7 days before);
 *   the PC is told the next time it connects (History).
 */
class CopySync(private val store: CopyStore, private val link: CopyLink, private val marks: CopyMarks,
               private val appVersion: Long, private val now: () -> LocalDateTime = LocalDateTime::now) {
    enum class Outcome { UP_TO_DATE, UPDATED, MORE_TO_COME, FRESH_COPY }

    private fun stamp(at: LocalDateTime = now()) = at.format(STAMP)

    /** The laptop answered (the buzz's wait): its newest change number and generation. */
    fun contact() {
        marks.contactAt = stamp()
        if (marks.deletedOn.isNotEmpty()) {
            link.deleted(marks.deletedOn, DELETED_REASON)
            marks.deletedOn = ""
        }
    }

    /** Up to date with the laptop's newest (`latest`, `generation`: what its wait said; null: ask). */
    fun catchUp(latest: Long? = null, generation: String? = null): Outcome {
        val state = store.state() ?: return fresh(FIRST)
        if (generation != null && generation != state.generation) return fresh(GENERATION)
        if (latest != null && latest == state.change) {
            // Nothing new on the PC: the copy is still complete now (a quiet hour doesn't make it look old)
            marks.caughtUpAt = stamp()
            return Outcome.UP_TO_DATE
        }
        repeat(ROUNDS) {
            val now = store.state()!!
            val answer = link.changes(now.change, now.generation, CopyLinkBatch)
            when (store.apply(answer)) {
                CopyStore.Applied.FULL_NEEDED -> return fresh(if (answer.optString("generation") != now.generation) GENERATION else BEHIND)
                CopyStore.Applied.CHECK_FAILED -> return fresh(CHECK)
                CopyStore.Applied.CAUGHT_UP -> {
                    marks.caughtUpAt = stamp()
                    return Outcome.UPDATED
                }
                CopyStore.Applied.GAP, CopyStore.Applied.APPLIED -> Unit // ask again from the number it has
            }
        }
        return Outcome.MORE_TO_COME
    }

    /** A fresh full copy, built apart and checked before it takes the old one's place (kept as "Copy before the refresh"). */
    fun fresh(reason: String): Outcome {
        val had = store.state()
        val body = link.full(reason, had, if (had != null) store.newest() else "")
        store.build(ByteArrayInputStream(body), stamp())
        marks.caughtUpAt = stamp()
        return Outcome.FRESH_COPY
    }

    /** The closing time from the copy (Admin's setting; 6:00 PM until set). */
    private fun closingTime(): LocalTime = store.read { db ->
        db.query("SELECT value FROM settings WHERE key = 'closing_time'").firstOrNull()?.get("value")?.toString()
    }?.let { runCatching { LocalTime.parse(it) }.getOrNull() } ?: LocalTime.of(18, 0)

    /** The last closing time that has passed: today's from closing time on, else yesterday's. */
    fun lastClosing(): LocalDateTime {
        val at = now()
        val today = at.toLocalDate().atTime(closingTime())
        return if (at >= today) today else today.minusDays(1)
    }

    /** A full check is due: Boss OK or the PC app was updated since the last one, or none since the last closing time. */
    fun checkDue(pcBuild: String?): Boolean {
        if (!store.has()) return false
        if (marks.checkedApp != appVersion) return true
        if (!pcBuild.isNullOrEmpty() && marks.checkedPc != pcBuild) return true
        return marks.checkedAt < stamp(lastClosing())
    }

    /**
     * The full check: this copy's fingerprint against the PC's, at the same change number. True:
     * they agree (and, at night, tonight's copy is saved). False: they didn't: a fresh full copy
     * was taken (History has it). Null: the PC is at another number: catch up, then again.
     */
    fun check(pcBuild: String?): Boolean? {
        val state = store.state() ?: return null
        val (mark, _) = store.fingerprint()
        val answer = link.fingerprint(state.change, mark)
        val agree = answer.opt("agree")
        if (agree != true && agree != false) return null
        if (agree == false) fresh(CHECK)
        marks.checkedAt = stamp()
        marks.checkOk = agree == true
        marks.checkedApp = appVersion
        if (!pcBuild.isNullOrEmpty()) marks.checkedPc = pcBuild
        if (agree == true) {
            val closing = lastClosing()
            if (now() >= closing) store.saveNightly(closing.toLocalDate(), stamp())
        }
        return agree == true
    }

    /** The day the copy deletes itself if the phone doesn't reach the laptop before (null: no copy). */
    fun deletesOn(): LocalDate? {
        if (!store.has() || marks.contactAt.isEmpty()) return null
        return LocalDateTime.parse(marks.contactAt, STAMP).toLocalDate().plusDays(KEEP_DAYS)
    }

    /** From this day the phone warns: "This copy will be deleted on <date> unless this phone connects to the shop's laptop." */
    fun warnsFrom(): LocalDate? = deletesOn()?.minusDays(WARN_DAYS)

    /** 90 days without reaching the laptop: the copy and every saved one go (the PC is told when it next connects). */
    fun expireIfDue(): Boolean {
        val on = deletesOn() ?: return false
        if (now().toLocalDate() < on) return false
        store.deleteAll()
        marks.deletedOn = now().toLocalDate().toString()
        return true
    }

    companion object {
        val STAMP: DateTimeFormatter = DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss")
        const val CopyLinkBatch = 500
        const val ROUNDS = 40 // batches in one go (20,000 changes): more after the next answer
        const val KEEP_DAYS = 90L
        const val WARN_DAYS = 7L
        const val DELETED_REASON = "90 days"
        const val FIRST = "first"
        const val GENERATION = "generation"
        const val BEHIND = "behind"
        const val CHECK = "check"
    }
}
