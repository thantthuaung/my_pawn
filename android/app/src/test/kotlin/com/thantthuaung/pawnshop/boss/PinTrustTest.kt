// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.junit.Assert.assertThrows
import org.junit.Test
import java.security.cert.CertificateException
import java.security.cert.CertificateFactory
import java.security.cert.X509Certificate

/** The app trusts a laptop only by its key's pin (a test laptop certificate, made by pawnshop/phone/certs.py). */
class PinTrustTest {
    private val laptop = CertificateFactory.getInstance("X.509")
        .generateCertificate(javaClass.getResourceAsStream("/laptop_test.pem")) as X509Certificate
    private val pin = "24cD5WAc2ZRJqGUg0BJDawYOt_wK5Q-ckkPMA-mT2f8" // its pin, as the laptop's QR code says

    @Test
    fun theShopsLaptopIsTrusted() {
        assert(Protocol.pin(laptop.publicKey.encoded) == pin)
        PinTrust(pin).checkServerTrusted(arrayOf(laptop), "ECDHE_ECDSA")
    }

    @Test
    fun anyOtherIsRefused() {
        assertThrows(CertificateException::class.java) {
            PinTrust("x".repeat(43)).checkServerTrusted(arrayOf(laptop), "ECDHE_ECDSA") // another laptop's pin
        }
        assertThrows(CertificateException::class.java) { PinTrust(pin).checkServerTrusted(emptyArray(), "ECDHE_ECDSA") }
        assertThrows(CertificateException::class.java) { PinTrust(pin).checkClientTrusted(arrayOf(laptop), "ECDHE_ECDSA") }
    }
}
