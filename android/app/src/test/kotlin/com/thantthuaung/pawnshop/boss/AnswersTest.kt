// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Assert.fail
import org.junit.Test
import java.time.LocalDate

/**
 * Boss OK 0.3.0: the phone's answers from its copy (Answers) are the laptop's, word for word.
 * tests/shared/ has a made-up shop's full copy, as a phone gets it, with every kind of loan
 * and item, and the PC's own answers on it (pawnshop/phone/app_storage.py) on three days: Look
 * up by item number and by the first line, a loan with today's total, Items to fetch, an item,
 * and Today. The phone must give exactly the same.
 */
class AnswersTest {
    private val expected = Shared.json("copy_answers.json")
    private val copy = Shared.copy("copy_case.copy.gz")
    private val answers = Answers(Shared.rows(copy))

    @Test
    fun everyAnswerFromTheCopyIsThePcs() {
        val cases = expected.getJSONArray("cases")
        val wrong = mutableListOf<String>()
        for (i in 0 until cases.length()) {
            val case = cases.getJSONObject(i)
            val today = LocalDate.parse(case.getString("now").substring(0, 10))
            val got: JSONObject? = when (case.getString("call")) {
                "lookup" -> answers.lookup(case.getString("typed"), today)
                "find" -> answers.find(LocalDate.parse(case.getString("date")),
                    if (case.isNull("amount")) null else case.getLong("amount"))
                "loan" -> answers.loan(case.getLong("id"), today)
                "items" -> answers.items(today)
                "item" -> answers.item(case.getLong("id"))
                "today" -> answers.today(today)
                else -> error("unknown call ${case.getString("call")}")
            }
            val want = case.opt("answer")
            val same = canon(want) == canon(got)
            if (!same) wrong += "${case.getString("call")} ${case.optString("typed", case.optString("id", case.optString("date")))}" +
                " on ${case.getString("now")}:\n  the PC: $want\n  phone:  $got"
        }
        if (wrong.isNotEmpty()) fail("${wrong.size} of ${cases.length()} answers differ:\n" + wrong.take(8).joinToString("\n"))
        assertTrue(cases.length() > 100)
    }

    /** An answer as plain values, so two can be compared whatever order and number type: maps, lists, numbers, text. */
    private fun canon(value: Any?): Any? = when {
        value == null || value == JSONObject.NULL -> null
        value is JSONObject -> value.keys().asSequence().toList().sorted().associateWith { canon(value.get(it)) }
        value is JSONArray -> (0 until value.length()).map { canon(value.get(it)) }
        value is Number -> java.math.BigDecimal(value.toString()).stripTrailingZeros()
        else -> value
    }

    @Test
    fun theCopyIsWhatThePcSent() {
        val rows = Shared.rows(copy)
        assertEquals(19L, rows.query("SELECT COUNT(*) AS n FROM loans").first()["n"]) // B-1, B-2, W-1 … W-17
        // Stage 6: W-17's redeem was taken on paper the day before and entered later: in the copy, marked
        assertEquals(1L, rows.query("SELECT COUNT(*) AS n FROM transactions WHERE paper_entered_at IS NOT NULL").first()["n"])
        // Spec 3.15: W-15's redeem and W-16's renewal were cancelled: kept in the copy, crossed out, in no total
        assertEquals(2L, rows.query("SELECT COUNT(*) AS n FROM transactions WHERE cancelled_at IS NOT NULL").first()["n"])
        assertTrue(rows.query("SELECT key FROM settings").none { it["key"] in listOf("password_hash", "phones", "phone_laptop_key") })
    }
}
