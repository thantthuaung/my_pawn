// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.content.Context
import android.content.SharedPreferences
import android.os.SystemClock
import android.provider.Settings
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import org.json.JSONArray
import org.json.JSONObject
import java.security.KeyStore
import java.security.MessageDigest
import java.security.SecureRandom
import java.time.LocalDateTime
import java.util.Base64
import javax.crypto.KeyGenerator
import javax.crypto.Mac
import javax.crypto.SecretKey

/**
 * The restore code (Thant, 24 Nov 2026): a second key, besides the phone's PIN, for Restore a PC from
 * this phone, so that someone who knows the backup phone's PIN can't send the shop's records to another
 * laptop. The boss chooses it on the PC; it comes over the phone link once.
 *
 * The phone never keeps the code: only a keyed fingerprint of it (HMAC-SHA256 of a random salt and the
 * code), made with a key that never leaves the phone's secure hardware (StrongBox or TEE). Copied off
 * the phone, the files are no help to guess it: each guess needs that key, inside this phone, through
 * this app, which allows 5 wrong tries, then locks Restore for an hour (the clock since the phone was
 * turned on, so changing the date doesn't open it; a restart locks it for an hour from the start).
 * Each wrong try is counted before it is checked, and told to the shop's laptop when it next connects
 * (History).
 */
class RestoreGuard(
    private val store: Store,
    private val mac: (ByteArray) -> ByteArray,
    private val clock: Clock,
    private val random: (Int) -> ByteArray = { size -> ByteArray(size).also { SecureRandom().nextBytes(it) } },
) {
    /** Where it keeps its few values (this app's own preferences, never in a backup). */
    interface Store {
        fun get(key: String): String?
        fun put(values: Map<String, String?>) // all at once, written before it returns
    }

    interface Clock {
        fun boot(): Int // which start of the phone (Android's boot count)
        fun elapsed(): Long // ms since the phone was turned on (the date can't change it)
        fun now(): String // "2026-11-24 14:14:00", for the laptop's History
    }

    sealed interface Checked {
        data object Right : Checked
        data class Wrong(val left: Int) : Checked // tries left before it locks
        data class Locked(val minutes: Int) : Checked
        data object NotSet : Checked
    }

    fun has(): Boolean = store.get(VERIFIER) != null

    /** The boss's new code, from the laptop: its fingerprint replaces the old one, and a lock ends. */
    fun set(code: String) {
        val salt = random(SALT_BYTES)
        store.put(mapOf(SALT to b64(salt), VERIFIER to b64(mac(salt + code.toByteArray())), WRONG to "0",
            LOCK_BOOT to null, LOCK_UNTIL to null))
    }

    /** How long Restore stays locked, in ms (0: not locked). */
    fun lockedMs(): Long {
        val boot = store.get(LOCK_BOOT)?.toIntOrNull() ?: return 0
        val until = store.get(LOCK_UNTIL)?.toLongOrNull() ?: return 0
        // The same start of the phone: until then; turned off and on since: an hour from the start
        val left = (if (boot == clock.boot()) until - clock.elapsed() else LOCK_MS - clock.elapsed()).coerceAtMost(LOCK_MS)
        if (left > 0) return left
        store.put(mapOf(LOCK_BOOT to null, LOCK_UNTIL to null))
        return 0
    }

    /** One try at the code (`pc`: the PC it is for, for the report). */
    fun check(code: String, pc: String): Checked {
        if (!has()) return Checked.NotSet
        lockedMs().takeIf { it > 0 }?.let { return Checked.Locked(minutes(it)) }
        val wrong = (store.get(WRONG)?.toIntOrNull() ?: 0) + 1
        store.put(mapOf(WRONG to wrong.toString())) // counted before it is checked (the app stopped meanwhile: it counts)
        val salt = unb64(store.get(SALT) ?: "")
        val right = MessageDigest.isEqual(mac(salt + code.toByteArray()), unb64(store.get(VERIFIER) ?: ""))
        if (right) {
            store.put(mapOf(WRONG to "0"))
            return Checked.Right
        }
        val locked = wrong >= TRIES
        val report = JSONObject().put("at", clock.now()).put("pc", pc).put("left", if (locked) 0 else TRIES - wrong)
            .put("locked", locked)
        val reports = reports().put(report)
        while (reports.length() > REPORTS_KEPT) reports.remove(0)
        store.put(mapOf(
            REPORTS to reports.toString(),
            WRONG to if (locked) "0" else wrong.toString(),
            LOCK_BOOT to if (locked) clock.boot().toString() else store.get(LOCK_BOOT),
            LOCK_UNTIL to if (locked) (clock.elapsed() + LOCK_MS).toString() else store.get(LOCK_UNTIL),
        ))
        return if (locked) Checked.Locked(minutes(LOCK_MS)) else Checked.Wrong(TRIES - wrong)
    }

    /** The wrong tries not told to the laptop yet. */
    fun reports(): JSONArray = runCatching { JSONArray(store.get(REPORTS) ?: "[]") }.getOrDefault(JSONArray())

    /** The laptop has the first `count` of them. */
    fun reported(count: Int) {
        val left = reports()
        repeat(count.coerceAtMost(left.length())) { left.remove(0) }
        store.put(mapOf(REPORTS to left.toString()))
    }

    fun forget() {
        store.put(mapOf(SALT to null, VERIFIER to null, WRONG to null, LOCK_BOOT to null, LOCK_UNTIL to null, REPORTS to null))
    }

    private fun minutes(ms: Long) = ((ms + 59_999) / 60_000).toInt()

    companion object {
        const val TRIES = 5
        const val LOCK_MS = 60 * 60_000L
        const val REPORTS_KEPT = 50
        private const val SALT_BYTES = 16
        private const val SALT = "salt"
        private const val VERIFIER = "verifier"
        private const val WRONG = "wrong"
        private const val LOCK_BOOT = "lock_boot"
        private const val LOCK_UNTIL = "lock_until"
        private const val REPORTS = "reports"

        private fun b64(bytes: ByteArray) = Base64.getEncoder().encodeToString(bytes)
        private fun unb64(text: String): ByteArray = runCatching { Base64.getDecoder().decode(text) }.getOrDefault(ByteArray(0))
    }
}

/** The phone's restore code: its guard, with the key in the phone's secure hardware. */
object RestoreCodes {
    private const val PREFS = "restore_code"
    private const val ALIAS = "boss-ok-restore-code"

    fun guard(context: Context): RestoreGuard {
        val app = context.applicationContext
        val prefs = app.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        return RestoreGuard(PrefsStore(prefs), { data -> mac(app, data) }, PhoneClock(app))
    }

    /** HMAC-SHA256 with the phone's own key (made once; never a key kept only in software, but in a test build). */
    private fun mac(context: Context, data: ByteArray): ByteArray =
        Mac.getInstance("HmacSHA256").apply { init(key(SecureKeys.testBuild(context))) }.doFinal(data)

    @Synchronized
    private fun key(testBuild: Boolean): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(ALIAS, null) as SecretKey?)?.let { if (SecureKeys.usable(level(it), testBuild)) return it }
        fun make(strongBox: Boolean): SecretKey = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_HMAC_SHA256, "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_SIGN).setIsStrongBoxBacked(strongBox).build())
        }.generateKey()
        val key = try {
            make(strongBox = true)
        } catch (none: StrongBoxUnavailableException) {
            make(strongBox = false) // the phone's secure area (TEE): hardware too
        }
        if (!SecureKeys.usable(level(key), testBuild)) {
            runCatching { store.deleteEntry(ALIAS) }
            throw IllegalStateException("this phone has no secure key store: it can't keep the restore code safely")
        }
        return key
    }

    /** Set up again, removed, or made an approval phone: the code's fingerprint and its key go. */
    fun forget(context: Context) {
        runCatching { guard(context).forget() }
        runCatching { KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.deleteEntry(ALIAS) }
    }

    private class PrefsStore(private val prefs: SharedPreferences) : RestoreGuard.Store {
        override fun get(key: String): String? = prefs.getString(key, null)
        override fun put(values: Map<String, String?>) {
            val edit = prefs.edit()
            values.forEach { (key, value) -> if (value == null) edit.remove(key) else edit.putString(key, value) }
            edit.commit() // written before the answer shows
        }
    }

    private class PhoneClock(private val context: Context) : RestoreGuard.Clock {
        override fun boot(): Int = Settings.Global.getInt(context.contentResolver, Settings.Global.BOOT_COUNT, 0)
        override fun elapsed(): Long = SystemClock.elapsedRealtime()
        override fun now(): String = LocalDateTime.now().withNano(0).format(CopySync.STAMP)
    }
}
