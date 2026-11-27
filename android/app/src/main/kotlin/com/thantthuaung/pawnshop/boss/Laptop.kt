// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.annotation.SuppressLint
import android.content.Context
import android.content.SharedPreferences
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.Inet4Address
import java.net.InetSocketAddress
import java.net.Socket
import java.net.URL
import java.security.cert.CertificateException
import java.security.cert.X509Certificate
import java.util.concurrent.Callable
import java.util.concurrent.ExecutorCompletionService
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import javax.net.ssl.HostnameVerifier
import javax.net.ssl.HttpsURLConnection
import javax.net.ssl.SSLContext
import javax.net.ssl.SSLSocketFactory
import javax.net.ssl.X509TrustManager

/** Why a call to the laptop did not work, in words for the boss. */
class LaptopError(message: String, val notAPhone: Boolean = false, val wait: Int = 0,
                  val unreachable: Boolean = false) : Exception(message)

/** What the app keeps (only on this phone: nothing goes to a backup, see AndroidManifest.xml). */
class Saved(context: Context) : CopyMarks {
    private val prefs: SharedPreferences = context.getSharedPreferences("boss", Context.MODE_PRIVATE)

    var token: String? get() = prefs.getString("token", null); set(v) = prefs.edit().putString("token", v).apply()
    var pin: String get() = prefs.getString("pin", "") ?: ""; set(v) = prefs.edit().putString("pin", v).apply()
    var port: Int get() = prefs.getInt("port", 8443); set(v) = prefs.edit().putInt("port", v).apply()
    var address: String get() = prefs.getString("address", "") ?: ""; set(v) = prefs.edit().putString("address", v).apply()
    var addresses: List<String>
        get() = (prefs.getString("addresses", "") ?: "").split(',').filter { it.isNotBlank() }
        set(v) = prefs.edit().putString("addresses", v.distinct().joinToString(",")).apply()
    var computer: String get() = prefs.getString("computer", "") ?: ""; set(v) = prefs.edit().putString("computer", v).apply()
    var phoneName: String get() = prefs.getString("phone", "") ?: ""; set(v) = prefs.edit().putString("phone", v).apply()
    var buzz: Boolean get() = prefs.getBoolean("buzz", false); set(v) = prefs.edit().putBoolean("buzz", v).apply()
    /** The newest closing summary this phone has buzzed with (0.2.4): the laptop sends only a newer one. */
    var summarySeen: Long get() = prefs.getLong("summary", 0L); set(v) = prefs.edit().putLong("summary", v).apply()

    /**
     * 27 Nov 2026: the closing summary last sent to this approval phone (its totals and lines, no customer's
     * name), until the next opening time: Today shows it while the laptop isn't connected.
     */
    var keptSummary: String get() = prefs.getString("kept_summary", "") ?: ""; set(v) = prefs.edit().putString("kept_summary", v).apply()

    /** The kept summary, if it is still before the next opening time (one after it is deleted). */
    fun summaryKept(now: java.time.LocalDateTime = java.time.LocalDateTime.now()): Summary? {
        val kept = Summary.fromJson(keptSummary) ?: return null
        if (kept.keptAt(now)) return kept
        keptSummary = ""
        return null
    }

    // 0.3.0: the copy of the records (CopySync): when the laptop last answered, the last full check, …
    private fun text(key: String) = prefs.getString(key, "") ?: ""
    override var contactAt: String get() = text("copy_contact"); set(v) = prefs.edit().putString("copy_contact", v).apply()
    override var caughtUpAt: String get() = text("copy_caught_up"); set(v) = prefs.edit().putString("copy_caught_up", v).apply()
    override var checkedAt: String get() = text("copy_checked"); set(v) = prefs.edit().putString("copy_checked", v).apply()
    override var checkOk: Boolean get() = prefs.getBoolean("copy_check_ok", false); set(v) = prefs.edit().putBoolean("copy_check_ok", v).apply()
    override var checkedApp: Long get() = prefs.getLong("copy_checked_app", 0L); set(v) = prefs.edit().putLong("copy_checked_app", v).apply()
    override var checkedPc: String get() = text("copy_checked_pc"); set(v) = prefs.edit().putString("copy_checked_pc", v).apply()
    override var deletedOn: String get() = text("copy_deleted_on"); set(v) = prefs.edit().putString("copy_deleted_on", v).apply()

    // What the laptop last said of its copy (the service writes it; the pages read it): its newest change
    // number (-1 not known), its rules' version, and its clock (the phone checks its own date against it)
    var pcLatest: Long get() = prefs.getLong("copy_pc_latest", -1L); set(v) = prefs.edit().putLong("copy_pc_latest", v).apply()
    var pcRules: Int get() = prefs.getInt("copy_pc_rules", 0); set(v) = prefs.edit().putInt("copy_pc_rules", v).apply()
    var pcClock: String get() = text("copy_pc_clock"); set(v) = prefs.edit().putString("copy_pc_clock", v).apply()

    /** 24 Nov 2026: an approval phone or the shop's backup phone (Kinds), as the laptop last said. */
    var kind: String get() = prefs.getString("kind", Kinds.APPROVAL) ?: Kinds.APPROVAL; set(v) = prefs.edit().putString("kind", v).apply()
    var kindHeard: Boolean get() = prefs.getBoolean("kind_heard", false); set(v) = prefs.edit().putBoolean("kind_heard", v).apply()
    val isBackup: Boolean get() = kind == Kinds.BACKUP

    val isSetUp: Boolean get() = !token.isNullOrEmpty() && pin.isNotEmpty()

    /** This phone is no longer added (removed on the PC, or set up again). */
    fun forget() {
        val name = phoneName
        prefs.edit().clear().apply()
        phoneName = name
    }
}

/** The shop Wi-Fi: the app's calls go over it even when it has no internet (Android would send them to mobile data). */
object Net {
    private fun manager(context: Context) = context.getSystemService(ConnectivityManager::class.java)

    @Suppress("DEPRECATION") // allNetworks: the one way to find a Wi-Fi network that is not the default one
    fun wifi(context: Context): Network? {
        val cm = manager(context)
        return cm.allNetworks.firstOrNull { cm.getNetworkCapabilities(it)?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) == true }
    }

    /** This phone's own address on the Wi-Fi (or on the network it has), for looking for the laptop. */
    fun ownAddress(context: Context): String? {
        val cm = manager(context)
        val network = wifi(context) ?: cm.activeNetwork ?: return null
        return cm.getLinkProperties(network)?.linkAddresses
            ?.map { it.address }?.firstOrNull { it is Inet4Address && !it.isLoopbackAddress }?.hostAddress
    }
}

/** HTTPS that trusts only the laptop whose key has the pin from Admin's QR code. */
@SuppressLint("CustomX509TrustManager") // a pin, not "trust everything": anything else is refused
internal class PinTrust(private val pin: String) : X509TrustManager {
    override fun checkServerTrusted(chain: Array<out X509Certificate>?, authType: String?) {
        val leaf = chain?.firstOrNull() ?: throw CertificateException("no certificate")
        if (Protocol.pin(leaf.publicKey.encoded) != pin) throw CertificateException("not the shop's laptop")
    }

    override fun checkClientTrusted(chain: Array<out X509Certificate>?, authType: String?) =
        throw CertificateException("not for clients")

    override fun getAcceptedIssuers(): Array<X509Certificate> = emptyArray()
}

/** The pin is the check, not a name or an address in the laptop's certificate (it may have changed). */
@SuppressLint("BadHostnameVerifier")
private val ANY_NAME = HostnameVerifier { _, _ -> true }

class Laptop(private val context: Context, private val saved: Saved) {
    private fun factory(pin: String): SSLSocketFactory =
        SSLContext.getInstance("TLS").apply { init(null, arrayOf(PinTrust(pin)), null) }.socketFactory

    /** One call to the laptop at `address` (null: where it was last). */
    fun call(method: String, path: String, body: JSONObject? = null, address: String? = null, pin: String = saved.pin,
             port: Int = saved.port, token: String? = saved.token, timeoutMs: Int = 4000, readMs: Int = 10_000): JSONObject {
        val (status, bytes) = exchange(method, path, body, address, pin, port, token, timeoutMs, readMs)
        val text = String(bytes, Charsets.UTF_8)
        val data = if (text.isBlank()) JSONObject() else JSONObject(text)
        if (status == HttpURLConnection.HTTP_OK) return data
        throw LaptopError(data.optString("error", context.getString(R.string.error_refused)),
            notAPhone = data.optBoolean("not_a_phone"), wait = data.optInt("wait"))
    }

    /** 0.3.0: a download, as it comes (a fresh full copy of the records: gzip). */
    fun download(path: String, readMs: Int = 120_000): ByteArray {
        val (status, bytes) = exchange("GET", path, null, null, saved.pin, saved.port, saved.token, 5000, readMs)
        if (status == HttpURLConnection.HTTP_OK) return bytes
        val data = runCatching { JSONObject(String(bytes, Charsets.UTF_8)) }.getOrDefault(JSONObject())
        throw LaptopError(data.optString("error", context.getString(R.string.error_refused)),
            notAPhone = data.optBoolean("not_a_phone"), wait = data.optInt("wait"))
    }

    /** 0.3.0: a copy of the records sent to a PC being restored (gzip, as it is), to the laptop at `address` with `pin`. */
    fun upload(path: String, data: ByteArray, address: String, pin: String, port: Int): JSONObject {
        val (status, bytes) = exchange("POST", path, null, address, pin, port, null, 5000, 120_000, data)
        val answer = runCatching { JSONObject(String(bytes, Charsets.UTF_8)) }.getOrDefault(JSONObject())
        if (status == HttpURLConnection.HTTP_OK) return answer
        throw LaptopError(answer.optString("error", context.getString(R.string.error_refused)))
    }

    private fun exchange(method: String, path: String, body: JSONObject?, address: String?, pin: String, port: Int,
                         token: String?, timeoutMs: Int, readMs: Int, data: ByteArray? = null): Pair<Int, ByteArray> {
        val host = address ?: saved.address
        if (host.isEmpty()) throw LaptopError(context.getString(R.string.error_no_address), unreachable = true)
        val url = URL("https", host, port, path)
        val connection = try {
            (Net.wifi(context)?.openConnection(url) ?: url.openConnection()) as HttpsURLConnection
        } catch (error: IOException) {
            throw LaptopError(context.getString(R.string.error_unreachable), unreachable = true)
        }
        try {
            connection.sslSocketFactory = factory(pin)
            connection.hostnameVerifier = ANY_NAME
            connection.connectTimeout = timeoutMs
            connection.readTimeout = maxOf(timeoutMs, readMs)
            connection.useCaches = false
            connection.requestMethod = method
            connection.setRequestProperty("Content-Type", "application/json")
            if (token != null) connection.setRequestProperty("Authorization", "Bearer $token")
            if (body != null) {
                connection.doOutput = true
                connection.outputStream.use { it.write(body.toString().toByteArray()) }
            } else if (data != null) {
                connection.doOutput = true
                connection.setRequestProperty("Content-Type", "application/gzip")
                connection.setFixedLengthStreamingMode(data.size)
                connection.outputStream.use { it.write(data) }
            }
            val status = connection.responseCode
            val stream = if (status < 400) connection.inputStream else connection.errorStream
            return status to (stream?.use { it.readBytes() } ?: ByteArray(0))
        } catch (error: IOException) {
            throw LaptopError(context.getString(R.string.error_unreachable), unreachable = true)
        } finally {
            connection.disconnect()
        }
    }

    /** Is the shop's laptop (by its key's pin) at `address`? */
    fun isThere(address: String, pin: String = saved.pin, port: Int = saved.port): Boolean = try {
        call("GET", "/app/hello", address = address, pin = pin, port = port, token = null, timeoutMs = 1500)
            .optString("app") == "pawnshop"
    } catch (error: LaptopError) {
        false
    }

    /**
     * Where the laptop is now: where it was, the other addresses it has had, else every other
     * address on this Wi-Fi. Only a laptop with the right key counts. Saved for next time.
     */
    fun find(pin: String = saved.pin, port: Int = saved.port, known: List<String> = listOf(saved.address) + saved.addresses,
             keep: Boolean = true): String {
        val remember = { found: String -> if (keep) remember(found) else found } // 0.3.0: a PC being restored isn't this phone's laptop yet
        known.filter { it.isNotEmpty() }.distinct().firstOrNull { isThere(it, pin, port) }?.let { return remember(it) }
        val own = Net.ownAddress(context) ?: throw LaptopError(context.getString(R.string.error_no_wifi), unreachable = true)
        val pool = Executors.newFixedThreadPool(32)
        try {
            val open = ExecutorCompletionService<String?>(pool)
            val candidates = Protocol.neighbours(own)
            candidates.forEach { candidate -> open.submit(Callable { if (portOpen(candidate, port)) candidate else null }) }
            repeat(candidates.size) {
                val found = open.poll(10, TimeUnit.SECONDS)?.get() ?: return@repeat
                if (isThere(found, pin, port)) return remember(found)
            }
        } finally {
            pool.shutdownNow()
        }
        throw LaptopError(context.getString(R.string.error_not_found), unreachable = true)
    }

    private fun portOpen(address: String, port: Int): Boolean = try {
        val socket = Socket()
        Net.wifi(context)?.bindSocket(socket)
        socket.use { it.connect(InetSocketAddress(address, port), 400) }
        true
    } catch (error: IOException) {
        false
    }

    private fun remember(address: String): String {
        saved.address = address
        saved.addresses = listOf(address) + saved.addresses
        return address
    }

    /** A call where the laptop is, looking for it again if it is not there any more. */
    fun reach(method: String, path: String, body: JSONObject? = null): JSONObject = try {
        call(method, path, body)
    } catch (error: LaptopError) {
        if (!error.unreachable) throw error
        call(method, path, body, address = find())
    }
}
