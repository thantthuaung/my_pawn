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
class Saved(context: Context) {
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
            }
            val status = connection.responseCode
            val stream = if (status < 400) connection.inputStream else connection.errorStream
            val text = stream?.bufferedReader()?.use { it.readText() }.orEmpty()
            val data = if (text.isBlank()) JSONObject() else JSONObject(text)
            if (status == HttpURLConnection.HTTP_OK) return data
            throw LaptopError(data.optString("error", context.getString(R.string.error_refused)),
                notAPhone = data.optBoolean("not_a_phone"), wait = data.optInt("wait"))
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
    fun find(pin: String = saved.pin, port: Int = saved.port, known: List<String> = listOf(saved.address) + saved.addresses): String {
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
