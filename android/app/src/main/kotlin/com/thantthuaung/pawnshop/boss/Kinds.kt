// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.content.Context
import org.json.JSONObject

/**
 * The two kinds of phone (Thant, 24 Nov 2026). Admin decides it; the phone only hears it from the
 * laptop (with every answer) and can't change it itself; the laptop holds it to it.
 *
 * - An approval phone (the boss's, his daughter's: phones that go out) approves, sees Items to
 *   fetch, Today and the closing summary, and keeps NO copy of the records: away from the laptop,
 *   its pages say they need the laptop. Its background connection runs only while the buzz is on.
 * - The shop's backup phone never leaves the shop: it keeps the live encrypted copy (Look up from
 *   it when the laptop is off) and can restore a PC. It approves nothing, presses no Done or Put
 *   back, and shows no money of the day (no Items, no Today). Its connection runs all day.
 */
object Kinds {
    const val APPROVAL = "approval"
    const val BACKUP = "backup"

    /** The kind an answer of the laptop names, or null (an older PC app doesn't say). */
    fun of(body: JSONObject?): String? = body?.optString("kind")?.takeIf { it == APPROVAL || it == BACKUP }

    /**
     * The laptop said this phone's kind. The first time, and whenever it changes: an approval phone
     * deletes any copy it has (and its saved ones). True if the kind changed (the pages are made again).
     */
    @Synchronized
    fun heard(context: Context, saved: Saved, kind: String?): Boolean {
        if (kind == null || (saved.kindHeard && kind == saved.kind)) return false
        val changed = kind != saved.kind
        saved.kind = kind
        saved.kindHeard = true
        if (kind == APPROVAL) { // an approval phone keeps no copy, and no restore code
            runCatching { Copies.forget(context) }
            RestoreCodes.forget(context)
        } else {
            saved.keptSummary = "" // the shop's backup phone gets no closing summary
        }
        return changed
    }

    /**
     * 26 Nov 2026: an approval phone keeps nothing. What its pages showed (the items, Today, a loan looked
     * up, the request waiting) is only ever in memory, never saved; it goes when Boss OK leaves the screen,
     * and after this long without an answer from the laptop while it is open. The buzz's item and request
     * notifications go after this long away too.
     */
    const val FORGET_AWAY_MS = 5 * 60_000L

    fun forgetDue(backup: Boolean, heardAtMs: Long, nowMs: Long): Boolean = !backup && nowMs - heardAtMs >= FORGET_AWAY_MS

    /** Whether the background connection runs: the backup phone always, an approval phone only while the buzz is on. */
    fun listens(saved: Saved): Boolean = listens(saved.isSetUp, saved.isBackup, saved.buzz, saved.kindHeard)

    /** (Until it has heard its kind, it asks the laptop, so it learns it.) */
    fun listens(setUp: Boolean, backup: Boolean, buzz: Boolean, kindHeard: Boolean): Boolean =
        setUp && (backup || buzz || !kindHeard)
}

/** A line under the closing summary and on the Today page (24 Nov 2026): the last USB backup, the backup phone. */
data class Note(val text: String, val warn: Boolean) {
    companion object {
        fun list(r: JSONObject?): List<Note> {
            val list = r?.optJSONArray("notes") ?: return emptyList()
            return (0 until list.length()).mapNotNull { i ->
                list.optJSONObject(i)?.let { Note(it.optString("text"), it.optBoolean("warn")) }?.takeIf { it.text.isNotEmpty() }
            }
        }
    }
}
