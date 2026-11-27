// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** The two kinds of phone (Thant, 24 Nov 2026): what the laptop says, and what each kind does in the background. */
class KindsTest {
    @Test
    fun theKindIsReadFromTheLaptopsAnswer() {
        assertEquals(Kinds.APPROVAL, Kinds.of(JSONObject("""{"requests": [], "kind": "approval"}""")))
        assertEquals(Kinds.BACKUP, Kinds.of(JSONObject("""{"requests": [], "kind": "backup"}""")))
        assertNull(Kinds.of(JSONObject("""{"requests": []}"""))) // an older PC app says nothing
        assertNull(Kinds.of(JSONObject("""{"kind": "boss"}"""))) // nothing it knows: it stays as it is
        assertNull(Kinds.of(null))
    }

    @Test
    fun anApprovalPhoneListensOnlyWhileTheBuzzIsOnTheBackupPhoneAllDay() {
        assertTrue(Kinds.listens(setUp = true, backup = true, buzz = false, kindHeard = true)) // its copy, all day
        assertTrue(Kinds.listens(setUp = true, backup = false, buzz = true, kindHeard = true)) // the buzz
        assertFalse(Kinds.listens(setUp = true, backup = false, buzz = false, kindHeard = true)) // nothing to keep
        assertTrue(Kinds.listens(setUp = true, backup = false, buzz = false, kindHeard = false)) // until it hears its kind
        assertFalse(Kinds.listens(setUp = false, backup = true, buzz = true, kindHeard = true))
    }

    @Test
    fun anApprovalPhoneForgetsWhatItShowedAfter5MinutesAwayTheBackupPhoneHasItsCopy() {
        val heard = 1_000_000L
        assertFalse(Kinds.forgetDue(backup = false, heardAtMs = heard, nowMs = heard + 4 * 60_000L + 59_999L))
        assertTrue(Kinds.forgetDue(backup = false, heardAtMs = heard, nowMs = heard + 5 * 60_000L))
        assertFalse(Kinds.forgetDue(backup = true, heardAtMs = heard, nowMs = heard + 60 * 60_000L))
    }

    @Test
    fun theClosingSummaryIsKeptUntilTheNextOpeningTime() {
        val told = Summary.parse(JSONObject("""{"requests": [], "summary": {"id": 9, "line": "Today: collected 4,250,000 Ks",
            "warning": "1 count still open", "time": "6:00 PM", "expires": "2026-11-27 09:00:00",
            "notes": [{"text": "Last USB backup: today 6:05 PM", "warn": false}]}}"""))!!
        assert(told.expires == "2026-11-27 09:00:00")
        val kept = Summary.fromJson(told.toJson())
        assertEquals(told, kept) // as sent: its totals and lines, no customer's name
        assertTrue(told.keptAt(java.time.LocalDateTime.of(2026, 11, 26, 18, 30)))
        assertTrue(told.keptAt(java.time.LocalDateTime.of(2026, 11, 27, 8, 59)))
        assertFalse(told.keptAt(java.time.LocalDateTime.of(2026, 11, 27, 9, 0))) // the next opening time: it goes
        assertFalse(Summary.parse(JSONObject("""{"summary": {"id": 1, "line": "x"}}"""))!!.keptAt(java.time.LocalDateTime.now()))
        assertEquals(null, Summary.fromJson(""))
    }

    @Test
    fun aKeyOnlyInSoftwareIsNeverUsed() {
        assertTrue(SecureKeys.hardware(SecureKeys.STRONGBOX))
        assertTrue(SecureKeys.hardware(SecureKeys.TEE)) // the Infinix: no StrongBox, its secure area is enough
        assertFalse(SecureKeys.hardware(SecureKeys.SOFTWARE))
        assertFalse(SecureKeys.hardware(SecureKeys.NONE))
        assertFalse(SecureKeys.usable(SecureKeys.SOFTWARE, testBuild = false)) // the shop's phones get this build
        assertTrue(SecureKeys.usable(SecureKeys.TEE, testBuild = false))
        assertTrue(SecureKeys.usable(SecureKeys.SOFTWARE, testBuild = true)) // only the virtual phone's test build
        assertFalse(SecureKeys.usable(SecureKeys.NONE, testBuild = true))
    }

    @Test
    fun theNotesUnderTheSummaryAreRead() {
        val notes = """"notes": [{"text": "Last USB backup: yesterday 6:05 PM", "warn": false},
            {"text": "Shop backup phone: away since 2:14 PM", "warn": true}, {"text": "", "warn": true}]"""
        val want = listOf(Note("Last USB backup: yesterday 6:05 PM", false), Note("Shop backup phone: away since 2:14 PM", true))
        val told = Summary.parse(JSONObject("""{"requests": [], "summary": {"id": 8, "line": "Today: collected 0 Ks",
            "warning": "", "time": "6:00 PM", $notes}}"""))
        assertEquals(want, told!!.notes)
        val today = Today.parse(JSONObject("""{"today": "Fri 20 Nov 2026", "collected": "0", "nothing": true, "sent": false,
            "summary": "The closing summary goes at 6:00 PM.", $notes}"""))
        assertEquals(want, today.notes)
        assertEquals(emptyList<Note>(), Note.list(JSONObject("""{"summary": "x"}"""))) // an older PC app
    }
}
