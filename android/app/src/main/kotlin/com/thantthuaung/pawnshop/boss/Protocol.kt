// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.json.JSONObject
import java.time.LocalDateTime
import org.json.JSONArray
import java.security.MessageDigest
import java.util.Base64

/**
 * What the app and the laptop agree on (PHONE_APP_PLAN.md, "B1: what the laptop answers the
 * app"; pawnshop/phone/signin.py on the laptop). No phone needed: the tests on the Mac check it.
 */
object Protocol {
    fun b64u(bytes: ByteArray): String = Base64.getUrlEncoder().withoutPadding().encodeToString(bytes)

    fun unb64u(text: String): ByteArray = Base64.getUrlDecoder().decode(text)

    /** What the app signs when it is added: the one-time code. */
    fun addMessage(code: String): ByteArray = "boss-ok:add:$code".toByteArray()

    /** What the app signs to approve: that one request and its own challenge. */
    fun approveMessage(id: String, challenge: ByteArray): ByteArray = "boss-ok:approve:$id:".toByteArray() + challenge

    /** 0.3.0: what the key signs to send a copy of the records to a PC being restored (the PC's restore_message). */
    fun restoreMessage(code: String, fingerprint: String): ByteArray = "boss-ok:restore:$code:$fingerprint".toByteArray()

    /** The laptop key's pin: base64url SHA-256 of its SubjectPublicKeyInfo (Java's PublicKey.encoded). */
    fun pin(spki: ByteArray): String = b64u(MessageDigest.getInstance("SHA-256").digest(spki))

    /**
     * Where to look for the laptop when it is not where it was: every other address of the
     * phone's own /24 on the Wi-Fi (a shop router's network), nearest number first.
     */
    fun neighbours(own: String): List<String> {
        val parts = own.split(".").mapNotNull { it.toIntOrNull() }
        if (parts.size != 4 || parts.any { it !in 0..255 }) return emptyList()
        val base = parts.take(3).joinToString(".")
        return (1..254).filter { it != parts[3] }.sortedBy { kotlin.math.abs(it - parts[3]) }.map { "$base.$it" }
    }
}

/**
 * Admin's Add a phone QR code: `https://<page>:<port>/add/<code>#boss-ok&k=<pin>&a=<ip>,<ip>&p=<port>`; or
 * (0.3.0, `restore`) Admin → Backup → Restore from the boss's phone's: the same with /restore/.
 */
data class SetupLink(val code: String, val pin: String, val addresses: List<String>, val port: Int,
                     val restore: Boolean = false) {
    companion object {
        private val CODE = Regex("^[A-Za-z0-9_-]{8,64}$")
        private val PIN = Regex("^[A-Za-z0-9_-]{43}$")
        private val IP = Regex("^\\d{1,3}(\\.\\d{1,3}){3}$")

        /** None: not the shop's QR code (or a web page's only). */
        fun parse(text: String): SetupLink? {
            val page = text.trim().substringBefore('#')
            val parts = text.trim().substringAfter('#', "").split('&')
            if (parts.firstOrNull() != "boss-ok") return null
            val fields = parts.drop(1).mapNotNull { part ->
                part.split('=', limit = 2).takeIf { it.size == 2 }?.let { it[0] to it[1] }
            }.toMap()
            val restore = "/restore/" in page && "/add/" !in page
            val code = page.substringAfterLast(if (restore) "/restore/" else "/add/", "").takeIf { CODE.matches(it) } ?: return null
            val pin = fields["k"]?.takeIf { PIN.matches(it) } ?: return null
            val port = fields["p"]?.toIntOrNull()?.takeIf { it in 1..65535 } ?: return null
            val host = page.substringAfter("://").substringBefore('/').substringBeforeLast(':')
            val addresses = (fields["a"].orEmpty().split(',') + host).map { it.trim() }
                .filter { ip -> IP.matches(ip) && ip.split('.').all { it.toInt() in 0..255 } }.distinct()
            return SetupLink(code, pin, addresses, port, restore)
        }
    }
}

/**
 * A request waiting for the boss. `kind`: what sort of request, with no names or amounts
 * ("Turn on the special rate"), for the lock screen and Android's own boxes.
 */
data class Waiting(val id: String, val action: String, val computer: String, val seconds: Int, val challenge: ByteArray,
                   val kind: String = action.substringBefore(" · ")) {
    companion object {
        fun list(body: JSONObject): List<Waiting> {
            val items = body.optJSONArray("requests") ?: return emptyList()
            return (0 until items.length()).map { i ->
                val r = items.getJSONObject(i)
                val action = r.getString("action")
                Waiting(r.getString("id"), action, r.optString("computer"), r.optInt("seconds"),
                    Protocol.unb64u(r.getString("challenge")), r.optString("kind").ifEmpty { action.substringBefore(" · ") })
            }
        }
    }
}

/** One of the boss's recent OKs (from the laptop's change log). */
data class PastOk(val at: String, val status: String, val action: String, val phone: String, val how: String) {
    companion object {
        fun list(body: JSONObject): List<PastOk> {
            val items = body.optJSONArray("requests") ?: return emptyList()
            return (0 until items.length()).map { i ->
                val r = items.getJSONObject(i)
                PastOk(r.optString("at"), r.optString("status"), r.optString("action"), r.optString("phone"),
                    r.optString("how"))
            }
        }
    }
}

/**
 * One line of Items to fetch (0.2.0): only the item number and its type, never a name or
 * amount; and (0.2.1) its type's key, for the tag's colour, and when it came out; and (0.2.3)
 * its state: counting (sent to count), paid, or cancelled (put it back); none from an older PC
 * app (paid). `time`: when it got to that state.
 */
data class FetchLine(val id: Int, val code: String, val type: String, val done: Boolean = false,
                     val earlier: Boolean = false, val day: String = "", val typeKey: String = "", val time: String = "",
                     val state: String = "") {
    val cancelled: Boolean get() = state == CANCELLED

    companion object {
        const val COUNTING = "counting"
        const val PAID = "paid"
        const val CANCELLED = "cancelled"

        fun of(r: JSONObject) = FetchLine(r.getInt("id"), r.getString("code"), r.optString("type"),
            r.optBoolean("done"), r.optBoolean("earlier"), r.optString("day"), r.optString("type_key"), r.optString("time"),
            r.optString("state"))
    }
}

/** The Items page: today's date (as the PC writes it), the newest item's id, and the lines. */
data class FetchList(val today: String, val latest: Int, val lines: List<FetchLine>) {
    companion object {
        fun parse(body: JSONObject): FetchList {
            val items = body.optJSONArray("items")
            val lines = if (items == null) emptyList() else (0 until items.length()).map { FetchLine.of(items.getJSONObject(it)) }
            return FetchList(body.optString("today"), body.optInt("latest"), lines)
        }
    }
}

/**
 * Everything about one item to fetch, as the PC words it; 0.2.3: its state, and when (`cameOut`:
 * when it showed, sent to count for one that was; `count`: its count's number, or 0).
 */
data class FetchDetail(val id: Int, val code: String, val type: String, val description: String, val name: String,
                       val address: String, val paid: String, val loan: String, val interest: String,
                       val cameOut: String, val done: Boolean, val doneBy: String, val doneAt: String, val typeKey: String = "",
                       val state: String = "", val count: Int = 0, val paidAt: String = "", val cancelledAt: String = "") {
    val cancelled: Boolean get() = state == FetchLine.CANCELLED

    companion object {
        fun parse(r: JSONObject) = FetchDetail(r.getInt("id"), r.getString("code"), r.optString("type"),
            r.optString("description"), r.optString("name"), r.optString("address"), r.optString("paid"),
            r.optString("loan"), r.optString("interest"), r.optString("came_out"), r.optBoolean("done"),
            r.optString("done_by"), r.optString("done_at"), r.optString("type_key"), r.optString("state"), r.optInt("count"),
            r.optString("paid_at"), r.optString("cancelled_at"))
    }
}

/** What the buzz is told with each answer: the newest item, and the ones new since it asked (none from an older PC app). */
data class NewItems(val latest: Int, val new: List<FetchLine>) {
    companion object {
        fun parse(body: JSONObject): NewItems? {
            val items = body.optJSONObject("items") ?: return null
            val new = items.optJSONArray("new")
            return NewItems(items.optInt("latest"),
                if (new == null) emptyList() else (0 until new.length()).map { FetchLine.of(new.getJSONObject(it)) })
        }
    }
}

/**
 * A loan looked up (read-only), as the Counter shows it. 0.2.3: its id, its type's key, the
 * status as one tag (`tag`, `tagKey` for its colour) and what the tag leaves out (`extra`).
 */
data class Lookup(val found: Boolean, val code: String, val type: String = "", val name: String = "",
                  val address: String = "", val description: String = "", val pawnDate: String = "",
                  val original: String = "", val amount: String = "", val rate: String = "", val status: String = "",
                  val active: Boolean = false, val notes: List<String> = emptyList(), val forfeit: String = "",
                  val closed: String = "", val total: String = "", val interest: String = "", val months: String = "",
                  val id: Int = 0, val typeKey: String = "", val tag: String = "", val tagKey: String = "",
                  val extra: List<String> = emptyList()) {
    companion object {
        private fun words(r: JSONObject, key: String): List<String> {
            val list = r.optJSONArray(key) ?: return emptyList()
            return (0 until list.length()).map { list.getString(it) }
        }

        fun parse(r: JSONObject): Lookup = Lookup(r.optBoolean("found"), r.optString("code"), r.optString("type"),
            r.optString("name"), r.optString("address"), r.optString("description"), r.optString("pawn_date"),
            r.optString("original"), r.optString("amount"), r.optString("rate"), r.optString("status"),
            r.optBoolean("active"), words(r, "notes"), r.optString("forfeit"), r.optString("closed"), r.optString("total"),
            r.optString("interest"), r.optString("months"), r.optInt("id"), r.optString("type_key"),
            r.optString("tag").ifEmpty { r.optString("status") }, r.optString("tag_key"),
            if (r.has("extra")) words(r, "extra") else words(r, "notes"))
    }
}

/** One loan of a receipt's first line (0.2.3), short, as the Counter's Pick the customer. */
data class FoundLoan(val id: Int, val code: String, val type: String, val typeKey: String, val name: String,
                     val amount: String, val tag: String, val tagKey: String) {
    companion object {
        fun of(r: JSONObject) = FoundLoan(r.getInt("id"), r.getString("code"), r.optString("type"),
            r.optString("type_key"), r.optString("name"), r.optString("amount"), r.optString("tag"), r.optString("tag_key"))
    }
}

/** The loans of a first line: how many match, and if none, why ("No loan found for …") and what to check. */
data class Found(val matches: String, val loans: List<FoundLoan>, val problem: String = "", val hint: String = "") {
    companion object {
        fun parse(body: JSONObject): Found {
            val loans = body.optJSONArray("loans")
            return Found(body.optString("matches"),
                if (loans == null) emptyList() else (0 until loans.length()).map { FoundLoan.of(loans.getJSONObject(it)) },
                body.optString("problem"), body.optString("hint"))
        }
    }
}

/**
 * The closing summary (0.2.4), as the buzz is given it: none from an older PC app, or none
 * new. `line`: "Today: collected 4,250,000 Ks · 12 items out · 2 receipts still with you";
 * `warning` only if something is not done ("3 items to fetch not marked Done · 1 count still
 * open"); `time`: when it was made, as the PC writes it.
 */
data class Summary(val id: Long, val line: String, val warning: String, val time: String, val notes: List<Note> = emptyList(),
                   val expires: String = "") { // 27 Nov 2026: the next opening time ("2026-11-27 09:00:00")
    /** Until the next opening time: then its notification and the summary kept for Today go. */
    fun keptAt(now: LocalDateTime): Boolean = until() != null && now < until()!!

    fun until(): LocalDateTime? = runCatching { LocalDateTime.parse(expires, CopySync.STAMP) }.getOrNull()

    /** The summary as kept on the phone (its totals and lines: no customer's name), and back. */
    fun toJson(): String = JSONObject().put("id", id).put("line", line).put("warning", warning).put("time", time)
        .put("expires", expires).put("notes", JSONArray().apply {
            notes.forEach { put(JSONObject().put("text", it.text).put("warn", it.warn)) }
        }).toString()

    companion object {
        fun parse(body: JSONObject): Summary? = body.optJSONObject("summary")?.let { from(it) }

        private fun from(r: JSONObject): Summary =
            Summary(r.getLong("id"), r.optString("line"), r.optString("warning"), r.optString("time"), Note.list(r),
                    r.optString("expires"))

        fun fromJson(text: String): Summary? = if (text.isEmpty()) null else runCatching { from(JSONObject(text)) }.getOrNull()
    }
}

/**
 * The Today page (0.2.4), live and read-only: today's figures as the PC works them out (Total
 * collected is Reports' own), what is not done yet, and the closing summary: when it goes, when
 * it was sent, and if money came in after it, what it said.
 */
data class Today(val today: String, val collected: String, val nothing: Boolean, val itemsOut: Int, val withBoss: Int,
                 val notDone: Int, val openCounts: Int, val line: String, val warning: String, val closingTime: String,
                 val sent: Boolean, val summary: String, val changed: String, val said: String,
                 val notes: List<Note> = emptyList()) {
    companion object {
        fun parse(r: JSONObject) = Today(r.optString("today"), r.optString("collected"), r.optBoolean("nothing"),
            r.optInt("items_out"), r.optInt("with_boss"), r.optInt("not_done"), r.optInt("open_counts"),
            r.optString("line"), r.optString("warning"), r.optString("closing_time"), r.optBoolean("sent"),
            r.optString("summary"), r.optString("changed"), r.optString("said"), Note.list(r))
    }
}
