// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.app.KeyguardManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import java.time.LocalDateTime
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.IntentFilter
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Build
import android.os.IBinder
import android.os.PowerManager
import android.os.SystemClock
import org.json.JSONObject

/**
 * The buzz (PHONE_APP_PLAN.md, B3): a switch in the app, off to start. While it is on, a
 * service waits on the shop's laptop over the Wi-Fi (no internet, no push service: the
 * laptop answers the moment the PC asks or an item comes out, or after 25 seconds, and it
 * asks again), and the phone buzzes with what the PC asks, or briefly for an item to fetch
 * (0.2.0), and (0.2.4) with the closing summary. It keeps one quiet notification while it runs.
 */
object Buzz {
    private const val LISTENING = "listening"
    private const val ASKS = "asks"
    private const val ITEMS = "items"
    private const val SUMMARY = "summary"
    const val LISTENING_ID = 1
    private const val ASK_ID = 2
    private const val SUMMARY_ID = 3
    private const val ITEM_ID = 100 // + the item's id: one notification for each
    const val PAGE = "page" // which page a tap opens
    const val PAGE_APPROVE = "approve"
    const val PAGE_ITEMS = "items"
    const val PAGE_TODAY = "today"
    const val NUDGE = "com.thantthuaung.pawnshop.boss.NUDGE" // 0.3.0: ask the laptop now (a page reached it again)

    /** The closing summary showing (its figures go back in when the phone is unlocked); none after a restart. */
    @Volatile private var summaryShown: Summary? = null

    private fun manager(context: Context) = context.getSystemService(NotificationManager::class.java)

    fun channels(context: Context) {
        manager(context).createNotificationChannels(listOf(
            NotificationChannel(LISTENING, context.getString(R.string.buzz_channel_listening), NotificationManager.IMPORTANCE_LOW)
                .apply { setShowBadge(false) },
            NotificationChannel(ASKS, context.getString(R.string.buzz_channel_asks), NotificationManager.IMPORTANCE_HIGH).apply {
                enableVibration(true)
                vibrationPattern = longArrayOf(0, 500, 250, 500, 250, 500)
            },
            NotificationChannel(ITEMS, context.getString(R.string.buzz_channel_items), NotificationManager.IMPORTANCE_HIGH).apply {
                enableVibration(true)
                vibrationPattern = longArrayOf(0, 250) // a short buzz
                lockscreenVisibility = Notification.VISIBILITY_PUBLIC
            },
            NotificationChannel(SUMMARY, context.getString(R.string.buzz_channel_summary), NotificationManager.IMPORTANCE_HIGH).apply {
                enableVibration(true)
                vibrationPattern = longArrayOf(0, 400, 200, 400) // two buzzes
                lockscreenVisibility = Notification.VISIBILITY_PRIVATE
            },
        ))
    }

    private fun open(context: Context, page: String = PAGE_ITEMS): PendingIntent = PendingIntent.getActivity(context,
        when (page) { PAGE_APPROVE -> 1; PAGE_TODAY -> 3; else -> 2 },
        Intent(context, MainActivity::class.java).putExtra(PAGE, page)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_NEW_TASK),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    fun listening(context: Context): Notification = Notification.Builder(context, LISTENING)
        .setSmallIcon(R.drawable.ic_notification)
        .setContentTitle(context.getString(R.string.buzz_listening))
        .setContentText(context.getString(when {
            Saved(context).isBackup -> R.string.buzz_listening_backup // the shop's backup phone: the copy, no buzz
            Saved(context).buzz -> R.string.buzz_listening_detail
            else -> R.string.buzz_listening_copy
        }))
        .setOngoing(true)
        .setContentIntent(open(context))
        .build()

    /**
     * The PC asks: the phone buzzes, and a tap opens the request. Only its kind ("Turn on the
     * special rate"): no customer's name or amount on the phone's screen (they show in the
     * app). Private: on a locked phone, Android shows only "The PC asks for your OK".
     */
    fun ask(context: Context, request: Waiting) {
        val locked = Notification.Builder(context, ASKS)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(context.getString(R.string.buzz_asks))
            .setContentText(context.getString(R.string.buzz_asks_locked))
            .build()
        manager(context).notify(ASK_ID, Notification.Builder(context, ASKS)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(context.getString(R.string.buzz_asks))
            .setContentText(request.kind)
            .setVisibility(Notification.VISIBILITY_PRIVATE)
            .setPublicVersion(locked)
            .setCategory(Notification.CATEGORY_REMINDER)
            .setAutoCancel(true)
            .setTimeoutAfter(request.seconds * 1000L)
            .setContentIntent(open(context, PAGE_APPROVE))
            .build())
    }

    /** "W-21 · Normal · Counting" (0.2.3: with its state; "W-21 · Normal" from an older PC app). */
    fun itemText(context: Context, line: FetchLine): String {
        val state = stateWords(line.state) ?: return context.getString(R.string.item_notify_text, line.code, line.type)
        return context.getString(R.string.item_notify_state, line.code, line.type, context.getString(state))
    }

    /** An item's state in words (a string's id), or null: none said (an older PC app). */
    fun stateWords(state: String): Int? = when (state) {
        FetchLine.COUNTING -> R.string.item_state_counting
        FetchLine.PAID -> R.string.item_state_paid
        FetchLine.CANCELLED -> R.string.item_state_cancelled
        else -> null
    }

    /**
     * An item came out at the Counter (0.2.3: sent to count, or paid), or its count was
     * cancelled: a short buzz, "Item to fetch · W-21 · Normal · Counting". Only the item number,
     * its type and its state, so the lock screen shows it as it is: no name, no amount. One
     * notification for each item: a cancelled count replaces its first.
     */
    fun item(context: Context, line: FetchLine) {
        manager(context).notify(ITEM_ID + line.id % 100_000, Notification.Builder(context, ITEMS)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(context.getString(R.string.item_notify_title))
            .setContentText(itemText(context, line))
            .setVisibility(Notification.VISIBILITY_PUBLIC)
            .setCategory(Notification.CATEGORY_REMINDER)
            .setAutoCancel(true)
            .setContentIntent(open(context, PAGE_ITEMS))
            .build())
    }

    /** Locked: the lock screen is up, or the screen is off (it locks). */
    fun locked(context: Context): Boolean = context.getSystemService(KeyguardManager::class.java).isKeyguardLocked ||
        !context.getSystemService(PowerManager::class.java).isInteractive

    /**
     * The closing summary (0.2.4): a buzz, and a tap opens the Today page. On a locked phone only
     * "Closing summary · tap to see": no amounts. The full line ("Today: collected 4,250,000 Ks · …",
     * and what is not done, if anything) only while the phone is unlocked: the service puts it in
     * when the phone is unlocked and takes it out when the screen goes off, whatever Android's own
     * lock-screen setting is ("show sensitive content" or not). A newer summary buzzes again.
     */
    fun summary(context: Context, summary: Summary) {
        if (!summary.keptAt(LocalDateTime.now()) && summary.expires.isNotEmpty()) return // past the next opening time
        summaryShown = summary
        manager(context).cancel(SUMMARY_ID) // a new one buzzes, even if the last is still showing
        showSummary(context, full = !locked(context), alert = true)
    }

    /** The summary, as it is showing, with its figures (unlocked) or without (locked): no buzz again. */
    fun summaryFor(context: Context, full: Boolean) {
        if (manager(context).activeNotifications.none { it.id == SUMMARY_ID }) return // swiped away, or its time is over
        if (summaryShown == null) summaryShown = Saved(context).summaryKept() // Android restarted the app meanwhile
        showSummary(context, full = full && summaryShown != null, alert = false)
    }

    private fun showSummary(context: Context, full: Boolean, alert: Boolean) {
        val hidden = Notification.Builder(context, SUMMARY)
            .setSmallIcon(R.drawable.ic_notification)
            .setContentTitle(context.getString(R.string.summary_notify_locked))
            .build()
        val builder = Notification.Builder(context, SUMMARY)
            .setSmallIcon(R.drawable.ic_notification)
            .setVisibility(Notification.VISIBILITY_PRIVATE)
            .setPublicVersion(hidden)
            .setCategory(Notification.CATEGORY_REMINDER)
            .setOnlyAlertOnce(!alert)
            .setAutoCancel(false) // 27 Nov 2026: it stays until he swipes it away himself ...
            .setContentIntent(open(context, PAGE_TODAY))
        val shown = summaryShown
        shown?.until()?.let { until -> // ... and goes at the next opening time at the latest
            val left = java.time.Duration.between(LocalDateTime.now(), until).toMillis()
            if (left <= 0) return manager(context).cancel(SUMMARY_ID)
            builder.setTimeoutAfter(left)
        }
        if (full && shown != null) {
            // 24 Nov 2026: and its notes (the last USB backup, the shop's backup phone)
            val text = (listOf(shown.line, shown.warning) + shown.notes.map { it.text }).filter { it.isNotEmpty() }.joinToString("\n")
            builder.setContentTitle(context.getString(R.string.summary_notify_title))
                .setContentText(shown.line)
                .setStyle(Notification.BigTextStyle().bigText(text))
        } else {
            builder.setContentTitle(context.getString(R.string.summary_notify_locked))
        }
        manager(context).notify(SUMMARY_ID, builder.build())
    }

    /** The summary's time is over (the next opening time), or the phone was removed. */
    fun clearSummary(context: Context) {
        manager(context).cancel(SUMMARY_ID)
    }

    /** The Items page is open: its notifications have done their job. */
    fun clearItems(context: Context) {
        manager(context).activeNotifications.filter { it.id >= ITEM_ID }.forEach { manager(context).cancel(it.id) }
    }

    fun clear(context: Context) = manager(context).cancel(ASK_ID)

    fun start(context: Context) {
        context.startForegroundService(Intent(context, BuzzService::class.java))
    }

    /** 24 Nov 2026: the background connection runs for the shop's backup phone always, for an approval phone
     * only while the buzz is on (it keeps no copy); else it stops. */
    fun startIfNeeded(context: Context) {
        if (Kinds.listens(Saved(context))) start(context) else stop(context)
    }

    /** 0.3.0: a page reached the laptop again: the background connection asks at once, not after its pause. */
    fun nudge(context: Context) {
        runCatching { context.startForegroundService(Intent(context, BuzzService::class.java).setAction(NUDGE)) }
    }

    fun stop(context: Context) {
        context.stopService(Intent(context, BuzzService::class.java))
        clear(context)
    }

    /** May it run with the screen off (Android's "Unrestricted" battery use)? */
    fun unrestricted(context: Context): Boolean =
        context.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(context.packageName)
}

class BuzzService : Service() {
    @Volatile private var running = false
    private var worker: Thread? = null

    /** 0.2.4: the closing summary's figures go in when the phone is unlocked, and out when the screen goes off. */
    private val lock = object : BroadcastReceiver() {
        override fun onReceive(context: Context, intent: Intent) {
            when (intent.action) {
                Intent.ACTION_SCREEN_OFF -> Buzz.summaryFor(context, full = false)
                Intent.ACTION_USER_PRESENT -> Buzz.summaryFor(context, full = true)
            }
        }
    }
    private var watching = false

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        Buzz.channels(this)
        startForeground(Buzz.LISTENING_ID, Buzz.listening(this), ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        if (!watching) {
            val screen = IntentFilter().apply {
                addAction(Intent.ACTION_SCREEN_OFF)
                addAction(Intent.ACTION_USER_PRESENT)
            }
            // Only Android itself sends these two (protected broadcasts)
            if (Build.VERSION.SDK_INT >= 33) registerReceiver(lock, screen, RECEIVER_EXPORTED) else registerReceiver(lock, screen)
            watching = true
        }
        if (network == null) watchWifi()
        if (!running) {
            running = true
            worker = Thread(::listen, "boss-ok-buzz").apply { start() }
        } else if (intent?.action == Buzz.NUDGE) {
            synchronized(wake) { wake.notifyAll() } // its pause cut short: it asks the laptop now
        }
        return START_STICKY
    }

    override fun onDestroy() {
        running = false
        synchronized(wake) { wake.notifyAll() }
        network?.let { runCatching { getSystemService(ConnectivityManager::class.java).unregisterNetworkCallback(it) } }
        network = null
        worker?.interrupt()
        if (watching) {
            unregisterReceiver(lock)
            watching = false
        }
        super.onDestroy()
    }

    private val wake = Object() // the loop's pause, cut short when the phone is back on a Wi-Fi
    private var network: ConnectivityManager.NetworkCallback? = null

    private fun appVersion(): Long = packageManager.getPackageInfo(packageName, 0).longVersionCode

    private fun rest(ms: Long): Boolean {
        synchronized(wake) {
            try {
                wake.wait(ms)
            } catch (stopped: InterruptedException) {
                return false
            }
        }
        return running
    }

    private fun listen() {
        val saved = Saved(this)
        val laptop = Laptop(this, saved)
        // 0.3.0: the copy of the records, on the shop's backup phone only (24 Nov 2026: an approval phone
        // keeps none); none if the encrypted store can't open on this phone (no secure key store)
        var store: CopyStore? = null
        var sync: CopySync? = null
        var seen = ""
        var items: Int? = null // the newest item it knows of: none yet (or an older PC app, with no items)
        var first = true // the first time it asks at once, to learn the newest item: no buzz for old ones
        var pause = 0L
        var lastFind = 0L
        var findEvery = FIND_FIRST_MS
        var copyLatest: Long? = null // the PC's newest change number, as its last answer said
        var copyPauseUntil = 0L // after a copy that failed: not again before this (no fast loop)
        var heardAt = SystemClock.elapsedRealtime() // 26 Nov 2026: the laptop last answered
        var forgotten = false // the item and request notifications gone after 5 minutes away (an approval phone)
        while (running) {
            if (!saved.isSetUp) return stopSelf()
            if (!Kinds.listens(saved)) return stopSelf() // an approval phone listens only while the buzz is on
            if (saved.isBackup && sync == null) {
                store = runCatching { Copies.get(this) }.getOrNull()
                sync = store?.let { CopySync(it, LaptopCopyLink(laptop), saved, appVersion()) }
            } else if (!saved.isBackup) {
                store = null
                sync = null
            }
            sync?.let { runCatching { it.expireIfDue() } }
            try {
                val resting = SystemClock.elapsedRealtime() < copyPauseUntil
                val copy = when {
                    sync == null -> ""
                    resting && copyLatest != null -> "&copy=$copyLatest" // what the PC has: the wait doesn't wake for it
                    else -> "&copy=${store?.state()?.change ?: -1}"
                }
                val path = "/app/wait?seen=$seen&summary=${saved.summarySeen}$copy" + when {
                    items != null -> "&items=$items"
                    first -> "&timeout=0"
                    else -> ""
                }
                val body = laptop.call("GET", path, timeoutMs = 5000, readMs = 35_000)
                if (Kinds.heard(this, saved, Kinds.of(body))) { // Admin changed this phone's kind: the next round as it
                    sync = null
                    store = null
                    Buzz.clear(this)
                    // its notification says what it does now
                    runCatching { getSystemService(NotificationManager::class.java).notify(Buzz.LISTENING_ID, Buzz.listening(this)) }
                    continue
                }
                val buzzing = saved.buzz && !saved.isBackup // the shop's backup phone never buzzes
                heardAt = SystemClock.elapsedRealtime()
                forgotten = false
                if (saved.isBackup) restoreCode(laptop, body)
                first = false
                pause = 0
                findEvery = FIND_FIRST_MS
                NewItems.parse(body)?.let { told ->
                    if (items != null && buzzing) told.new.forEach { Buzz.item(this, it) }
                    items = told.latest
                }
                // 0.2.4: today's closing summary, once (the laptop sends only one newer than the phone's)
                Summary.parse(body)?.takeIf { it.id > saved.summarySeen }?.let { summary ->
                    if (!saved.isBackup) saved.keptSummary = summary.toJson() // until the next opening time
                    if (buzzing) Buzz.summary(this, summary)
                    saved.summarySeen = summary.id
                }
                if (saved.keptSummary.isNotEmpty() && saved.summaryKept() == null) Buzz.clearSummary(this) // opening time
                val request = Waiting.list(body).firstOrNull()
                when {
                    request == null -> Buzz.clear(this)
                    request.id != seen -> {
                        if (buzzing) Buzz.ask(this, request)
                        seen = request.id
                    }
                }
                // 0.3.0: the copy follows the PC's changes (an older PC app says nothing about a copy)
                val info = body.optJSONObject("copy")
                if (info != null) { // 0.3.0: for the pages: the PC's newest number, its rules, its clock
                    saved.pcLatest = info.optLong("latest", -1L)
                    saved.pcRules = info.optInt("rules")
                    saved.pcClock = info.optString("now")
                }
                val copySync = sync
                if (copySync != null && info != null) {
                    copyLatest = info.optLong("latest")
                    if (SystemClock.elapsedRealtime() >= copyPauseUntil) {
                        try {
                            copySync.contact()
                            val pc = info.optString("pc")
                            copySync.catchUp(info.optLong("latest"), info.optString("generation"))
                            if (copySync.checkDue(pc)) copySync.check(pc)
                        } catch (error: LaptopError) {
                            if (error.notAPhone) throw error
                            copyPauseUntil = SystemClock.elapsedRealtime() + COPY_PAUSE_MS
                        } catch (error: Exception) { // a copy cut short or that doesn't add up: the old one stays in use
                            copyPauseUntil = SystemClock.elapsedRealtime() + COPY_PAUSE_MS
                        }
                    }
                }
            } catch (error: LaptopError) {
                if (error.notAPhone) { // removed on the PC: nothing to listen for, and the copy goes
                    saved.buzz = false
                    Buzz.clear(this)
                    runCatching { Copies.forget(this) }
                    return stopSelf()
                }
                // Not there (the shop closed, or the phone away from it): where it was, now and
                // then, and the whole Wi-Fi less and less often (it costs battery). Back on a
                // Wi-Fi: at once (0.3.0).
                if (!forgotten && Kinds.forgetDue(saved.isBackup, heardAt, SystemClock.elapsedRealtime())) {
                    Buzz.clear(this) // an approval phone keeps nothing: away 5 minutes, its item and request notifications go
                    Buzz.clearItems(this)
                    forgotten = true
                }
                if (error.unreachable && SystemClock.elapsedRealtime() - lastFind > findEvery) {
                    lastFind = SystemClock.elapsedRealtime()
                    try { laptop.find(); continue } catch (ignored: LaptopError) { }
                    findEvery = (findEvery * 2).coerceAtMost(FIND_LONGEST_MS)
                }
                pause = (pause * 2).coerceIn(5_000L, PAUSE_LONGEST_MS)
                if (!rest(pause)) return
            }
        }
    }

    /**
     * 24 Nov 2026: the restore code the boss chose on the PC (kept as its keyed fingerprint only, then the
     * laptop is told, and forgets it), and the wrong restore codes typed here, told to the laptop (History).
     */
    private fun restoreCode(laptop: Laptop, body: JSONObject) {
        val guard = RestoreCodes.guard(this)
        body.optJSONObject("restore_code")?.let { new ->
            val code = new.optString("code")
            if (code.length >= 8 && runCatching { guard.set(code) }.isSuccess) {
                runCatching { laptop.call("POST", "/app/restore-code/taken", JSONObject().put("id", new.optLong("id"))) }
            }
        }
        val reports = guard.reports()
        if (reports.length() > 0) {
            runCatching { laptop.call("POST", "/app/restore-code/wrong", JSONObject().put("tries", reports)) }
                .onSuccess { guard.reported(reports.length()) }
        }
    }

    /** Back on a Wi-Fi: the loop tries the laptop at once, where it was and then on this Wi-Fi. */
    private fun watchWifi() {
        val manager = getSystemService(ConnectivityManager::class.java)
        val callback = object : ConnectivityManager.NetworkCallback() {
            override fun onAvailable(net: Network) {
                synchronized(wake) { wake.notifyAll() }
            }
        }
        val wifi = NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_WIFI).build()
        runCatching { manager.registerNetworkCallback(wifi, callback) }.onSuccess { network = callback }
    }

    private companion object {
        const val COPY_PAUSE_MS = 60_000L // a copy that failed: tried again a minute later
        const val FIND_FIRST_MS = 10 * 60_000L // then 20, 40, 60 minutes while it is not found
        const val FIND_LONGEST_MS = 60 * 60_000L
        const val PAUSE_LONGEST_MS = 5 * 60_000L // between tries where it was
    }
}

/** After the phone restarts, or Boss OK is updated: the connection to the laptop (the copy, and the buzz if it is on) again. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (Saved(context).isSetUp) Buzz.startIfNeeded(context)
    }
}

/** The copy's questions to the laptop (API 5), over the phone link. */
class LaptopCopyLink(private val laptop: Laptop) : CopyLink {
    private fun enc(text: String) = java.net.URLEncoder.encode(text, "UTF-8")

    override fun changes(after: Long, generation: String, limit: Int): JSONObject =
        laptop.call("GET", "/app/copy/changes?after=$after&generation=${enc(generation)}&limit=$limit", readMs = 30_000)

    override fun full(reason: String, had: CopyStore.State?, newest: String): ByteArray = laptop.download(
        "/app/copy/full?reason=$reason" + (had?.let { "&had=${it.change}&generation=${enc(it.generation)}&newest=${enc(newest)}" } ?: ""))

    override fun fingerprint(change: Long, mine: String): JSONObject =
        laptop.call("GET", "/app/copy/fingerprint?change=$change&mine=$mine", readMs = 60_000)

    override fun deleted(on: String, reason: String) {
        laptop.call("POST", "/app/copy/deleted", JSONObject().put("on", on).put("reason", reason))
    }
}
