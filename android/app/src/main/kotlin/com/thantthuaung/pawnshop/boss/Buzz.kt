// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.os.IBinder
import android.os.PowerManager
import android.os.SystemClock

/**
 * The buzz (PHONE_APP_PLAN.md, B3): a switch in the app, off to start. While it is on, a
 * service waits on the shop's laptop over the Wi-Fi (no internet, no push service: the
 * laptop answers the moment the PC asks or an item comes out, or after 25 seconds, and it
 * asks again), and the phone buzzes with what the PC asks, or briefly for an item to fetch
 * (0.2.0). It keeps one quiet notification while it runs.
 */
object Buzz {
    private const val LISTENING = "listening"
    private const val ASKS = "asks"
    private const val ITEMS = "items"
    const val LISTENING_ID = 1
    private const val ASK_ID = 2
    private const val ITEM_ID = 100 // + the item's id: one notification for each
    const val PAGE = "page" // which page a tap opens
    const val PAGE_APPROVE = "approve"
    const val PAGE_ITEMS = "items"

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
        ))
    }

    private fun open(context: Context, page: String = PAGE_ITEMS): PendingIntent = PendingIntent.getActivity(context,
        if (page == PAGE_APPROVE) 1 else 2,
        Intent(context, MainActivity::class.java).putExtra(PAGE, page)
            .addFlags(Intent.FLAG_ACTIVITY_SINGLE_TOP or Intent.FLAG_ACTIVITY_NEW_TASK),
        PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    fun listening(context: Context): Notification = Notification.Builder(context, LISTENING)
        .setSmallIcon(R.drawable.ic_notification)
        .setContentTitle(context.getString(R.string.buzz_listening))
        .setContentText(context.getString(R.string.buzz_listening_detail))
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

    /** The Items page is open: its notifications have done their job. */
    fun clearItems(context: Context) {
        manager(context).activeNotifications.filter { it.id >= ITEM_ID }.forEach { manager(context).cancel(it.id) }
    }

    fun clear(context: Context) = manager(context).cancel(ASK_ID)

    fun start(context: Context) {
        context.startForegroundService(Intent(context, BuzzService::class.java))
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

    override fun onBind(intent: Intent?): IBinder? = null

    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        Buzz.channels(this)
        startForeground(Buzz.LISTENING_ID, Buzz.listening(this), ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE)
        if (!running) {
            running = true
            worker = Thread(::listen, "boss-ok-buzz").apply { start() }
        }
        return START_STICKY
    }

    override fun onDestroy() {
        running = false
        worker?.interrupt()
        super.onDestroy()
    }

    private fun listen() {
        val saved = Saved(this)
        val laptop = Laptop(this, saved)
        var seen = ""
        var items: Int? = null // the newest item it knows of: none yet (or an older PC app, with no items)
        var first = true // the first time it asks at once, to learn the newest item: no buzz for old ones
        var pause = 0L
        var lastFind = 0L
        var findEvery = FIND_FIRST_MS
        while (running) {
            if (!saved.isSetUp || !saved.buzz) return stopSelf()
            try {
                val path = "/app/wait?seen=$seen" + when {
                    items != null -> "&items=$items"
                    first -> "&timeout=0"
                    else -> ""
                }
                val body = laptop.call("GET", path, timeoutMs = 5000, readMs = 35_000)
                first = false
                pause = 0
                findEvery = FIND_FIRST_MS
                NewItems.parse(body)?.let { told ->
                    if (items != null) told.new.forEach { Buzz.item(this, it) }
                    items = told.latest
                }
                val request = Waiting.list(body).firstOrNull()
                when {
                    request == null -> Buzz.clear(this)
                    request.id != seen -> {
                        Buzz.ask(this, request)
                        seen = request.id
                    }
                }
            } catch (error: LaptopError) {
                if (error.notAPhone) { // removed on the PC: nothing to listen for
                    saved.buzz = false
                    Buzz.clear(this)
                    return stopSelf()
                }
                // Not there (the shop closed, or the phone away from it): where it was, now and
                // then, and the whole Wi-Fi less and less often (it costs battery).
                if (error.unreachable && SystemClock.elapsedRealtime() - lastFind > findEvery) {
                    lastFind = SystemClock.elapsedRealtime()
                    try { laptop.find(); continue } catch (ignored: LaptopError) { }
                    findEvery = (findEvery * 2).coerceAtMost(FIND_LONGEST_MS)
                }
                pause = (pause * 2).coerceIn(5_000L, PAUSE_LONGEST_MS)
                try { Thread.sleep(pause) } catch (stopped: InterruptedException) { return }
            }
        }
    }

    private companion object {
        const val FIND_FIRST_MS = 10 * 60_000L // then 20, 40, 60 minutes while it is not found
        const val FIND_LONGEST_MS = 60 * 60_000L
        const val PAUSE_LONGEST_MS = 5 * 60_000L // between tries where it was
    }
}

/** After the phone restarts, or Boss OK is updated: the buzz goes on again if it was on. */
class BootReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        val saved = Saved(context)
        if (saved.buzz && saved.isSetUp) Buzz.start(context)
    }
}
