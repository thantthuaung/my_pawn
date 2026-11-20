// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.app.Activity
import android.hardware.biometrics.BiometricManager.Authenticators.BIOMETRIC_STRONG
import android.hardware.biometrics.BiometricManager.Authenticators.DEVICE_CREDENTIAL
import android.hardware.biometrics.BiometricPrompt
import android.os.CancellationSignal
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyPermanentlyInvalidatedException
import android.security.keystore.KeyProperties
import android.security.keystore.StrongBoxUnavailableException
import java.security.KeyPairGenerator
import java.security.KeyStore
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
