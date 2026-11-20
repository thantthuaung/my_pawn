// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.json.JSONObject
import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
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
    fun aPcsRestoreCodeIsReadAndToldApartFromAddAPhone() {
        // 0.3.0: Admin → Backup → Restore from the boss's phone shows the same form, with /restore/
        val link = SetupLink.parse("https://192.168.68.119:8443/restore/V46Ohqd6e_3icrw8HGlCuQ#boss-ok&k=$pin&a=192.168.68.119&p=8443")
        assertEquals(SetupLink("V46Ohqd6e_3icrw8HGlCuQ", pin, listOf("192.168.68.119"), 8443, restore = true), link)
        assertTrue(link!!.restore)
        assertFalse(SetupLink.parse("https://x/add/abcdefgh12#boss-ok&k=$pin&a=1.2.3.4&p=8443")!!.restore)
        assertNull(SetupLink.parse("https://x/restore/#boss-ok&k=$pin&a=1.2.3.4&p=8443")) // no code
        assertNull(SetupLink.parse("https://x/restore/abcdefgh12#boss-ok&k=short&a=1.2.3.4&p=8443")) // no pin
        // what the key signs: the PC's code and the copy's fingerprint (the PC's restore_message)
        assertArrayEquals("boss-ok:restore:abc:f00".toByteArray(), Protocol.restoreMessage("abc", "f00"))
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

    @Test
    fun theItemsToFetchAreRead() {
        val list = FetchList.parse(JSONObject("""{"today": "Thu 19 Nov 2026", "latest": 3, "items": [
            {"id": 1, "code": "W-2", "type": "Normal", "done": false, "earlier": true, "day": "18 Nov 2026"},
            {"id": 3, "code": "W-21", "type": "Small box", "done": true, "earlier": false, "day": "19 Nov 2026",
             "type_key": "small_box", "time": "10:42 AM"}]}"""))
        assertEquals("Thu 19 Nov 2026", list.today)
        assertEquals(3, list.latest)
        assertEquals(listOf(FetchLine(1, "W-2", "Normal", false, true, "18 Nov 2026"), // a PC app of 0.2.0: no time, no key
            FetchLine(3, "W-21", "Small box", true, false, "19 Nov 2026", "small_box", "10:42 AM")), list.lines)
        val item = FetchDetail.parse(JSONObject("""{"id": 3, "code": "W-21", "type": "Small box", "description": "Gold ring, 4 pe",
            "name": "ဦးမြ", "address": "ပြည်လမ်း", "paid": "482,500", "loan": "455,000", "interest": "27,500",
            "came_out": "19 Nov 2026 · 10:42 AM", "done": true, "done_by": "Boss's Samsung", "done_at": "19 Nov 2026 · 10:45 AM"}"""))
        assertEquals(listOf("W-21", "ဦးမြ", "482,500", "455,000", "27,500", "Boss's Samsung"),
            listOf(item.code, item.name, item.paid, item.loan, item.interest, item.doneBy))
        assertEquals(true, item.done)
    }

    @Test
    fun anItemsStateIsRead() { // 0.2.3: counting (sent to count), paid, cancelled (put it back)
        val list = FetchList.parse(JSONObject("""{"today": "Thu 19 Nov 2026", "latest": 5, "items": [
            {"id": 5, "code": "W-11", "type": "Normal", "type_key": "normal", "state": "counting", "time": "10:42 AM"},
            {"id": 4, "code": "W-9", "type": "Normal", "type_key": "normal", "state": "cancelled", "time": "10:47 AM"}]}"""))
        assertEquals(listOf("counting", "cancelled"), list.lines.map { it.state })
        assertEquals(listOf(false, true), list.lines.map { it.cancelled })
        assertEquals("", FetchLine.of(JSONObject("""{"id": 1, "code": "W-2"}""")).state) // an older PC app: none
        val item = FetchDetail.parse(JSONObject("""{"id": 5, "code": "W-11", "type": "Normal", "paid": "1,545,000",
            "loan": "1,500,000", "interest": "45,000", "came_out": "19 Nov 2026 · 10:42 AM", "done": false, "state": "paid",
            "count": 3, "paid_at": "19 Nov 2026 · 10:45 AM", "cancelled_at": ""}"""))
        assertEquals(listOf("paid", 3, "19 Nov 2026 · 10:45 AM", ""), listOf(item.state, item.count, item.paidAt, item.cancelledAt))
        assertEquals(false, item.cancelled)
        val told = NewItems.parse(JSONObject("""{"items": {"latest": 6, "new": [{"id": 4, "code": "W-9", "type": "Normal",
            "state": "cancelled"}]}}"""))
        assertEquals(FetchLine(4, "W-9", "Normal", state = "cancelled"), told?.new?.single())
    }

    @Test
    fun theBuzzIsToldOfNewItemsOnlyByANewerPcApp() {
        val told = NewItems.parse(JSONObject("""{"requests": [], "items": {"latest": 4, "new": [{"id": 4, "code": "W-22", "type": "Package"}]}}"""))
        assertEquals(NewItems(4, listOf(FetchLine(4, "W-22", "Package"))), told)
        assertNull(NewItems.parse(JSONObject("""{"requests": []}"""))) // the PC app before 0.2.0
    }

    @Test
    fun aLoanLookedUpIsRead() {
        val found = Lookup.parse(JSONObject("""{"found": true, "code": "W-8", "type": "Normal", "name": "ဦးအောင်ကျော်",
            "address": "စမ်းချောင်း", "description": "Gold necklace", "pawn_date": "20 Oct 2026", "original": "455,000",
            "amount": "455,000", "rate": "3%", "status": "Active", "active": true, "notes": ["Receipt with boss"],
            "forfeit": "20 Oct 2027", "closed": "", "total": "468,500", "interest": "13,500", "months": "1 month"}"""))
        assertEquals(listOf("W-8", "ဦးအောင်ကျော်", "468,500", "13,500", "1 month", "20 Oct 2027"),
            listOf(found.code, found.name, found.total, found.interest, found.months, found.forfeit))
        assertEquals(listOf("Receipt with boss"), found.notes)
        // A PC app of 0.2.0: no tag yet, so the status is the tag and the notes are the rest
        assertEquals(listOf("Active", "", listOf("Receipt with boss")), listOf(found.tag, found.tagKey, found.extra))
        assertEquals(Lookup(false, "W-999"), Lookup.parse(JSONObject("""{"found": false, "code": "W-999"}""")))
        val tagged = Lookup.parse(JSONObject("""{"found": true, "id": 14, "code": "W-6", "type": "Normal", "type_key": "normal",
            "status": "Active", "notes": ["Receipt reported lost (LR-1)"], "tag": "Receipt reported lost", "tag_key": "lost",
            "extra": ["Lost-receipt case LR-1"]}"""))
        assertEquals(listOf(14, "normal", "Receipt reported lost", "lost", listOf("Lost-receipt case LR-1")),
            listOf(tagged.id, tagged.typeKey, tagged.tag, tagged.tagKey, tagged.extra))
    }

    @Test
    fun theLoansOfAFirstLineAreRead() {
        val found = Found.parse(JSONObject("""{"date": "20 Oct 2026", "amount": "", "matches": "2 loans match 20 Oct 2026 · any amount",
            "problem": "", "hint": "", "loans": [
            {"id": 12, "code": "W-8", "type": "Normal", "type_key": "normal", "name": "ဦးအောင်ကျော်", "amount": "455,000",
             "tag": "Active", "tag_key": "active"},
            {"id": 13, "code": "W-9", "type": "Small box", "type_key": "small_box", "name": "ဒေါ်ခင်မာ", "amount": "300,000",
             "tag": "Receipt with boss", "tag_key": "with_boss"}]}"""))
        assertEquals("2 loans match 20 Oct 2026 · any amount", found.matches)
        assertEquals(listOf(FoundLoan(12, "W-8", "Normal", "normal", "ဦးအောင်ကျော်", "455,000", "Active", "active"),
            FoundLoan(13, "W-9", "Small box", "small_box", "ဒေါ်ခင်မာ", "300,000", "Receipt with boss", "with_boss")), found.loans)
        val none = Found.parse(JSONObject("""{"matches": "", "loans": [], "problem": "No loan found for 20 Oct 2026 and 999,000.",
            "hint": "Check the date and amount on the first line of the receipt."}"""))
        assertEquals(Found("", emptyList(), "No loan found for 20 Oct 2026 and 999,000.",
            "Check the date and amount on the first line of the receipt."), none)
    }

    @Test
    fun theClosingSummaryIsReadOnlyFromANewerPcApp() { // 0.2.4
        val told = Summary.parse(JSONObject("""{"phone": "Boss's Samsung", "requests": [], "items": {"latest": 3, "new": []},
            "summary": {"id": 7, "line": "Today: collected 4,250,000 Ks · 12 items out · 2 receipts still with you",
            "warning": "3 items to fetch not marked Done · 1 count still open", "time": "6:00 PM"}}"""))
        assertEquals(Summary(7, "Today: collected 4,250,000 Ks · 12 items out · 2 receipts still with you",
            "3 items to fetch not marked Done · 1 count still open", "6:00 PM"), told)
        assertNull(Summary.parse(JSONObject("""{"requests": [], "summary": null}"""))) // none new
        assertNull(Summary.parse(JSONObject("""{"requests": [], "items": {"latest": 3, "new": []}}"""))) // an older PC app
    }

    @Test
    fun theTodayPageIsRead() { // 0.2.4
        val today = Today.parse(JSONObject("""{"today": "Fri 20 Nov 2026", "collected": "4,431,000", "nothing": false,
            "items_out": 13, "with_boss": 2, "not_done": 0, "open_counts": 0,
            "line": "Today: collected 4,431,000 Ks · 13 items out · 2 receipts still with you", "warning": "",
            "closing_time": "6:00 PM", "sent": true, "summary": "Closing summary sent at 6:00 PM.",
            "changed": "Changed after the summary at 6:00 PM",
            "said": "The summary said: collected 4,250,000 Ks · 12 items out"}"""))
        assertEquals(Today("Fri 20 Nov 2026", "4,431,000", false, 13, 2, 0, 0,
            "Today: collected 4,431,000 Ks · 13 items out · 2 receipts still with you", "", "6:00 PM", true,
            "Closing summary sent at 6:00 PM.", "Changed after the summary at 6:00 PM",
            "The summary said: collected 4,250,000 Ks · 12 items out"), today)
        val empty = Today.parse(JSONObject("""{"collected": "0", "nothing": true, "sent": false,
            "summary": "The closing summary goes at 6:00 PM.", "changed": "", "said": ""}"""))
        assertEquals(listOf(true, false, 0, "The closing summary goes at 6:00 PM.", ""),
            listOf(empty.nothing, empty.sent, empty.itemsOut, empty.summary, empty.changed))
    }
}
