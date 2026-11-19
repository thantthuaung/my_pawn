// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.junit.Assert.assertEquals
import org.junit.Test

class FactsTest {
    @Test
    fun aFingerprintReadsAsKeytoolPrintsIt() {
        assertEquals(
            "BA:78:16:BF:8F:01:CF:EA:41:41:40:DE:5D:AE:22:23:B0:03:61:A3:96:17:7A:9C:B4:10:FF:61:F2:00:15:AD",
            Facts.sha256Fingerprint("abc".toByteArray()),
        )
    }

    @Test
    fun aFingerprintIsShownEightPairsALine() {
        val fingerprint = Facts.sha256Fingerprint("abc".toByteArray())
        assertEquals(
            "BA:78:16:BF:8F:01:CF:EA\n41:41:40:DE:5D:AE:22:23\nB0:03:61:A3:96:17:7A:9C\nB4:10:FF:61:F2:00:15:AD",
            Facts.inLines(fingerprint),
        )
    }

    @Test
    fun thePhonesMakerStartsWithACapital() {
        assertEquals("Samsung SM-S918B", Facts.phoneName("samsung", "SM-S918B"))
        assertEquals("Google Pixel 9", Facts.phoneName("Google", "Pixel 9"))
    }

    @Test
    fun anAmountGetsItsCommasAsItIsTyped() {
        assertEquals("1,500,000", Facts.withCommas("1500000"))
        assertEquals("455,000", Facts.withCommas("455,000")) // typed again over its own commas
        assertEquals("45,500", Facts.withCommas("4,5500")) // a digit added in the middle
        assertEquals("800", Facts.withCommas("0800"))
        assertEquals("", Facts.withCommas(""))
        assertEquals("", Facts.withCommas("0"))
        assertEquals("12", Facts.withCommas("1a2 "))
    }

    @Test
    fun anUpdateKeepsWhenTheAppWasFirstOpenedAndSaysFromWhich() {
        val first = Facts.next(null, 1, "0.0.1", now = 100)
        assertEquals(Kept(100, 1, "0.0.1", null), first)
        val again = Facts.next(first, 1, "0.0.1", now = 200)
        assertEquals(first, again) // opened again: nothing changes
        val updated = Facts.next(again, 2, "0.0.2", now = 300)
        assertEquals(Kept(100, 2, "0.0.2", "0.0.1"), updated)
        assertEquals(updated, Facts.next(updated, 2, "0.0.2", now = 400)) // still says from which
    }
}
