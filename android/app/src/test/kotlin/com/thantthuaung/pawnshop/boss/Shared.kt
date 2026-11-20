// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.sql.Connection
import java.sql.DriverManager
import java.util.zip.GZIPInputStream

/**
 * The cases the PC and the phone both pass (tests/shared/, made by the PC's
 * scripts/make_shared_cases.py), and a copy of the records read with SQLite on the Mac
 * (sqlite-jdbc, for the tests only; on the phone the copy is its own encrypted database).
 */
object Shared {
    val folder: File = File(System.getProperty("boss.shared") ?: error("boss.shared is not set (android/app/build.gradle.kts)"))

    fun json(name: String): JSONObject = JSONObject(File(folder, name).readText())

    fun lines(name: String): Sequence<String> =
        GZIPInputStream(File(folder, name).inputStream()).bufferedReader(Charsets.UTF_8).lineSequence().filter { it.isNotEmpty() }

    /** A phone's copy from a full copy (JSON lines: the header, every row, the end line), in memory. */
    fun copy(name: String): Connection {
        val conn = DriverManager.getConnection("jdbc:sqlite::memory:")
        val all = lines(name).toList()
        val header = JSONObject(all.first())
        val tables = header.getJSONArray("tables")
        val columns = mutableMapOf<String, List<String>>()
        for (i in 0 until tables.length()) {
            val table = tables.getJSONObject(i)
            val cols = table.getJSONArray("columns").let { list -> (0 until list.length()).map { list.getString(it) } }
            columns[table.getString("name")] = cols
            conn.createStatement().use { it.execute("CREATE TABLE \"${table.getString("name")}\" (${cols.joinToString(", ") { c -> "\"$c\"" }})") }
        }
        conn.autoCommit = false
        for (line in all.drop(1)) {
            if (line.startsWith("{")) break // the end line
            val row = JSONArray(line)
            val table = row.getString(0)
            val cols = columns.getValue(table)
            val sql = "INSERT INTO \"$table\" (rowid, ${cols.joinToString(", ") { "\"$it\"" }}) VALUES (?${", ?".repeat(cols.size)})"
            conn.prepareStatement(sql).use { st ->
                for (i in 1 until row.length()) {
                    val value = row.get(i)
                    if (value == JSONObject.NULL) st.setObject(i, null) else st.setObject(i, value)
                }
                st.executeUpdate()
            }
        }
        conn.commit()
        conn.autoCommit = true
        return conn
    }

    /** The copy read as Answers reads the phone's own (values: Long, String or null). */
    fun rows(conn: Connection) = Rows { sql, args ->
        conn.prepareStatement(sql).use { st ->
            args.forEachIndexed { i, value -> st.setObject(i + 1, value) }
            st.executeQuery().use { rs ->
                val meta = rs.metaData
                val found = mutableListOf<Map<String, Any?>>()
                while (rs.next()) {
                    found += (1..meta.columnCount).associate { i ->
                        meta.getColumnLabel(i) to when (val value = rs.getObject(i)) {
                            is Int -> value.toLong()
                            else -> value
                        }
                    }
                }
                found
            }
        }
    }
}
