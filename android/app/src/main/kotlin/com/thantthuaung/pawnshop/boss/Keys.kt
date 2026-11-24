// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.app.Activity
import android.content.Context
import android.content.pm.ApplicationInfo
import android.hardware.biometrics.BiometricManager.Authenticators.BIOMETRIC_STRONG
import android.hardware.biometrics.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import android.hardware.biometrics.BiometricPrompt
import android.os.CancellationSignal
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import android.os.Build
import android.security.keystore.KeyInfo
import java.security.KeyFactory
import java.security.KeyPairGenerator
import java.security.KeyStore
import java.security.Key
import javax.crypto.SecretKey
import javax.crypto.SecretKeyFactory
import java.security.PrivateKey
import java.security.Signature
import java.security.spec.ECGenParameterSpec

/**
 * The app's own key (PHONE_APP_PLAN.md): EC P-256 in the phone's secure chip (StrongBox when
 * it has one), never leaving it, and usable for one signature only after the fingerprint
 * or the phone's PIN. The laptop has its public half; a new fingerprint on the phone voids it.
 */
object Keys {
    private const val ALIAS = "boss-ok"

    private fun store(): KeyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }

    /** A new key (any old one goes): its public half, SubjectPublicKeyInfo, base64url. */
    fun create(): String {
        delete()
        try {
            generate(strongBox = true)
        } catch (error: StrongBoxUnavailableException) {
            generate(strongBox = false)
        }
        return Protocol.b64u(store().getCertificate(ALIAS).publicKey.encoded)
    }

    private fun generate(strongBox: Boolean) {
        val spec = KeyGenParameterSpec.Builder(ALIAS, KeyProperties.PURPOSE_SIGN)
            .setAlgorithmParameterSpec(ECGenParameterSpec("secp256r1"))
            .setDigests(KeyProperties.DIGEST_SHA256)
            .setUserAuthenticationRequired(true)
            .setUserAuthenticationParameters(0, KeyProperties.AUTH_BIOMETRIC_STRONG or KeyProperties.AUTH_DEVICE_CREDENTIAL)
            .setInvalidatedByBiometricEnrollment(true)
            .setIsStrongBoxBacked(strongBox)
            .build()
        KeyPairGenerator.getInstance(KeyProperties.KEY_ALGORITHM_EC, "AndroidKeyStore").apply {
            initialize(spec)
            generateKeyPair()
        }
    }

    /** 0.3.0: this phone's key's public half (as at set-up), for a PC restored from this phone; null if none. */
    fun publicKey(): String? = runCatching { store().getCertificate(ALIAS)?.publicKey?.encoded?.let(Protocol::b64u) }.getOrNull()

    /** Where this phone keeps the app's key (24 Nov 2026: one kept only in software is refused). */
    fun securityLevel(): String = runCatching {
        level(store().getKey(ALIAS, null) ?: return@runCatching SecureKeys.NONE)
    }.getOrDefault(SecureKeys.NONE)

    fun delete() {
        store().takeIf { it.containsAlias(ALIAS) }?.deleteEntry(ALIAS)
    }

    /** Ready to sign once the boss confirms; null if the key is gone or voided (a new fingerprint). */
    fun signer(): Signature? = try {
        val key = store().getKey(ALIAS, null) as? PrivateKey ?: return null
        Signature.getInstance("SHA256withECDSA").apply { initSign(key) }
    } catch (error: KeyPermanentlyInvalidatedException) {
        null
    }

    /**
     * Asks for the fingerprint (or the phone's PIN), then signs `message`. `done` gets the
     * signature (base64url), or null with what went wrong.
     */
    fun confirmAndSign(activity: Activity, title: String, subtitle: String, message: ByteArray,
                       done: (signature: String?, problem: String?) -> Unit) {
        val signer = signer() ?: return done(null, activity.getString(R.string.error_key_gone))
        val prompt = BiometricPrompt.Builder(activity)
            .setTitle(title)
            .setSubtitle(subtitle)
            .setAllowedAuthenticators(BIOMETRIC_STRONG or DEVICE_CREDENTIAL)
            .build()
        prompt.authenticate(BiometricPrompt.CryptoObject(signer), CancellationSignal(), activity.mainExecutor,
            object : BiometricPrompt.AuthenticationCallback() {
                override fun onAuthenticationSucceeded(result: BiometricPrompt.AuthenticationResult) {
                    val signature = result.cryptoObject?.signature ?: return done(null, activity.getString(R.string.error_key_gone))
                    signature.update(message)
                    done(Protocol.b64u(signature.sign()), null)
                }

                override fun onAuthenticationError(code: Int, text: CharSequence) {
                    done(null, text.toString())
                }
            })
    }
}


/**
 * Where a key is kept (Thant, 24 Nov 2026: the shop's backup phone, an Infinix, probably has no
 * StrongBox): the secure chip (StrongBox), or the phone's own secure area (TEE): both hardware.
 * A key kept only in software is never used: the phone can't be set up, and keeps no copy.
 */
object SecureKeys {
    const val STRONGBOX = "strongbox"
    const val TEE = "tee"
    const val SOFTWARE = "software"
    const val NONE = "none"

    fun hardware(level: String) = level == STRONGBOX || level == TEE

    /**
     * Whether a key kept there may be used: only in hardware. A test build (debuggable: never the one
     * the shop's phones get) also takes software, as the virtual phone has no secure key store;
     * About this phone then says so in red.
     */
    fun usable(level: String, testBuild: Boolean) = hardware(level) || (testBuild && level == SOFTWARE)

    fun testBuild(context: Context) = context.applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE != 0
}

/** The security level of a key in Android's key store (KeyInfo: Android 12+ says which; 11, only if hardware). */
@Suppress("DEPRECATION") // isInsideSecureHardware: the only way on Android 11
internal fun level(key: Key): String {
    val info: KeyInfo = if (key is SecretKey) {
        SecretKeyFactory.getInstance(key.algorithm, "AndroidKeyStore").getKeySpec(key, KeyInfo::class.java) as KeyInfo
    } else {
        KeyFactory.getInstance(key.algorithm, "AndroidKeyStore").getKeySpec(key, KeyInfo::class.java)
    }
    if (Build.VERSION.SDK_INT >= 31) {
        return when (info.securityLevel) {
            KeyProperties.SECURITY_LEVEL_STRONGBOX -> SecureKeys.STRONGBOX
            KeyProperties.SECURITY_LEVEL_TRUSTED_ENVIRONMENT, KeyProperties.SECURITY_LEVEL_UNKNOWN_SECURE -> SecureKeys.TEE
            else -> SecureKeys.SOFTWARE
        }
    }
    return if (info.isInsideSecureHardware) SecureKeys.TEE else SecureKeys.SOFTWARE
}
