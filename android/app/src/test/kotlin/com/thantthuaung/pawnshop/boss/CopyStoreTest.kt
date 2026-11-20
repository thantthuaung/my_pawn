// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNotEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.time.LocalDate
import java.util.zip.GZIPInputStream
import java.util.zip.GZIPOutputStream

/**
 * Boss OK 0.3.0, stage 3: the phone's copy (CopyStore), with the PC's own full copies and
 * answers (tests/shared/, made by the PC): it has the PC's fingerprint, follows the PC's
 * changes to the PC's end, and never has a duplicate: an update replaces the record by its id,
 * the same update twice is ignored, and a fresh full copy is built apart, checked, and only then
 * swapped in (the old one kept as the "Copy before the refresh").
 */
class CopyStoreTest {
    @get:Rule val temp = TemporaryFolder()

    private val answers = Shared.json("copy_answers.json")
    private val sync = Shared.json("sync_changes.json")
    private val batches = sync.getJSONArray("batches").let { list -> (0 until list.length()).map { list.getJSONObject(it) } }
    private val final = sync.getJSONObject("final")

    private fun store() = Shared.store(temp.newFolder())

    private fun built(name: String) = store().also { it.build(ByteArrayInputStream(Shared.bytes(name)), "2026-10-21 18:45:00") }

    private fun lines(body: ByteArray) = GZIPInputStream(ByteArrayInputStream(body)).bufferedReader().readLines().toMutableList()

    private fun gzip(lines: List<String>): ByteArray = ByteArrayOutputStream().also { out ->
        GZIPOutputStream(out).bufferedWriter().use { w -> lines.forEach { w.write(it); w.write("\n") } }
    }.toByteArray()

    @Test
    fun aFullCopyHasThePcsFingerprintNewestTimeAndAnswers() {
        val store = built("copy_case.copy.gz")
        val state = store.state()!!
        assertEquals(answers.getLong("change"), state.change)
        assertEquals(answers.getString("generation"), state.generation)
        assertEquals(answers.getString("fingerprint"), store.fingerprint().first)
        assertEquals(answers.getString("newest"), store.newest())
        val w1 = store.read { Answers(it).lookup("W-1", LocalDate.parse("2026-10-21")) }!!
        assertEquals("W-1", w1.getString("code"))
        assertTrue(Copies.javaClass.name.isNotEmpty())
    }

    @Test
    fun thePcsChangesBringTheCopyToThePcsEnd() {
        val store = built("sync_start.copy.gz")
        assertEquals(sync.getLong("start_change"), store.state()!!.change)
        val results = batches.map { store.apply(it) }
        assertEquals(CopyStore.Applied.CAUGHT_UP, results.last())
        assertTrue(results.dropLast(1).all { it == CopyStore.Applied.APPLIED })
        assertEquals(final.getLong("change"), store.state()!!.change)
        assertEquals(final.getString("fingerprint") to final.getLong("rows"), store.fingerprint())
        val counts = final.getJSONObject("counts")
        assertEquals(counts.keys().asSequence().associateWith { counts.getLong(it) }, store.counts())
        assertEquals(final.getString("newest"), store.newest())
    }

    @Test
    fun anUpdateReplacesTheRecordByItsIdNeverASecondOne() {
        val store = built("sync_start.copy.gz")
        batches.forEach { store.apply(it) }
        val changed = batches.flatMap { b -> (0 until b.getJSONArray("changes").length()).map { b.getJSONArray("changes").getJSONArray(it) } }
        val rows = changed.map { it.getString(1) to it.getLong(2) }
        assertTrue("a row changed more than once", rows.size > rows.toSet().size)
        store.read { db ->
            for (table in store.state()!!.tables) {
                val all = db.query("SELECT COUNT(*) AS n, COUNT(DISTINCT rowid) AS ids FROM \"${table.name}\"").first()
                assertEquals(table.name, all["n"], all["ids"])
            }
            val loan = db.query("SELECT COUNT(*) AS n FROM loans WHERE item_code = 'W-2'").first()["n"]
            assertEquals(1L, loan)
        }
        assertEquals(final.getString("fingerprint"), store.fingerprint().first)
    }

    @Test
    fun theSameChangesArrivingTwiceAreIgnored() {
        val store = built("sync_start.copy.gz")
        store.apply(batches[0])
        val once = store.fingerprint() to store.state()!!.change
        assertEquals(CopyStore.Applied.APPLIED, store.apply(batches[0])) // again: nothing new in it
        assertEquals(once, store.fingerprint() to store.state()!!.change)
        batches.drop(1).forEach { store.apply(it) }
        store.apply(batches[0]) // an old answer arriving late
        store.apply(batches[1])
        assertEquals(final.getString("fingerprint"), store.fingerprint().first)
        assertEquals(final.getLong("change"), store.state()!!.change)
    }

    @Test
    fun aMissingNumberIsRefusedAndNothingIsApplied() {
        val store = built("sync_start.copy.gz")
        val before = store.fingerprint() to store.state()!!.change
        val first = JSONObject(batches[0].toString())
        val changes = first.getJSONArray("changes")
        first.put("changes", JSONArray((1 until changes.length()).map { changes.get(it) })) // the first lost on the way
        assertEquals(CopyStore.Applied.GAP, store.apply(first))
        val holed = JSONObject(batches[0].toString())
        holed.put("changes", JSONArray((0 until changes.length()).filter { it != 3 }.map { changes.get(it) })) // one in the middle
        assertEquals(CopyStore.Applied.GAP, store.apply(holed))
        assertEquals(before, store.fingerprint() to store.state()!!.change)
        batches.forEach { store.apply(it) } // asked again from the number it has
        assertEquals(final.getString("fingerprint"), store.fingerprint().first)
    }

    @Test
    fun anotherGenerationOrTheQuickCheckAsksForAFreshCopy() {
        val store = built("sync_start.copy.gz")
        assertEquals(CopyStore.Applied.FULL_NEEDED, store.apply(JSONObject(batches[0].toString()).put("generation", "another")))
        assertEquals(CopyStore.Applied.FULL_NEEDED, store.apply(JSONObject(batches[0].toString()).put("full", true)))
        batches.dropLast(1).forEach { store.apply(it) }
        store.read { it.exec("INSERT INTO item_series (rowid, year, letter, next_number) VALUES (9999, 2099, 'Q', 1)") } // damaged somehow
        assertEquals(CopyStore.Applied.CHECK_FAILED, store.apply(batches.last()))
    }

    @Test
    fun aFreshCopyIsBuiltApartCheckedAndOnlyThenSwappedIn() {
        val store = built("sync_start.copy.gz")
        val old = store.fingerprint() to store.state()!!.change
        val good = Shared.bytes("copy_case.copy.gz")
        val cut = good.copyOf(good.size / 2) // the Wi-Fi dropped half way
        assertTrue(runCatching { store.build(ByteArrayInputStream(cut), "2026-10-21 19:00:00") }.isFailure)
        val noEnd = gzip(lines(good).dropLast(1)) // every row, but no end line
        assertTrue(runCatching { store.build(ByteArrayInputStream(noEnd), "2026-10-21 19:00:00") }.exceptionOrNull() is CopyError)
        val changed = lines(good).also { list ->
            val row = JSONArray(list[3]); row.put(row.length() - 1, "changed on the way"); list[3] = row.toString()
        }
        assertTrue(runCatching { store.build(ByteArrayInputStream(gzip(changed)), "2026-10-21 19:00:00") }.exceptionOrNull() is CopyError)
        assertEquals("the old copy is still the one in use, untouched", old, store.fingerprint() to store.state()!!.change)
        assertTrue(store.saved().isEmpty())
        store.build(ByteArrayInputStream(good), "2026-10-21 19:00:00")
        assertEquals(answers.getString("fingerprint"), store.fingerprint().first)
        val kept = store.saved().single()
        assertEquals(CopyStore.BEFORE_REFRESH, kept.kind)
        assertEquals(old.first.first, kept.fingerprint)
        assertEquals(old.second, kept.change)
        val back = store().also { it.build(ByteArrayInputStream(store.openSaved(kept.name)), "2026-10-21 19:05:00") }
        assertEquals(old.first, back.fingerprint()) // usable for a restore: the same records
    }

    @Test
    fun theCopyBeforeTheRefreshIsNeverReplacedByAnOlderOne() {
        val store = built("copy_case.copy.gz") // the newer records
        val newer = store.fingerprint().first
        store.build(ByteArrayInputStream(Shared.bytes("sync_start.copy.gz")), "2026-10-22 09:00:00") // the PC restored from an older backup
        assertEquals(newer, store.saved().single { it.kind == CopyStore.BEFORE_REFRESH }.fingerprint)
        store.build(ByteArrayInputStream(Shared.bytes("sync_start.copy.gz")), "2026-10-22 09:30:00") // refreshed again
        assertEquals("the newest records are kept", newer, store.saved().single { it.kind == CopyStore.BEFORE_REFRESH }.fingerprint)
    }

    @Test
    fun sevenNightlyCopiesOneADaySealed() {
        val store = built("copy_case.copy.gz")
        val start = LocalDate.parse("2026-10-21")
        for (n in 0 until 9) store.saveNightly(start.plusDays(n.toLong()), "${start.plusDays(n.toLong())} 18:05:00")
        store.saveNightly(start.plusDays(8), "${start.plusDays(8)} 19:00:00") // the same night again: still one
        val nightly = store.saved().filter { it.kind == CopyStore.NIGHTLY }
        assertEquals((2 until 9).map { start.plusDays(it.toLong()).toString() }.reversed(), nightly.map { it.day })
        val file = java.io.File(temp.root.listFiles()!!.first { java.io.File(it, "saved").exists() }, "saved/${nightly.first().name}.copy")
        val raw = String(file.readBytes(), Charsets.ISO_8859_1)
        assertFalse("sealed: no name or item number readable", raw.contains("W-1") || raw.contains("Bogyoke"))
        val back = store().also { it.build(ByteArrayInputStream(store.openSaved(nightly.first().name)), "2026-10-30 08:00:00") }
        assertEquals(store.fingerprint(), back.fingerprint())
    }

    @Test
    fun deletingLeavesNothing() {
        val folder = temp.newFolder()
        val store = Shared.store(folder)
        store.build(ByteArrayInputStream(Shared.bytes("copy_case.copy.gz")), "2026-10-21 18:45:00")
        store.saveNightly(LocalDate.parse("2026-10-21"), "2026-10-21 18:50:00")
        store.deleteAll()
        assertFalse(store.has())
        assertNull(store.state())
        assertTrue(store.saved().isEmpty())
        assertEquals(emptyList<String>(), folder.listFiles()!!.map { it.name })
    }

    @Test
    fun whatGoesToAPcBeingRestoredIsTheCopyRowForRowWithItsFingerprint() {
        // 0.3.0, stage 5: the newest copy, or a saved one, as the PC's own full copy is written (the PC builds it back:
        // tests/test_phone_restore.py), with the fingerprint the phone's key signs
        val store = built("copy_case.copy.gz")
        val out = ByteArrayOutputStream()
        val (mark, rows) = store.export(out)
        assertEquals(store.fingerprint(), mark to rows)
        val sent = lines(out.toByteArray())
        val pc = Shared.lines("copy_case.copy.gz").toList()
        val (header, pcHeader) = JSONObject(sent.first()) to JSONObject(pc.first())
        for (key in listOf("format", "generation", "schema", "change", "rules")) assertEquals(key, pcHeader.get(key).toString(), header.get(key).toString())
        assertEquals(pcHeader.getJSONArray("tables").toString(), header.getJSONArray("tables").toString())
        val canon = { list: List<String> -> list.drop(1).filter { it.startsWith("[") }.map { JSONArray(it).toString() } }
        assertEquals(canon(pc), canon(sent))
        val end = JSONObject(sent.last())
        assertEquals(mark, end.getString("fingerprint"))
        assertEquals(rows, end.getLong("rows"))
        store.saveNightly(LocalDate.parse("2026-10-21"), "2026-10-21 18:50:00")
        val nightly = store.saved().single()
        val kept = lines(store.openSaved(nightly.name))
        assertEquals(canon(pc), canon(kept))
        assertEquals(nightly.fingerprint, JSONObject(kept.last()).getString("fingerprint"))
    }

    @Test
    fun theFingerprintReadsEveryValueAsThePcDoes() {
        // the same bytes as the PC's test_the_fingerprint_reads_every_value_the_same_way
        assertEquals(
            "t\u0000\u0000\u0000\u0005loansi7;s\u0000\u0000\u0000\u0003W-1ni455000;s\u0000\u0000\u0000\u0006ဦး.",
            String(Fingerprint.rowBytes("loans", listOf(7L, "W-1", null, 455000L, "ဦး")), Charsets.UTF_8))
        assertNotEquals(Fingerprint.rowBytes("t", listOf(1L)).toList(), Fingerprint.rowBytes("t", listOf("1")).toList())
        try {
            Fingerprint.rowBytes("t", listOf(Any()))
            fail("an unknown value can't be copied")
        } catch (expected: CopyError) {
        }
    }
}
