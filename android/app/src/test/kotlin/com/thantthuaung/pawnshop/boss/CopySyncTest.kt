// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.time.LocalDate
import java.time.LocalDateTime
import java.util.zip.GZIPInputStream
import java.util.zip.GZIPOutputStream

/**
 * Boss OK 0.3.0, stage 3: keeping the copy up to date (CopySync) against a pretend laptop that
 * answers with the PC's own answers (tests/shared/): a first copy, the changes after it, a
 * fresh copy when the generation changes (the old kept, the PC's note kept), the full check
 * (after app updates, nightly at closing time, or the next time it connects), and 90 days.
 */
class CopySyncTest {
    @get:Rule val temp = TemporaryFolder()

    private val sync = Shared.json("sync_changes.json")
    private val batches = sync.getJSONArray("batches").let { list -> (0 until list.length()).map { list.getJSONObject(it) } }
    private val final = sync.getJSONObject("final")

    private class Marks : CopyMarks {
        override var contactAt = ""
        override var caughtUpAt = ""
        override var checkedAt = ""
        override var checkOk = false
        override var checkedApp = 0L
        override var checkedPc = ""
        override var deletedOn = ""
    }

    /** The PC's answers, from the shared files; what the phone asked is kept. */
    private inner class PretendLaptop : CopyLink {
        var fullBody: ByteArray = Shared.bytes("sync_start.copy.gz")
        val fulls = mutableListOf<String>()
        val deleted = mutableListOf<String>()
        var agree: Any? = true
        var generation = sync.getJSONArray("batches").getJSONObject(0).getString("generation")

        override fun changes(after: Long, generation: String, limit: Int): JSONObject {
            if (generation != this.generation) return JSONObject().put("full", true).put("generation", this.generation)
            return batches.firstOrNull { it.getLong("after") == after } ?: JSONObject(batches.last().toString())
                .put("after", after).put("changes", org.json.JSONArray()).put("to", after)
        }

        override fun full(reason: String, had: CopyStore.State?, newest: String): ByteArray {
            fulls += "$reason:${had?.change ?: "-"}"
            return fullBody
        }

        override fun fingerprint(change: Long, mine: String) = JSONObject().put("change", change).put("agree", agree ?: JSONObject.NULL)

        override fun deleted(on: String, reason: String) {
            deleted += "$on:$reason"
        }
    }

    private var clock = LocalDateTime.parse("2026-10-21T10:00:00")
    private val marks = Marks()
    private val laptop = PretendLaptop()
    private val store by lazy { Shared.store(temp.newFolder()) }
    private val copy by lazy { CopySync(store, laptop, marks, appVersion = 10, now = { clock }) }

    private fun withNote(body: ByteArray, note: String): ByteArray {
        val lines = GZIPInputStream(ByteArrayInputStream(body)).bufferedReader().readLines().toMutableList()
        lines[0] = JSONObject(lines[0]).put("note", note).put("generation", "after the restore").toString()
        return ByteArrayOutputStream().also { out -> GZIPOutputStream(out).bufferedWriter().use { w -> lines.forEach { w.write(it + "\n") } } }.toByteArray()
    }

    @Test
    fun aFirstCopyThenTheChangesAfterItToThePcsEnd() {
        assertEquals(CopySync.Outcome.FRESH_COPY, copy.catchUp())
        assertEquals(listOf("first:-"), laptop.fulls)
        assertEquals(CopySync.Outcome.UPDATED, copy.catchUp(final.getLong("change"), laptop.generation))
        assertEquals(final.getString("fingerprint"), store.fingerprint().first)
        assertEquals(CopySync.Outcome.UP_TO_DATE, copy.catchUp(final.getLong("change"), laptop.generation))
        assertEquals("2026-10-21 10:00:00", marks.caughtUpAt)
    }

    @Test
    fun copyFromIsTheLastTimeThePhoneKnewItHadEverythingNotTheLastPayment() {
        copy.catchUp()
        copy.catchUp(final.getLong("change"), laptop.generation)
        assertEquals("2026-10-21 10:00:00", marks.caughtUpAt)
        clock = clock.plusMinutes(40) // a quiet 40 minutes: the laptop's waits say nothing new
        assertEquals(CopySync.Outcome.UP_TO_DATE, copy.catchUp(final.getLong("change"), laptop.generation))
        assertEquals("2026-10-21 10:40:00", marks.caughtUpAt)
        clock = clock.plusMinutes(5) // the laptop says it has more, but the phone can't get it yet
        laptop.generation = "after the restore"
        laptop.fullBody = byteArrayOf(1, 2, 3) // cut short: the old copy stays, and so does its time
        runCatching { copy.catchUp(final.getLong("change") + 1, laptop.generation) }
        assertEquals("2026-10-21 10:40:00", marks.caughtUpAt)
    }

    @Test
    fun aRestoredPcGivesAFreshCopyTheOldOneIsKeptAndItsNoteToo() {
        copy.catchUp()
        copy.catchUp(final.getLong("change"), laptop.generation)
        val before = store.fingerprint().first
        laptop.generation = "after the restore"
        laptop.fullBody = withNote(Shared.bytes("sync_start.copy.gz"),
            "Boss's Samsung had newer records than this PC (change 102; this PC 60). Its copy was kept on the phone.")
        assertEquals(CopySync.Outcome.FRESH_COPY, copy.catchUp(60, "after the restore"))
        assertEquals("generation:${final.getLong("change")}", laptop.fulls.last())
        assertTrue(store.state()!!.note.startsWith("Boss's Samsung had newer records than this PC"))
        assertEquals(before, store.saved().single { it.kind == CopyStore.BEFORE_REFRESH }.fingerprint)
    }

    @Test
    fun theFullCheckAfterAnUpdateAndEveryNightOrTheNextTimeItConnects() {
        copy.catchUp()
        assertTrue("Boss OK never checked at this version", copy.checkDue("pc-1"))
        assertEquals(true, copy.check("pc-1"))
        assertFalse(copy.checkDue("pc-1"))
        val updated = CopySync(store, laptop, marks, appVersion = 11, now = { clock }) // Boss OK updated, nothing else
        assertTrue("Boss OK was updated", updated.checkDue("pc-1"))
        assertTrue("the PC app was updated", copy.checkDue("pc-2"))
        copy.check("pc-2")
        clock = LocalDateTime.parse("2026-10-21T18:00:00") // closing time (6:00 PM until set)
        assertTrue(copy.checkDue("pc-2"))
        copy.check("pc-2")
        assertFalse(copy.checkDue("pc-2"))
        // the first check (10:00) was also the first after the 20th's closing: that night's copy, made then
        assertEquals(listOf("2026-10-21", "2026-10-20"), store.saved().filter { it.kind == CopyStore.NIGHTLY }.map { it.day })
        clock = LocalDateTime.parse("2026-10-23T08:30:00") // away at closing time on the 22nd: the next time it connects
        assertTrue(copy.checkDue("pc-2"))
        copy.check("pc-2")
        assertEquals(listOf("2026-10-22", "2026-10-21", "2026-10-20"), store.saved().filter { it.kind == CopyStore.NIGHTLY }.map { it.day })
        laptop.agree = null // the PC at another change number: catch up, then again
        clock = LocalDateTime.parse("2026-10-23T18:01:00")
        assertEquals(null, copy.check("pc-2"))
        assertTrue(copy.checkDue("pc-2"))
    }

    @Test
    fun aCheckThatDoesntAgreeTakesAFreshCopy() {
        copy.catchUp()
        laptop.agree = false
        assertEquals(false, copy.check("pc-1"))
        assertEquals(listOf("first:-", "check:${sync.getLong("start_change")}"), laptop.fulls)
        assertFalse(marks.checkOk)
    }

    @Test
    fun ninetyDaysWithoutTheLaptopTheCopyGoesWithAWarningFirst() {
        clock = LocalDateTime.parse("2026-10-21T10:00:00")
        copy.catchUp()
        copy.contact()
        assertEquals(LocalDate.parse("2027-01-19"), copy.deletesOn())
        assertEquals(LocalDate.parse("2027-01-12"), copy.warnsFrom())
        clock = LocalDateTime.parse("2027-01-18T23:59:00")
        assertFalse(copy.expireIfDue())
        assertTrue(store.has())
        clock = LocalDateTime.parse("2027-01-19T07:00:00")
        assertTrue(copy.expireIfDue())
        assertFalse(store.has())
        assertTrue(store.saved().isEmpty())
        assertEquals("2027-01-19", marks.deletedOn)
        copy.contact() // it reaches the laptop again: the PC is told (History)
        assertEquals(listOf("2027-01-19:90 days"), laptop.deleted)
        assertEquals("", marks.deletedOn)
        assertEquals(CopySync.Outcome.FRESH_COPY, copy.catchUp())
    }
}
