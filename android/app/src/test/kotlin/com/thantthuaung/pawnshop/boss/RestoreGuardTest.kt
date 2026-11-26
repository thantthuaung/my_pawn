// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec

/** The restore code on the backup phone (Thant, 24 Nov 2026): only a keyed fingerprint, 5 tries, an hour's lock. */
class RestoreGuardTest {
    private class MapStore : RestoreGuard.Store {
        val values = mutableMapOf<String, String>()
        override fun get(key: String): String? = values[key]
        override fun put(values: Map<String, String?>) {
            values.forEach { (key, value) -> if (value == null) this.values.remove(key) else this.values[key] = value }
        }
    }

    private class FakeClock : RestoreGuard.Clock {
        var boot = 1
        var elapsed = 5_000_000L
        override fun boot() = boot
        override fun elapsed() = elapsed
        override fun now() = "2026-11-24 14:14:00"
    }

    private val secret = SecretKeySpec(ByteArray(32) { it.toByte() }, "HmacSHA256") // the phone's key (here, on the Mac)
    private val store = MapStore()
    private val clock = FakeClock()
    private val guard = RestoreGuard(store, { data -> Mac.getInstance("HmacSHA256").apply { init(secret) }.doFinal(data) }, clock)

    @Test
    fun onlyAKeyedFingerprintIsKeptNeverTheCode() {
        assertEquals(RestoreGuard.Checked.NotSet, guard.check("59031472", "192.168.1.9"))
        guard.set("59031472")
        assertTrue(guard.has())
        assertFalse(store.values.values.any { "59031472" in it })
        // Without the phone's key, the files are no help: another key gives another fingerprint
        val other = RestoreGuard(store, { data -> Mac.getInstance("HmacSHA256").apply {
            init(SecretKeySpec(ByteArray(32), "HmacSHA256")) }.doFinal(data) }, clock)
        assertTrue(other.check("59031472", "") is RestoreGuard.Checked.Wrong)
        assertEquals(RestoreGuard.Checked.Right, guard.check("59031472", "")) // its one wrong try is forgotten after a right one
        guard.set("59031472") // a fresh salt each time
        assertEquals(RestoreGuard.Checked.Right, guard.check("59031472", ""))
    }

    @Test
    fun fiveWrongTriesLockRestoreForAnHourAndEachIsReported() {
        guard.set("59031472")
        for (left in 4 downTo 1) assertEquals(RestoreGuard.Checked.Wrong(left), guard.check("11112222", "192.168.1.9"))
        assertEquals(RestoreGuard.Checked.Locked(60), guard.check("11113333", "192.168.1.9"))
        assertEquals(RestoreGuard.Checked.Locked(60), guard.check("59031472", "192.168.1.9")) // even the right one
        val reports = guard.reports()
        assertEquals(5, reports.length())
        assertEquals("192.168.1.9", reports.getJSONObject(0).getString("pc"))
        assertEquals(4, reports.getJSONObject(0).getInt("left"))
        assertTrue(reports.getJSONObject(4).getBoolean("locked"))
        clock.elapsed += 59 * 60_000L
        assertEquals(RestoreGuard.Checked.Locked(1), guard.check("59031472", ""))
        clock.elapsed += 60_000L
        assertEquals(RestoreGuard.Checked.Right, guard.check("59031472", "")) // the hour is over
        guard.reported(3)
        assertEquals(2, guard.reports().length())
    }

    @Test
    fun turningThePhoneOffAndOnDoesNotOpenTheLock() {
        guard.set("59031472")
        repeat(5) { guard.check("11112222", "") }
        clock.boot = 2 // turned off and on: an hour from the start
        clock.elapsed = 30_000L
        assertTrue(guard.check("59031472", "") is RestoreGuard.Checked.Locked)
        clock.elapsed = RestoreGuard.LOCK_MS + 1
        assertEquals(RestoreGuard.Checked.Right, guard.check("59031472", ""))
    }

    @Test
    fun aTryIsCountedBeforeItIsChecked() {
        guard.set("59031472")
        var seen: String? = null
        val watching = RestoreGuard(store, { data ->
            seen = store.values["wrong"] // when the fingerprint is made, the try is already counted
            Mac.getInstance("HmacSHA256").apply { init(secret) }.doFinal(data)
        }, clock)
        watching.check("11112222", "")
        assertEquals("1", seen)
    }

    @Test
    fun aNewCodeFromTheBossEndsTheLockAndForgetDeletesAll() {
        guard.set("59031472")
        repeat(5) { guard.check("11112222", "") }
        guard.set("40961738")
        assertEquals(RestoreGuard.Checked.Right, guard.check("40961738", ""))
        guard.forget()
        assertFalse(guard.has())
        assertEquals(emptyMap<String, String>(), store.values)
    }
}
