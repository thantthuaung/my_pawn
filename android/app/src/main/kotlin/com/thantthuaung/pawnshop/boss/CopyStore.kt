// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.json.JSONArray
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.InputStream
import java.io.OutputStream
import java.nio.ByteBuffer
import java.security.MessageDigest
import java.security.SecureRandom
import java.time.LocalDate
import java.util.zip.GZIPInputStream
import java.util.zip.GZIPOutputStream
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/** A database the copy is kept in: SQLCipher on the phone (CopyCrypto.kt), plain SQLite on the Mac in the tests. */
interface CopyDb : Rows {
    /** A statement that changes something. */
    fun exec(sql: String, vararg args: Any?)

    /** Each row's values in order (rowid first, for the fingerprint): Long, String, Double, ByteArray or null. */
    fun values(sql: String, vararg args: Any?): List<List<Any?>>

    /** All of `block` or none of it. */
    fun <T> inTransaction(block: () -> T): T

    fun close()
}

/** What keeps a saved copy unreadable but to Boss OK on this phone: AES-GCM with the copy's own key (CopyCrypto.kt). */
interface Sealer {
    fun seal(plain: ByteArray): ByteArray
    fun open(sealed: ByteArray): ByteArray
}

/** AES-256-GCM in memory with a 32-byte key (a random 12-byte nonce before each sealed file). */
class SoftSealer(key: ByteArray) : Sealer {
    private val key = SecretKeySpec(key.copyOf(), "AES")
    private val random = SecureRandom()

    override fun seal(plain: ByteArray): ByteArray {
        val nonce = ByteArray(12).also { random.nextBytes(it) }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, key, GCMParameterSpec(128, nonce)) }
        return nonce + cipher.doFinal(plain)
    }

    override fun open(sealed: ByteArray): ByteArray {
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
            .apply { init(Cipher.DECRYPT_MODE, key, GCMParameterSpec(128, sealed, 0, 12)) }
        return cipher.doFinal(sealed, 12, sealed.size - 12)
    }
}

class CopyError(message: String) : Exception(message)

/**
 * The fingerprint of a copy: SHA-256 over every row, tables by name, rows by rowid, in the
 * PC's own encoding (pawnshop/live_copy.py): equal fingerprints at the same change number mean
 * equal records.
 */
object Fingerprint {
    private fun lengthOf(n: Int) = ByteBuffer.allocate(4).putInt(n).array()

    private fun value(value: Any?): ByteArray = when (value) {
        null -> "n".toByteArray()
        is Long, is Int -> "i$value;".toByteArray()
        is Boolean -> "i${if (value) 1 else 0};".toByteArray()
        is Double -> "r".toByteArray() + ByteBuffer.allocate(8).putLong(java.lang.Double.doubleToRawLongBits(value)).array()
        is String -> value.toByteArray(Charsets.UTF_8).let { "s".toByteArray() + lengthOf(it.size) + it }
        is ByteArray -> "b".toByteArray() + lengthOf(value.size) + value
        else -> throw CopyError("a value of type ${value.javaClass.simpleName} can't be copied")
    }

    /** One row (its rowid first) as the fingerprint reads it. */
    fun rowBytes(table: String, row: List<Any?>): ByteArray {
        val name = table.toByteArray(Charsets.UTF_8)
        val out = ByteArrayOutputStream()
        out.write("t".toByteArray()); out.write(lengthOf(name.size)); out.write(name)
        row.forEach { out.write(value(it)) }
        out.write(".".toByteArray())
        return out.toByteArray()
    }

    /** (SHA-256 hex, how many rows). */
    fun of(db: CopyDb, tables: List<String>): Pair<String, Long> {
        val digest = MessageDigest.getInstance("SHA-256")
        var count = 0L
        for (table in tables.sorted()) {
            for (row in db.values("SELECT rowid, * FROM \"$table\" ORDER BY rowid")) {
                digest.update(rowBytes(table, row))
                count++
            }
        }
        return digest.digest().joinToString("") { "%02x".format(it) } to count
    }
}

/**
 * Boss OK 0.3.0: this phone's read-only copy of the shop's records (spec 6.12), kept in its own
 * encrypted database, and the copies saved besides it (the last 7 nightly ones, one a day, and
 * one "Copy before the refresh"), sealed with the copy's key.
 *
 * - A fresh full copy is built in a separate file, checked (every row there, its fingerprint,
 *   SQLite's integrity check) and only then swapped in for the old one, which is kept as the
 *   "Copy before the refresh": a copy cut short or changed on the way is never used.
 * - Changes are applied all together or not at all, each row replaced by its id (never a second
 *   one); a change the copy has already is skipped, so the same changes twice change nothing; a
 *   number missing on the way is refused (the phone asks again from the one it has).
 * - Nothing here ever changes the shop's records: the PC is the only place they change.
 */
class CopyStore(private val folder: File, private val open: (File) -> CopyDb, private val sealer: Sealer) {
    private val current = File(folder, "copy.db")
    private val building = File(folder, "copy-new.db")
    private val savedFolder = File(folder, "saved")
    private var db: CopyDb? = null

    data class Table(val name: String, val columns: List<String>)

    data class State(val generation: String, val change: Long, val schema: Long, val tables: List<Table>,
                     val builtAt: String, val newest: String, val note: String, val rules: Int = 0)

    enum class Applied { APPLIED, CAUGHT_UP, FULL_NEEDED, GAP, CHECK_FAILED }

    /** A copy kept besides the live one: a nightly one, or the one from before the last refresh. */
    data class SavedCopy(val name: String, val kind: String, val day: String, val madeAt: String, val change: Long,
                         val generation: String, val newest: String, val rows: Long, val fingerprint: String)

    // ------------------------------------------------------------ the live copy

    @Synchronized
    fun has(): Boolean = current.exists() && state() != null

    private fun live(): CopyDb? {
        if (db == null && current.exists()) db = open(current)
        return db
    }

    @Synchronized
    fun state(): State? {
        val copy = live() ?: return null
        val meta = runCatching { copy.query("SELECT key, value FROM _copy").associate { it["key"] as String to it["value"] as String? } }
            .getOrNull() ?: return null
        val tables = JSONArray(meta["tables"] ?: return null).let { list ->
            (0 until list.length()).map { i ->
                val t = list.getJSONObject(i)
                Table(t.getString("name"), t.getJSONArray("columns").let { c -> (0 until c.length()).map { c.getString(it) } })
            }
        }
        return State(meta["generation"].orEmpty(), meta["change"]?.toLong() ?: 0L, meta["schema"]?.toLong() ?: 0L, tables,
            meta["built_at"].orEmpty(), meta["newest"].orEmpty(), meta["note"].orEmpty(), meta["rules"]?.toIntOrNull() ?: 0)
    }

    /** Reading the copy (Answers: the phone's pages while the laptop isn't connected). */
    @Synchronized
    fun <T> read(block: (CopyDb) -> T): T? = live()?.let(block)

    @Synchronized
    fun fingerprint(): Pair<String, Long> {
        val state = state() ?: throw CopyError("no copy")
        return Fingerprint.of(live()!!, state.tables.map { it.name })
    }

    @Synchronized
    fun counts(): Map<String, Long> {
        val state = state() ?: return emptyMap()
        return state.tables.associate { t -> t.name to ((live()!!.query("SELECT COUNT(*) AS n FROM \"${t.name}\"").first()["n"] as Number).toLong()) }
    }

    /** The newest time on the records (as the PC's live_copy.newest): how new this copy is. */
    @Synchronized
    fun newest(): String = live()?.let { newestIn(it, state()?.tables ?: emptyList()) } ?: ""

    // ------------------------------------------------------------ a fresh full copy

    /**
     * Builds a fresh full copy from the PC's answer (gzip JSON lines: the header, every row, the
     * end line) in a separate file, checks it, and only then swaps it in. The old copy, if any,
     * is kept first as the "Copy before the refresh" (unless the one kept already is newer).
     * Throws CopyError (or an IOException) if it is cut short or doesn't add up: the old copy
     * is then still the one in use, untouched.
     */
    fun build(input: InputStream, now: String): State {
        folder.mkdirs()
        delete(building)
        val fresh = open(building)
        val header: JSONObject
        try {
            val lines = GZIPInputStream(input).bufferedReader(Charsets.UTF_8)
            header = JSONObject(lines.readLine() ?: throw CopyError("the copy is empty"))
            if (header.optInt("format") != FORMAT) throw CopyError("a copy of format ${header.optInt("format")}, not $FORMAT")
            val tables = header.getJSONArray("tables").let { list ->
                (0 until list.length()).map { i ->
                    val t = list.getJSONObject(i)
                    Table(t.getString("name"), t.getJSONArray("columns").let { c -> (0 until c.length()).map { c.getString(it) } })
                }
            }
            tables.forEach { t -> fresh.exec("CREATE TABLE \"${t.name}\" (${t.columns.joinToString(", ") { quote(it) }})") }
            val byName = tables.associateBy { it.name }
            var end: JSONObject? = null
            fresh.inTransaction {
                while (true) {
                    val line = lines.readLine() ?: break
                    if (line.isEmpty()) continue
                    if (line.startsWith("{")) { end = JSONObject(line); break }
                    val row = JSONArray(line)
                    val table = byName[row.getString(0)] ?: throw CopyError("a row of a table not in the copy")
                    put(fresh, table, row.getLong(1), (2 until row.length()).map { plain(row.get(it)) })
                }
            }
            val last = end ?: throw CopyError("the copy has no end: it was cut short")
            if (!last.optBoolean("end")) throw CopyError("the copy has no end: it was cut short")
            val (mark, rows) = Fingerprint.of(fresh, tables.map { it.name })
            if (rows != last.getLong("rows") || mark != last.getString("fingerprint")) {
                throw CopyError("the copy's rows don't add up to its fingerprint")
            }
            val check = fresh.query("PRAGMA integrity_check").firstOrNull()?.values?.firstOrNull()
            if (check != "ok") throw CopyError("the copy is damaged: $check")
            fresh.exec("CREATE TABLE _copy (key TEXT PRIMARY KEY, value TEXT)")
            val meta = mapOf(
                "generation" to header.optString("generation"), "change" to header.getLong("change").toString(),
                "schema" to header.optLong("schema").toString(), "built_at" to now, "newest" to header.optString("newest"),
                "note" to header.optString("note"), "rules" to header.optInt("rules").toString(),
                "tables" to JSONArray(tables.map { JSONObject().put("name", it.name).put("columns", JSONArray(it.columns)) }).toString(),
            )
            meta.forEach { (key, value) -> fresh.exec("INSERT INTO _copy (key, value) VALUES (?, ?)", key, value) }
        } catch (error: Throwable) {
            fresh.close()
            delete(building)
            throw error
        }
        fresh.close()
        synchronized(this) {
            if (has()) keepBeforeRefresh(now)
            db?.close()
            db = null
            delete(current)
            if (!building.renameTo(current)) throw CopyError("the fresh copy could not take the old one's place")
            delete(building)
        }
        return state() ?: throw CopyError("the fresh copy can't be read")
    }

    // ------------------------------------------------------------ the changes after it

    /**
     * One of the PC's answers to "the changes after my number": all of it or none of it.
     * FULL_NEEDED: take a fresh full copy (the PC says so, or another generation). GAP: a number
     * is missing (nothing applied: ask again). CHECK_FAILED: applied, but the quick check (each
     * table's row count) doesn't agree with the PC's: take a fresh full copy. CAUGHT_UP: it has
     * the PC's newest now.
     */
    @Synchronized
    fun apply(answer: JSONObject): Applied {
        val state = state() ?: return Applied.FULL_NEEDED
        if (answer.optBoolean("full") || answer.optString("generation") != state.generation) return Applied.FULL_NEEDED
        val list = answer.getJSONArray("changes")
        val fresh = (0 until list.length()).map { list.getJSONArray(it) }.filter { it.getLong(0) > state.change }
        var expected = state.change
        for (change in fresh) {
            if (change.getLong(0) != expected + 1) return Applied.GAP
            expected = change.getLong(0)
        }
        val tables = state.tables.associateBy { it.name }
        val copy = live()!!
        if (fresh.isNotEmpty()) {
            copy.inTransaction {
                for (change in fresh) {
                    val table = tables[change.getString(1)] ?: throw CopyError("a change to a table not in the copy")
                    val values = change.opt(3)
                    if (values == null || values == JSONObject.NULL) {
                        copy.exec("DELETE FROM \"${table.name}\" WHERE rowid = ?", change.getLong(2))
                    } else {
                        val row = values as JSONArray
                        put(copy, table, change.getLong(2), (0 until row.length()).map { plain(row.get(it)) })
                    }
                }
                copy.exec("UPDATE _copy SET value = ? WHERE key = 'change'", expected.toString())
            }
        }
        if (answer.optLong("to") != answer.optLong("latest")) return Applied.APPLIED
        val check = answer.optJSONObject("check")
        if (check != null) {
            val mine = counts()
            if (check.keys().asSequence().any { (check.getLong(it)) != mine[it] } || mine.keys.any { !check.has(it) }) {
                return Applied.CHECK_FAILED
            }
        }
        return Applied.CAUGHT_UP
    }

    /** The note the PC sent with the last fresh copy (it had newer records than this PC), shown once read. */
    @Synchronized
    fun clearNote() {
        live()?.exec("UPDATE _copy SET value = '' WHERE key = 'note'")
    }

    // ------------------------------------------------------------ copies saved besides it

    /** The copy as a fresh full copy is written (gzip JSON lines), to keep or to send back to a PC: its fingerprint and rows. */
    @Synchronized
    fun export(out: OutputStream): Pair<String, Long> {
        val state = state() ?: throw CopyError("no copy")
        val copy = live()!!
        val (mark, rows) = Fingerprint.of(copy, state.tables.map { it.name })
        GZIPOutputStream(out).bufferedWriter(Charsets.UTF_8).use { w ->
            val header = JSONObject().put("format", FORMAT).put("generation", state.generation).put("schema", state.schema)
                .put("change", state.change).put("newest", newestIn(copy, state.tables)).put("note", "").put("rules", state.rules)
                .put("tables", JSONArray(state.tables.map { JSONObject().put("name", it.name).put("columns", JSONArray(it.columns)) }))
            w.write(header.toString()); w.write("\n")
            for (table in state.tables.sortedBy { it.name }) {
                for (row in copy.values("SELECT rowid, * FROM \"${table.name}\" ORDER BY rowid")) {
                    w.write(JSONArray(listOf(table.name) + row.map { it ?: JSONObject.NULL }).toString()); w.write("\n")
                }
            }
            w.write(JSONObject().put("end", true).put("rows", rows).put("fingerprint", mark).toString()); w.write("\n")
        }
        return mark to rows
    }

    private fun save(name: String, kind: String, day: String, now: String) {
        val state = state() ?: return
        savedFolder.mkdirs()
        val body = ByteArrayOutputStream().also { export(it) }.toByteArray()
        val (mark, rows) = fingerprint()
        val info = JSONObject().put("kind", kind).put("day", day).put("made_at", now).put("change", state.change)
            .put("generation", state.generation).put("newest", newest()).put("rows", rows).put("fingerprint", mark)
        write(File(savedFolder, "$name.copy"), sealer.seal(body))
        write(File(savedFolder, "$name.json"), info.toString().toByteArray())
    }

    private fun write(file: File, data: ByteArray) {
        val part = File(file.parentFile, file.name + ".part")
        part.writeBytes(data)
        if (!part.renameTo(file)) throw CopyError("a saved copy could not be written")
    }

    private fun keepBeforeRefresh(now: String) {
        val kept = saved().firstOrNull { it.kind == BEFORE_REFRESH }
        if (kept != null && kept.newest > newest()) return // the one kept already is newer: never lose the newest
        save(BEFORE_REFRESH, BEFORE_REFRESH, now.substring(0, 10), now)
    }

    /** Tonight's copy (one a day), the newest 7 kept. */
    @Synchronized
    fun saveNightly(day: LocalDate, now: String, keep: Int = NIGHTLY_KEPT) {
        if (!has()) return
        val name = "nightly-$day"
        if (!File(savedFolder, "$name.copy").exists()) save(name, NIGHTLY, day.toString(), now)
        saved().filter { it.kind == NIGHTLY }.sortedByDescending { it.day }.drop(keep).forEach { forget(it.name) }
    }

    /** The copies kept besides the live one, newest first. */
    @Synchronized
    fun saved(): List<SavedCopy> = (savedFolder.listFiles { f -> f.name.endsWith(".json") } ?: emptyArray()).mapNotNull { file ->
        runCatching {
            val info = JSONObject(file.readText())
            SavedCopy(file.name.removeSuffix(".json"), info.getString("kind"), info.getString("day"), info.getString("made_at"),
                info.getLong("change"), info.getString("generation"), info.getString("newest"), info.getLong("rows"),
                info.getString("fingerprint"))
        }.getOrNull()
    }.sortedByDescending { it.madeAt }

    /** A saved copy as a fresh full copy (gzip JSON lines), for a restore. */
    @Synchronized
    fun openSaved(name: String): ByteArray = sealer.open(File(savedFolder, "$name.copy").readBytes())

    private fun forget(name: String) {
        File(savedFolder, "$name.copy").delete()
        File(savedFolder, "$name.json").delete()
    }

    /** Everything gone: the copy and every saved one (removed in Admin, or 90 days away). */
    @Synchronized
    fun deleteAll() {
        db?.close()
        db = null
        delete(current)
        delete(building)
        savedFolder.listFiles()?.forEach { it.delete() }
        savedFolder.delete()
    }

    @Synchronized
    fun close() {
        db?.close()
        db = null
    }

    private fun delete(file: File) {
        listOf("", "-journal", "-wal", "-shm").forEach { File(file.path + it).delete() }
    }

    companion object {
        const val FORMAT = 1
        const val NIGHTLY = "nightly"
        const val BEFORE_REFRESH = "before-refresh"
        const val NIGHTLY_KEPT = 7

        // As the PC's live_copy.STAMPS: every time stamped on the records, by the PC's clock
        val STAMPS = listOf(
            "audit_log" to "at", "closing_summaries" to "made_at", "closing_summary_phones" to "sent_at",
            "count_jobs" to "created_at", "count_jobs" to "closed_at", "fetch_items" to "came_out_at",
            "fetch_items" to "paid_at", "fetch_items" to "cancelled_at", "fetch_items" to "done_at",
            "loans" to "created_at", "loans" to "updated_at", "lost_case_steps" to "at", "lost_cases" to "opened_at",
            "lost_cases" to "closed_at", "transactions" to "created_at", "write_jobs" to "created_at",
            "write_jobs" to "given_back_at",
        )

        fun newestIn(db: CopyDb, tables: List<Table>): String {
            val have = tables.associate { it.name to it.columns.toSet() }
            val parts = STAMPS.filter { (t, c) -> have[t]?.contains(c) == true }.map { (t, c) -> "SELECT MAX(\"$c\") AS x FROM \"$t\"" }
            if (parts.isEmpty()) return ""
            return db.query("SELECT MAX(x) AS newest FROM (${parts.joinToString(" UNION ALL ")})").firstOrNull()?.get("newest")?.toString() ?: ""
        }

        private fun quote(name: String) = "\"" + name.replace("\"", "\"\"") + "\""

        /** A JSON value as it is kept: whole numbers as Long, text, null. */
        private fun plain(value: Any?): Any? = when (value) {
            null, JSONObject.NULL -> null
            is Int -> value.toLong()
            is Long -> value
            is java.math.BigInteger -> value.toLong()
            is java.math.BigDecimal -> if (value.scale() <= 0) value.toLong() else value.toDouble()
            is Number -> value.toDouble()
            else -> value
        }

        private fun put(db: CopyDb, table: Table, rowId: Long, values: List<Any?>) {
            if (values.size != table.columns.size) throw CopyError("${table.name}: ${values.size} values for ${table.columns.size} columns")
            val names = table.columns.joinToString(", ") { quote(it) }
            val marks = table.columns.joinToString(", ") { "?" }
            db.exec("INSERT OR REPLACE INTO \"${table.name}\" (rowid, $names) VALUES (?, $marks)", rowId, *values.toTypedArray())
        }
    }
}
