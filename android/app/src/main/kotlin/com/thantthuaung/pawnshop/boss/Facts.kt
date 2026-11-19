// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.content.SharedPreferences
import java.security.MessageDigest

/** What the app remembers across updates (B0 shows that an update keeps its data). */
data class Kept(val firstOpened: Long, val lastCode: Long, val lastName: String, val updatedFrom: String?)

/** The parts that need no phone, so the tests on the Mac check them. */
object Facts {
    /** "BA:78:16:…", as keytool and apksigner print a certificate's SHA-256. */
    fun sha256Fingerprint(bytes: ByteArray): String =
        MessageDigest.getInstance("SHA-256").digest(bytes).joinToString(":") { "%02X".format(it) }

    /** Eight pairs a line, so it never breaks inside a pair on a narrow phone. */
    fun inLines(fingerprint: String, pairsPerLine: Int = 8): String =
        fingerprint.split(":").chunked(pairsPerLine).joinToString("\n") { it.joinToString(":") }

    /** "Samsung SM-S918B": Android says "samsung". */
    fun phoneName(manufacturer: String, model: String): String =
        "${manufacturer.replaceFirstChar { it.uppercaseChar() }} $model"

    /** An amount as it is typed (0.2.3): only its digits, with commas, "1500000" → "1,500,000"; no leading zeros. */
    fun withCommas(typed: CharSequence): String {
        val digits = typed.filter { it.isDigit() }.trimStart('0')
        return digits.reversed().chunked(3).joinToString(",").reversed()
    }

    /** This start: the very first, the same version again, or the first after an update. */
    fun next(before: Kept?, code: Long, name: String, now: Long): Kept = when {
        before == null -> Kept(now, code, name, null)
        code > before.lastCode -> Kept(before.firstOpened, code, name, before.lastName)
        else -> before.copy(lastCode = code, lastName = name)
    }
}

/** Facts.next, kept in the app's own storage (only on this phone: see AndroidManifest.xml). */
object KeptFacts {
    fun remember(prefs: SharedPreferences, code: Long, name: String): Kept {
        val before = if (prefs.contains("first_opened")) Kept(
            prefs.getLong("first_opened", 0L), prefs.getLong("last_code", 0L),
            prefs.getString("last_name", "") ?: "", prefs.getString("updated_from", null),
        ) else null
        val now = Facts.next(before, code, name, System.currentTimeMillis())
        prefs.edit()
            .putLong("first_opened", now.firstOpened)
            .putLong("last_code", now.lastCode)
            .putString("last_name", now.lastName)
            .putString("updated_from", now.updatedFrom)
            .apply()
        return now
    }
}
