// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/**
 * The app and the laptop agree (PHONE_APP_PLAN.md; tests/test_boss_app_laptop.py checks
 * the laptop's side with the same examples).
 */
class ProtocolTest {
    private val pin = "ungWv48Bz-pBQUDeXa4iI7ADYaOWF3qctBD_YfIAFa0" // the pin of "abc"

    @Test
    fun theLaptopKeysPinIsBase64urlSha256OfItsPublicKey() {
        assertEquals(pin, Protocol.pin("abc".toByteArray()))
    }

    @Test
    fun theMessagesSignedAreTheLaptops() {
        assertArrayEquals("boss-ok:add:V46Ohqd6e_3icrw8HGlCuQ".toByteArray(), Protocol.addMessage("V46Ohqd6e_3icrw8HGlCuQ"))
        assertArrayEquals("boss-ok:approve:req1:".toByteArray() + byteArrayOf(1, 2, 3),
            Protocol.approveMessage("req1", byteArrayOf(1, 2, 3)))
    }

    @Test
    fun adminsQrCodeIsRead() {
        val link = SetupLink.parse("https://pawnshop.lan:8443/add/V46Ohqd6e_3icrw8HGlCuQ#boss-ok&k=$pin&a=192.168.68.119,10.0.0.5&p=8443")
        assertEquals(SetupLink("V46Ohqd6e_3icrw8HGlCuQ", pin, listOf("192.168.68.119", "10.0.0.5"), 8443), link)
        // At the laptop's address (no name): that address too.
        val atAddress = SetupLink.parse("https://192.168.1.50:9443/add/abcdefgh12#boss-ok&k=$pin&a=&p=9443")
        assertEquals(listOf("192.168.1.50"), atAddress?.addresses)
        assertEquals(9443, atAddress?.port)
    }

    @Test
    fun anythingElseIsNotTheShopsQrCode() {
        assertNull(SetupLink.parse("https://pawnshop.lan:8443/add/V46Ohqd6e_3icrw8HGlCuQ")) // the web page's only
        assertNull(SetupLink.parse("https://example.com/#boss-ok&k=$pin&a=1.2.3.4&p=8443")) // no code
        assertNull(SetupLink.parse("https://x/add/abcdefgh12#other&k=$pin&a=1.2.3.4&p=8443")) // not marked as ours
        assertNull(SetupLink.parse("https://x/add/abcdefgh12#boss-ok&k=short&a=1.2.3.4&p=8443")) // no pin
        assertNull(SetupLink.parse("https://x/add/abcdefgh12#boss-ok&k=$pin&a=1.2.3.4&p=99999")) // no port
        assertEquals(emptyList<String>(), SetupLink.parse("https://x/add/abcdefgh12#boss-ok&k=$pin&a=1.2.3.999,x&p=1")?.addresses)
    }

    @Test
    fun theLaptopIsLookedForOnThePhonesOwnNetworkNearestFirst() {
        val around = Protocol.neighbours("192.168.68.126")
        assertEquals(253, around.size)
        assertEquals(listOf("192.168.68.125", "192.168.68.127", "192.168.68.124"), around.take(3))
        assertEquals(false, "192.168.68.126" in around)
        assertEquals(emptyList<String>(), Protocol.neighbours("not an address"))
    }

    @Test
    fun theLaptopsAnswersAreRead() {
        val waiting = Waiting.list(JSONObject("""{"phone": "Boss's Samsung", "requests": [{"id": "r1", "action": "Open History",
            "computer": "SHOP-PC", "seconds": 54, "challenge": "AQID"}]}"""))
        assertEquals(listOf("r1", "Open History", "SHOP-PC", 54), waiting.map { listOf(it.id, it.action, it.computer, it.seconds) }.single())
        assertArrayEquals(byteArrayOf(1, 2, 3), waiting.single().challenge)
        val past = PastOk.list(JSONObject("""{"requests": [{"at": "2026-11-18 03:13:05", "status": "approved",
            "action": "Open History", "phone": "Boss's Samsung", "how": "the app"}]}"""))
        assertEquals(PastOk("2026-11-18 03:13:05", "approved", "Open History", "Boss's Samsung", "the app"), past.single())
        assertEquals(emptyList<Waiting>(), Waiting.list(JSONObject("{}")))
        assertEquals("Open History", waiting.single().kind) // no kind sent: the action up to its first " · "
        val special = Waiting.list(JSONObject("""{"requests": [{"id": "r2", "action": "Turn on the special rate · W-21 · ဦးကျော်မင်း",
            "kind": "Turn on the special rate", "computer": "SHOP-PC", "seconds": 60, "challenge": "AQID"}]}""")).single()
        assertEquals("Turn on the special rate", special.kind) // for the lock screen: no name
        assertEquals("Turn on the special rate · W-21 · ဦးကျော်မင်း", special.action)
        assertEquals("Cancel the Add money", Waiting.list(JSONObject("""{"requests": [{"id": "r3",
            "action": "Cancel the Add money · W-3 · ဒေါ်နီနီဝင်း · 300,000 Ks", "challenge": "AQID"}]}""")).single().kind)
    }
}
