// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.content.Context
import android.database.Cursor
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import net.zetetic.database.sqlcipher.SQLiteDatabase
import java.io.File
import java.security.KeyStore
import java.security.SecureRandom
import java.util.Base64
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Boss OK 0.3.0: the copy of the shop's records is encrypted, so only Boss OK on this phone can
 * read it. A random 32-byte key encrypts it (SQLCipher for the copy, AES-GCM for the saved
 * copies); that key is kept wrapped by a key in the phone's secure chip (StrongBox when it has
 * one), which never leaves it. It works with the screen locked (the copy is kept up to date in
 * the background), but only on this phone, and only for Boss OK.
 */
object CopyKey {
    private const val ALIAS = "boss-ok-copy"
    private const val PREFS = "copy"

    private fun chipKey(testBuild: Boolean): SecretKey {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(ALIAS, null) as SecretKey?)?.let { if (SecureKeys.usable(level(it), testBuild)) return it }
        fun make(strongBox: Boolean): SecretKey = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
            init(KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
                .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                .setKeySize(256)
                .setIsStrongBoxBacked(strongBox)
                .build())
        }.generateKey()
        val key = try {
            make(strongBox = true)
        } catch (none: StrongBoxUnavailableException) {
            make(strongBox = false) // the phone's secure area (TEE): hardware too
        }
        if (!SecureKeys.usable(level(key), testBuild)) { // 24 Nov 2026: never a key kept only in software
            runCatching { store.deleteEntry(ALIAS) }
            throw CopyError("this phone has no secure key store: it can't keep the copy safely")
        }
        return key
    }

    /** Where the copy's key is kept (About this phone shows it). */
    fun securityLevel(): String = runCatching {
        val store = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        (store.getKey(ALIAS, null) as SecretKey?)?.let { level(it) } ?: SecureKeys.NONE
    }.getOrDefault(SecureKeys.NONE)

    /** The copy's key: made once; if it can't be unwrapped any more, a new one (the old copy can't be read: it goes). */
    @Synchronized
    fun secret(context: Context): ByteArray {
        val prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
        prefs.getString("key", null)?.let { wrapped ->
            runCatching {
                val data = Base64.getDecoder().decode(wrapped)
                return Cipher.getInstance("AES/GCM/NoPadding").apply {
                    init(Cipher.DECRYPT_MODE, chipKey(SecureKeys.testBuild(context)), GCMParameterSpec(128, data, 0, 12))
                }.doFinal(data, 12, data.size - 12)
            }
        }
        File(context.noBackupFilesDir, "copy").deleteRecursively()
        val secret = ByteArray(32).also { SecureRandom().nextBytes(it) }
        val cipher = Cipher.getInstance("AES/GCM/NoPadding").apply { init(Cipher.ENCRYPT_MODE, chipKey(SecureKeys.testBuild(context))) }
        val sealed = cipher.iv + cipher.doFinal(secret)
        prefs.edit().putString("key", Base64.getEncoder().encodeToString(sealed)).commit()
        return secret
    }

    /** This phone was removed (or set up again): the key goes with the copy. */
    @Synchronized
    fun delete(context: Context) {
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().clear().commit()
        runCatching { KeyStore.getInstance("AndroidKeyStore").apply { load(null) }.deleteEntry(ALIAS) }
    }
}

/** The copy's database on the phone: SQLCipher, opened with the copy's key. */
class CipherDb(file: File, key: ByteArray) : CopyDb {
    private val db = SQLiteDatabase.openOrCreateDatabase(file, key, null, null, null)

    private fun cell(cursor: Cursor, i: Int): Any? = when (cursor.getType(i)) {
        Cursor.FIELD_TYPE_NULL -> null
        Cursor.FIELD_TYPE_INTEGER -> cursor.getLong(i)
        Cursor.FIELD_TYPE_FLOAT -> cursor.getDouble(i)
        Cursor.FIELD_TYPE_BLOB -> cursor.getBlob(i)
        else -> cursor.getString(i)
    }

    override fun exec(sql: String, vararg args: Any?) = db.execSQL(sql, args)

    override fun query(sql: String, vararg args: Any?): List<Map<String, Any?>> = db.rawQuery(sql, *args).use { cursor ->
        val found = mutableListOf<Map<String, Any?>>()
        while (cursor.moveToNext()) found += (0 until cursor.columnCount).associate { cursor.getColumnName(it) to cell(cursor, it) }
        found
    }

    override fun values(sql: String, vararg args: Any?): List<List<Any?>> = db.rawQuery(sql, *args).use { cursor ->
        val found = mutableListOf<List<Any?>>()
        while (cursor.moveToNext()) found += (0 until cursor.columnCount).map { cell(cursor, it) }
        found
    }

    override fun <T> inTransaction(block: () -> T): T {
        db.beginTransaction()
        try {
            val result = block()
            db.setTransactionSuccessful()
            return result
        } finally {
            db.endTransaction()
        }
    }

    override fun close() = db.close()
}

/** The phone's one copy store (the app and its background connection share it). */
object Copies {
    @Volatile private var store: CopyStore? = null

    fun folder(context: Context) = File(context.noBackupFilesDir, "copy")

    fun get(context: Context): CopyStore = store ?: synchronized(this) {
        store ?: run {
            System.loadLibrary("sqlcipher")
            val app = context.applicationContext
            val key = CopyKey.secret(app)
            CopyStore(folder(app), { file -> CipherDb(file, key) }, SoftSealer(key)).also { store = it }
        }
    }

    /** Removed on the PC (or set up again): the copy, every saved one and their key go. */
    fun forget(context: Context) = synchronized(this) {
        store?.deleteAll()
        store = null
        folder(context).deleteRecursively()
        CopyKey.delete(context.applicationContext)
    }
}
