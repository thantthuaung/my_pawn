// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import java.io.ByteArrayInputStream
import java.time.LocalDate
import java.time.LocalDateTime

/**
 * Boss OK 0.3.0, stage 4: the pages from the copy while the laptop isn't connected (Offline),
 * on the PC's own made-up shop (tests/shared/): how fresh the copy is, and when the phone's own
 * totals are left out (rules newer than this Boss OK's; the phone's date before the laptop's).
 */
class OfflineTest {
    @get:Rule val temp = TemporaryFolder()

    private var clock = LocalDateTime.parse("2026-10-23T10:00:00") // the phone's clock: after the copy's newest
    private val store by lazy {
        Shared.store(temp.newFolder()).also { it.build(ByteArrayInputStream(Shared.bytes("copy_case.copy.gz")), "2026-10-23 09:50:00") }
    }
    private val offline by lazy { Offline(store) { clock } }
    private val answers = Shared.json("copy_answers.json")

    @Test
    fun theRulesTravelWithTheCopyAndAreThisBossOks() {
        assertEquals(answers.getInt("rules"), store.state()!!.rules)
        assertEquals("Boss OK's rules are the PC's (bumped together)", answers.getInt("rules"), Calc.RULES_VERSION)
    }

    @Test
    fun newerRulesThanThisBossOkHideItsTotalsButFindingALoanStillWorks() {
        assertNull(offline.totalsBlocked(pcRules = Calc.RULES_VERSION, pcClock = "2026-10-23 09:50:00"))
        val blocked = offline.totalsBlocked(pcRules = Calc.RULES_VERSION + 1, pcClock = "2026-10-23 09:50:00")
        assertEquals(Offline.Blocked.RULES, blocked)
        val shown = offline.lookup("W-3", null)!!
        assertTrue(shown.has("total"))
        val hidden = offline.lookup("W-3", blocked)!!
        assertFalse(hidden.has("total") || hidden.has("interest") || hidden.has("months"))
        assertEquals(listOf("W-3", "Ko Min Thu", "2,400,000", "Active"),
            listOf(hidden.getString("code"), hidden.getString("name"), hidden.getString("original"), hidden.getString("tag")))
        val found = offline.find(LocalDate.parse("2026-09-10"), 455_000)!!
        assertEquals("3 loans match 10 Sep 2026 · 455,000", found.getString("matches"))
        val loan = offline.loan(found.getJSONArray("loans").getJSONObject(0).getLong("id"), blocked)!!
        assertTrue(loan.getBoolean("found") && !loan.has("total"))
        val today = offline.todayPage(blocked)!!
        assertTrue(today.getBoolean("blocked") && today.getString("collected").isEmpty())
        assertTrue(offline.items()!!.getJSONArray("items").length() > 0) // Items to fetch: no totals in them
    }

    @Test
    fun aPhoneDateBeforeTheLaptopsLastTimeHidesTheTotals() {
        assertEquals("2026-10-22 15:00:00", store.newest())
        clock = LocalDateTime.parse("2026-10-22T09:00:00") // records stamped later today (the sample data does): not the PC's clock
        assertNull(offline.totalsBlocked(Calc.RULES_VERSION, "2026-10-22 08:58:00"))
        clock = LocalDateTime.parse("2026-10-21T12:00:00") // the phone's date went back
        assertEquals(Offline.Blocked.DATE, offline.totalsBlocked(Calc.RULES_VERSION, "2026-10-22 15:00:00"))
        clock = LocalDateTime.parse("2026-10-22T14:57:00") // a few minutes behind the PC's clock is fine
        assertNull(offline.totalsBlocked(Calc.RULES_VERSION, "2026-10-22 15:00:00"))
        assertNull(offline.totalsBlocked(Calc.RULES_VERSION, "")) // never heard the PC's clock: nothing to tell by
        clock = LocalDateTime.parse("2026-10-23T08:00:00")
        assertEquals(Offline.Blocked.DATE, offline.totalsBlocked(Calc.RULES_VERSION, "2026-10-23 09:30:00")) // the PC's clock
        clock = LocalDateTime.parse("2026-10-30T08:00:00") // days later: the totals are for the phone's date
        assertNull(offline.totalsBlocked(Calc.RULES_VERSION, "2026-10-23 09:30:00"))
        assertEquals(LocalDate.parse("2026-10-30"), offline.today())
        val w3 = offline.lookup("W-3", null)!!
        assertEquals("2 months", w3.getString("months")) // worked out for the phone's date (11 Sep → 30 Oct)
    }

    @Test
    fun upToDateOnlyWithThePcsNewestAndTheLastCheckAgreed() {
        val change = store.state()!!.change
        val heard = "2026-10-23 09:59:50" // the background connection heard the PC's newest 10 seconds ago
        assertEquals(Offline.Kind.UP_TO_DATE, offline.freshness(true, change, true, "2026-10-23 09:59:00", heard).kind)
        assertEquals(Offline.Kind.UPDATING, offline.freshness(true, change + 3, true, "2026-10-23 09:59:00", heard).kind)
        assertEquals(Offline.Kind.UPDATING, offline.freshness(true, change, false, "2026-10-23 09:59:00", heard).kind)
        assertEquals(Offline.Kind.LOOKING, offline.freshness(null, change, true, "", heard).kind)
    }

    @Test
    fun backFromAwayItIsUpdatingUntilTheBackgroundConnectionHearsThePcAgain() {
        val change = store.state()!!.change
        // A page reaches the laptop again, but what the phone knows of the PC's newest is from 4 hours ago
        // (the PC may have had payments meanwhile): not "Up to date" on that
        assertEquals(Offline.Kind.UPDATING, offline.freshness(true, change, true, "2026-10-23 06:00:00", "2026-10-23 06:00:00").kind)
        assertEquals(Offline.Kind.UPDATING, offline.freshness(true, change, true, "2026-10-23 09:59:00", "2026-10-23 09:59:00").kind) // 60 s
        assertEquals(Offline.Kind.UPDATING, offline.freshness(true, change, true, "", "").kind) // never heard
        assertEquals(Offline.Kind.UP_TO_DATE, offline.freshness(true, change, true, "2026-10-23 09:59:30", "2026-10-23 09:59:30").kind)
    }

    @Test
    fun notConnectedTheCopyIsAmberWhenOldWhileTheShopIsOpenGreyOtherwise() {
        val change = store.state()!!.change
        clock = LocalDateTime.parse("2026-10-23T14:20:00")
        val fresh = offline.freshness(false, change, true, "2026-10-23 14:10:00", "")
        assertEquals(Offline.Kind.NOT_CONNECTED, fresh.kind)
        assertEquals(LocalDateTime.parse("2026-10-23T14:10:00"), fresh.copyFrom)
        assertFalse("10 minutes old: grey", fresh.amber)
        assertTrue("16 minutes old while open: amber", offline.freshness(false, change, true, "2026-10-23 14:04:00", "").amber)
        clock = LocalDateTime.parse("2026-10-23T19:30:00") // after closing time (6:00 PM)
        assertFalse(offline.freshness(false, change, true, "2026-10-23 14:04:00", "").amber)
        clock = LocalDateTime.parse("2026-10-24T08:30:00") // before opening time (9:00 AM)
        assertFalse(offline.freshness(false, change, true, "2026-10-23 14:04:00", "").amber)
        store.deleteAll()
        assertEquals(Offline.Kind.NO_COPY, offline.freshness(false, change, true, "", "").kind)
    }

    /** An Admin setting as it reaches the copy (one row per key, by its row id, as the PC's change would). */
    private fun setting(key: String, value: String) = store.read {
        it.exec("DELETE FROM settings WHERE key = ?", key)
        it.exec("INSERT INTO settings (key, value) VALUES (?, ?)", key, value)
    }

    @Test
    fun theOpeningAndClosingTimesComeFromAdminThroughTheCopy() {
        val change = store.state()!!.change
        clock = LocalDateTime.parse("2026-10-24T02:30:00") // the middle of the night: the shop is shut
        assertFalse(offline.freshness(false, change, true, "2026-10-24 02:10:00", "").amber)
        setting("opening_time", "00:00") // Admin: opens at midnight
        assertEquals(java.time.LocalTime.MIDNIGHT, offline.openingTime())
        assertTrue("20 minutes old, the shop open: amber", offline.freshness(false, change, true, "2026-10-24 02:10:00", "").amber)
        assertFalse("14 minutes old: still grey", offline.freshness(false, change, true, "2026-10-24 02:16:00", "").amber)
        setting("closing_time", "02:00") // closed at 2:00 AM
        assertFalse(offline.freshness(false, change, true, "2026-10-24 02:10:00", "").amber)
        setting("opening_time", "not a time")
        assertEquals(java.time.LocalTime.of(9, 0), offline.openingTime()) // not readable: 9:00 AM, as the PC's own
    }
}
