// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.Manifest
import android.app.AlertDialog
import android.app.DatePickerDialog
import android.app.KeyguardManager
import android.content.DialogInterface
import android.content.Intent
import android.net.Uri
import android.content.pm.ApplicationInfo
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.hardware.biometrics.BiometricManager
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.provider.Settings
import android.text.Editable
import android.text.InputType
import android.text.TextWatcher
import android.text.method.DigitsKeyListener
import android.view.Gravity
import android.view.KeyEvent
import android.view.HapticFeedbackConstants
import android.view.View
import android.view.ViewTreeObserver
import android.view.WindowManager
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.view.animation.PathInterpolator
import android.view.inputmethod.EditorInfo
import android.view.inputmethod.InputMethodManager
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.Switch
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import androidx.swiperefreshlayout.widget.SwipeRefreshLayout
import org.json.JSONObject
import java.io.ByteArrayOutputStream
import java.net.URLEncoder
import java.security.SecureRandom
import java.text.SimpleDateFormat
import java.time.LocalDate
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter
import java.util.Locale
import java.util.concurrent.Executors

/**
 * Boss OK (PHONE_APP_PLAN.md): set up by scanning Admin's QR code once. Then pages, with a
 * bottom bar (0.2.0): Items (the items to fetch, the first page), Approve (the request the
 * PC is waiting for, with Approve, Use password and Refuse; a red badge, and a red bar on
 * every page, while it waits), Look up (a loan by its item number) and More (the recent
 * OKs, the boss password, the buzz, this phone).
 */
class MainActivity : ComponentActivity() {
    private enum class Screen { SETUP, SCAN, ADDING, ITEMS, ITEM, APPROVE, LOOKUP, LOAN, MORE, PASSWORD, HISTORY, CHANGE_PASSWORD, ABOUT,
        TODAY, RESTORE, RESTORE_WAIT }

    private lateinit var ui: Ui
    private lateinit var saved: Saved
    private lateinit var laptop: Laptop
    private val io = Executors.newSingleThreadExecutor()
    private val items = Executors.newSingleThreadExecutor() // the list's own line: Done answers at once
    private val main = Handler(Looper.getMainLooper())
    private lateinit var root: FrameLayout
    private var screen = Screen.ITEMS
    private var insetTop = 0
    private var keyboard = false // the phone's keyboard is up
    private var resumed = false
    private var scanner: Scanner? = null
    private var scroll: ScrollView? = null // the page's, to keep its place
    private var askBar: View? = null // the red bar: the PC asks for an OK
    private var badge: View? = null // ... and Approve's red dot in the bottom bar

    // What the Approve page shows, kept between polls.
    private var waiting: Waiting? = null
    private var heardAt = SystemClock.elapsedRealtime() // the laptop last answered (26 Nov 2026: an approval phone forgets after 5 minutes)
    private var waitingRead = 0L // when its seconds were read (SystemClock.elapsedRealtime)
    private var result: Pair<String, Boolean>? = null // what the last answer did
    private var status: Pair<String, Boolean?> = "" to null // the line about the laptop
    private var countdown: TextView? = null
    private var fetching = false
    private var lastFetch = 0L
    private var lastFind = 0L

    // What the Items page shows (0.2.0).
    private var list: FetchList? = null
    private var listProblem: String? = null
    private var listOld = false // the PC's app has no items yet
    private var listFetching = false
    private var lastList = 0L
    private var item: FetchDetail? = null
    private var itemId = 0

    // 0.3.0: the copy of the records: the pages answer from it while the laptop isn't connected.
    // 24 Nov 2026: on the shop's backup phone only; an approval phone keeps no copy (and never makes one).
    @Volatile private var offlineOf: Pair<CopyStore, Offline>? = null
    private val offline: Offline? get() {
        if (!saved.isBackup) return null
        val store = runCatching { Copies.get(this) }.getOrNull() ?: return null
        offlineOf?.takeIf { it.first === store }?.let { return it.second }
        return Offline(store).also { offlineOf = store to it }
    }
    private var listFromCopy = false
    private var itemFromCopy = false
    private var lookupFromCopy = false // Look up's answer (a loan, the loans of a first line) came from the copy
    private var todayFromCopy = false
    private var totalsBlocked: Offline.Blocked? = null // why the phone's own totals are left out, if they are

    // What the Today page shows (0.2.4), kept between polls.
    private var todayData: Today? = null
    private var todayProblem: String? = null
    private var todayOld = false // the PC's app has no Today page yet
    private var todayAway = false // 27 Nov 2026: the laptop can't be reached (Today then shows the summary kept)
    private var todayFetching = false
    private var lastToday = 0L

    // What the Look up page shows.
    private var lookupTyped = ""
    private var lookup: Lookup? = null
    private var lookupProblem: String? = null

    private val askCamera = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) showScan(scanForRestore)
        else if (scanForRestore) showRestore(getString(R.string.setup_camera_refused))
        else showSetup(getString(R.string.setup_camera_refused))
    }

    private val askNotify = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) buzzOn() else {
            saved.buzz = false
            result = getString(R.string.buzz_notify_refused) to false
            showMore()
        }
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        ui = Ui(this)
        saved = Saved(this)
        laptop = Laptop(this, saved)
        root = FrameLayout(this).apply { setBackgroundColor(ui.color(R.color.page)) }
        root.setOnApplyWindowInsetsListener { view, insets ->
            val bars = insets.getInsets(WindowInsets.Type.systemBars() or WindowInsets.Type.ime())
            insetTop = bars.top
            view.setPadding(bars.left, 0, bars.right, bars.bottom)
            root.findViewWithTag<View>(HEADER)?.let { padHeader(it) }
            // The floating bar steps aside while the keyboard is up: above it, it would cover the page
            keyboard = insets.isVisible(WindowInsets.Type.ime())
            tabBar?.visibility = if (keyboard) View.GONE else View.VISIBLE
            insets
        }
        setContentView(root)
        if (Build.VERSION.SDK_INT >= 33) setRecentsScreenshotEnabled(false) // 26 Nov 2026: no picture of the records in Recents
        window.insetsController?.setSystemBarsAppearance(
            WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS,
            WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS)
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                when (screen) {
                    Screen.ITEMS, Screen.SETUP -> finish()
                    Screen.LOOKUP -> if (saved.isBackup) finish() else goTab(Screen.ITEMS) { showItems() }
                    Screen.SCAN -> { stopScan(); if (scanForRestore) showRestore() else showSetup(null) }
                    Screen.RESTORE -> if (restoring == null) outward { showMore() }
                    Screen.RESTORE_WAIT -> Unit // its Cancel button
                    Screen.ADDING -> Unit
                    Screen.PASSWORD -> outward { showApprove() }
                    Screen.HISTORY, Screen.CHANGE_PASSWORD, Screen.TODAY -> outward { showMore() }
                    Screen.ABOUT -> if (saved.isSetUp) outward { showMore() } else showSetup(null)
                    Screen.ITEM -> backToList()
                    Screen.LOAN -> backToLookup()
                    else -> goTab(homeScreen()) { home() }
                }
            }
        })
        if (saved.isSetUp) openPage(intent) else showSetup(null)
        if (saved.isSetUp) Buzz.startIfNeeded(this) // the connection: the backup phone's copy (0.3.0), else the buzz if it is on
        testScan(intent)
        testLook(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        if (saved.isSetUp && intent.hasExtra(Buzz.PAGE)) openPage(intent)
        testScan(intent)
        testLook(intent)
    }

    /** A tap on a buzz: the OK opens Approve, an item the list, the closing summary (0.2.4) Today; else the first page. */
    private fun openPage(intent: Intent?) {
        when (intent?.getStringExtra(Buzz.PAGE)) {
            Buzz.PAGE_APPROVE -> showApprove()
            Buzz.PAGE_TODAY -> showToday()
            else -> home()
        }
    }

    /** 24 Nov 2026: the first page: Items to fetch on an approval phone, Look up on the shop's backup phone. */
    private fun homeScreen(): Screen = if (saved.isBackup) Screen.LOOKUP else Screen.ITEMS

    private fun home() = if (saved.isBackup) showLookup() else showItems()

    /** The kind the laptop said, with an answer (the first time, or Admin changed it: an approval phone's copy goes). */
    private fun kindFrom(body: JSONObject) = Kinds.heard(this, saved, Kinds.of(body))

    private fun kindChanged() {
        shell = null // the bottom bar has the kind's tabs
        offlineOf = null
        list = null
        listFromCopy = false
        lookup = null
        found = null
        shownLoan = null
        lookupFromCopy = false
        todayData = null
        todayFromCopy = false
        places.clear()
        Buzz.startIfNeeded(this)
        home()
    }

    /** Only in a test build (debuggable): the QR code's text handed to the app, for a phone with no camera to point. */
    private fun testScan(intent: Intent?) {
        if (applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE == 0) return
        intent?.getStringExtra("scanned")?.let { text -> main.post { onScanned(text) } }
    }

    /**
     * Only in a test build (0.3.0): `--es caught_up_at "2026-11-21 08:00:00"` (an older copy), `--es contact_at …`
     * (the 90 days' warning), `--es copy_note …` (the PC's note): states that otherwise take hours.
     */
    private fun testCopy(intent: Intent?) {
        if (applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE == 0 || intent == null) return
        intent.getStringExtra("caught_up_at")?.let { saved.caughtUpAt = it }
        intent.getStringExtra("contact_at")?.let { saved.contactAt = it }
        intent.getStringExtra("copy_note")?.let { note ->
            runCatching { Copies.get(this).read { it.exec("UPDATE _copy SET value = ? WHERE key = 'note'", note) } }
        }
    }

    /** Only in a test build: `--ez solid_bar true` shows the older phones' bottom bar (no glass) on this one. */
    private fun testLook(intent: Intent?) {
        testCopy(intent)
        if (applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE == 0 || intent?.hasExtra("solid_bar") != true) return
        TabBar.solid = intent.getBooleanExtra("solid_bar", false)
        shell = null // made again, with the other bar
        if (saved.isSetUp) main.post { home() }
    }

    override fun onResume() {
        super.onResume()
        if (Build.VERSION.SDK_INT < 33) window.clearFlags(WindowManager.LayoutParams.FLAG_SECURE)
        resumed = true
        when (screen) { // the buzz's battery line, or the list, may have changed meanwhile
            Screen.MORE -> showMore()
            Screen.ITEMS -> { lastList = 0L; showItems(keepPlace = true) }
            else -> Unit
        }
        if (saved.isSetUp) Buzz.startIfNeeded(this) // the backup phone's connection, if Android stopped it
        if (saved.isSetUp) startPolling()
    }

    override fun onPause() {
        resumed = false
        // No picture of the records in Android's Recents (26 Nov 2026): Android 13+ is told so in onCreate;
        // before it, the page is marked secure while it leaves the screen, so the picture is blank
        if (Build.VERSION.SDK_INT < 33) window.addFlags(WindowManager.LayoutParams.FLAG_SECURE)
        super.onPause()
    }

    override fun onStop() {
        super.onStop()
        if (saved.isSetUp && !saved.isBackup) forgetRecords() // an approval phone keeps nothing once it leaves the screen
    }

    private fun hasRecords(): Boolean =
        list != null || item != null || todayData != null || lookup != null || found != null || shownLoan != null || waiting != null

    /**
     * 26 Nov 2026: an approval phone keeps nothing. What the pages showed was only ever in memory; this
     * forgets it (and the pages drawn with it) when Boss OK leaves the screen, or after 5 minutes without
     * the laptop. Each page asks the laptop again; away from it, it says it needs it.
     */
    private fun forgetRecords() {
        list = null; listFromCopy = false; listProblem = null; listOld = false; knownLines = null; cards.clear()
        item = null; itemFromCopy = false
        todayData = null; todayProblem = null; todayFromCopy = false
        lookup = null; found = null; shownLoan = null; lookupFromCopy = false; loanProblem = null; lookupProblem = null
        waiting = null; shownRequest = null
        historyList?.removeAllViews()
        lastList = 0L
        lastToday = 0L
        if (screen !in tabScreens) return
        shell = null // the pages drawn with them go too
        pendingMotion = Motion.NONE
        when (screen) {
            Screen.APPROVE, Screen.PASSWORD -> showApprove()
            Screen.LOOKUP, Screen.LOAN -> showLookup()
            Screen.MORE, Screen.TODAY, Screen.HISTORY, Screen.CHANGE_PASSWORD, Screen.ABOUT -> showMore()
            else -> showItems()
        }
    }

    override fun onDestroy() {
        stopScan()
        io.shutdownNow()
        items.shutdownNow()
        super.onDestroy()
    }

    // ------------------------------------------------------------ pages

    private fun padHeader(header: View) = header.setPadding(ui.dp(20), ui.dp(14) + insetTop, ui.dp(20), ui.dp(16))

    private fun body(parts: List<View>): LinearLayout = ui.column().apply { fill(this, parts) }

    /** A page's content; a page under the floating bottom bar leaves room for it, so its last card scrolls clear. */
    private fun fill(body: LinearLayout, parts: List<View>) {
        body.removeAllViews()
        body.setPadding(ui.dp(16), ui.dp(16), ui.dp(16), if (body.tag == TAB_BODY) barSpace else ui.dp(28))
        parts.forEachIndexed { index, view -> body.add(view, top = if (index == 0) 0 else ui.dp(14)) }
    }

    /** A page before the phone is set up: a header, and everything under it scrolls. */
    private fun page(header: View, parts: List<View>): View {
        header.tag = HEADER
        padHeader(header)
        val column = ui.column().apply {
            add(header)
            add(body(parts))
        }
        return ScrollView(this).apply {
            isFillViewport = true
            setBackgroundColor(ui.color(R.color.page))
            addView(column)
            scroll = this
        }
    }

    private var pageBody: LinearLayout? = null // the page's content, to fill again in place
    private var headerSlot: FrameLayout? = null
    private var amberBar: TextView? = null // the laptop can't be reached
    private var pageTitle = ""
    private var pendingMotion = Motion.NONE // how the next page comes in

    // The set-up phone's frame (0.2.2): the header, the bars and the bottom bar stay in place;
    // only the page under them changes.
    private var shell: FrameLayout? = null
    private var shellBackup = false // 24 Nov 2026: the frame was made for the shop's backup phone (its tabs)
    private var pages: FrameLayout? = null
    private var tabBar: TabBar? = null
    private var currentPage: View? = null
    private var barSpace = 0 // the room the floating bar takes at the bottom of a page
    private val places = mutableMapOf<Screen, Int>() // where each page was scrolled to

    private enum class Motion { NONE, FROM_LEFT, FROM_RIGHT, IN_FROM_RIGHT, OUT_TO_RIGHT }

    /** A page of the set-up phone, before it is shown: its content, what scrolls, and (0.2.3) its pull to refresh. */
    private class TabPage(val tab: Screen, val title: String, val body: LinearLayout, val scroll: ScrollView,
                          val refresher: SwipeRefreshLayout?)

    private var refresher: SwipeRefreshLayout? = null // the page's pull to refresh, if it has one

    private fun tabOf(of: Screen): Int = if (shellBackup) { // 24 Nov 2026: the backup phone: Look up and More
        when (of) {
            Screen.LOOKUP, Screen.LOAN -> 0
            else -> 1
        }
    } else when (of) {
        Screen.ITEMS, Screen.ITEM -> 0
        Screen.APPROVE, Screen.PASSWORD -> 1
        Screen.LOOKUP, Screen.LOAN -> 2
        else -> 3
    }

    /** A tap on the bottom bar: the page comes in from the side it is on (gently). */
    private fun goTab(target: Screen, open: () -> Unit) {
        val from = tabOf(screen)
        val to = tabOf(target)
        pendingMotion = when {
            to > from -> Motion.FROM_RIGHT
            to < from -> Motion.FROM_LEFT
            screen != target -> Motion.OUT_TO_RIGHT // from a page inside the tab back to its first
            else -> Motion.NONE
        }
        open()
    }

    /** Opens a page inside a tab (an item's details, Recent OKs, ...): it slides in from the right. */
    private fun inward(open: () -> Unit) {
        pendingMotion = Motion.IN_FROM_RIGHT
        open()
    }

    /** Back from a page inside a tab: it slides out to the right, uncovering the page it came from. */
    private fun outward(open: () -> Unit) {
        pendingMotion = Motion.OUT_TO_RIGHT
        open()
    }

    /**
     * A page of the set-up phone: shown under the header (the title, the status dot, the date),
     * the red bar while the PC asks for an OK (not on Approve itself), an amber bar while the
     * laptop can't be reached, and above the floating bottom bar with `tab` chosen.
     */
    private fun tabPage(tab: Screen, title: String, parts: List<View>, refresh: (() -> Unit)? = null): View {
        val content = ui.column().apply { tag = TAB_BODY }
        fill(content, parts)
        val scroller = ScrollView(this).apply {
            isFillViewport = true
            setBackgroundColor(ui.color(R.color.page)) // opaque: a page sliding over another hides it
            addView(content)
        }
        if (refresh == null) return scroller.apply { tag = TabPage(tab, title, content, this, null) }
        // 0.2.3: pull down to refresh, with a navy spinner
        return SwipeRefreshLayout(this).apply {
            setColorSchemeColors(ui.color(R.color.navy))
            setProgressBackgroundColorSchemeColor(ui.color(R.color.card))
            setBackgroundColor(ui.color(R.color.page))
            addView(scroller, MATCH_PARENT, MATCH_PARENT)
            setOnRefreshListener { refresh() }
            tag = TabPage(tab, title, content, scroller, this)
        }
    }

    /**
     * Pull to refresh (0.2.3): the lists already update by themselves; this asks the laptop now,
     * and if it was lost, looks for it on the Wi-Fi at once. The spinner shows until it answers.
     */
    private fun pulled(what: Screen) {
        lastFind = 0L
        lastFetch = 0L
        lastList = 0L
        when (what) {
            Screen.ITEMS -> {
                fetch()
                fetchList()
            }
            Screen.APPROVE -> fetch()
            Screen.LOOKUP -> if (!byCode && found != null) searchLine(jump = false) else refreshed()
            Screen.LOAN -> fetchLoan()
            Screen.HISTORY -> loadHistory()
            Screen.TODAY -> fetchToday(now = true)
            else -> refreshed()
        }
    }

    private fun refreshed() {
        refresher?.isRefreshing = false
    }

    /** The frame, made once: the header's place, the red and amber bars, the pages, and the floating bottom bar. */
    private fun makeShell(): FrameLayout {
        val slot = FrameLayout(this) // the header itself is tagged: it reaches up under the status bar
        val holder = FrameLayout(this)
        val ask = ui.bar(getString(R.string.ask_bar)) { goTab(Screen.APPROVE) { showApprove() } }
        val lost = ui.bar("", amber = true)
        fun banner() = LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply {
            setMargins(ui.dp(12), ui.dp(10), ui.dp(12), 0)
        }
        val column = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(slot, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addView(ask, banner())
            addView(lost, banner())
            addView(holder, LinearLayout.LayoutParams(MATCH_PARENT, 0, 1f))
        }
        shellBackup = saved.isBackup
        val lookUp = Ui.Tab(getString(R.string.tab_lookup), R.drawable.ic_tab_lookup) { goTab(Screen.LOOKUP) { showLookup() } }
        val more = Ui.Tab(getString(R.string.tab_more), R.drawable.ic_tab_more) { goTab(Screen.MORE) { showMore() } }
        // 24 Nov 2026: the shop's backup phone has no Items to fetch and approves nothing
        val tabs = if (shellBackup) listOf(lookUp, more) else listOf(
            Ui.Tab(getString(R.string.tab_items), R.drawable.ic_tab_items) { goTab(Screen.ITEMS) { showItems() } },
            Ui.Tab(getString(R.string.tab_approve), R.drawable.ic_tab_approve) { goTab(Screen.APPROVE) { showApprove() } },
            lookUp, more)
        val bar = TabBar(ui, this, holder, tabs, dotOn = if (shellBackup) -1 else 1)
        if (keyboard) bar.visibility = View.GONE
        val frame = FrameLayout(this).apply {
            setBackgroundColor(ui.color(R.color.page))
            addView(column, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
            addView(bar, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.BOTTOM).apply {
                setMargins(ui.dp(BAR_SIDE), 0, ui.dp(BAR_SIDE), ui.dp(BAR_BELOW))
            })
        }
        // The page's last card scrolls clear of the bar, whatever its height (a large font size)
        bar.addOnLayoutChangeListener { _, _, top, _, bottom, _, _, _, _ ->
            val room = bottom - top + ui.dp(BAR_BELOW) + ui.dp(16)
            if (room != barSpace) {
                barSpace = room
                pageBody?.let { body -> if (body.tag == TAB_BODY) body.setPadding(body.paddingLeft, body.paddingTop, body.paddingRight, room) }
            }
        }
        if (barSpace == 0) barSpace = ui.dp(110)
        headerSlot = slot
        askBar = ask
        amberBar = lost
        badge = bar.badge
        pages = holder
        tabBar = bar
        currentPage = null
        shell = frame
        return frame
    }

    private var screenOfFrame = Screen.ITEMS

    /** The bar as last drawn (0.3.0): how fresh the copy is, amber or grey, and the 90 days' warning. */
    private var chromeLook: List<Any?>? = null

    private fun lookOf(fresh: Offline.Freshness?): List<Any?> = listOf(fresh?.kind, fresh?.copyFrom, fresh?.amber, deletesOn())

    /** The header, the red and amber bars and Approve's badge, as things are now, without drawing the page again. */
    private fun updateChrome() {
        if (status.first.isEmpty()) status = getString(R.string.status_looking) to null
        val fresh = freshness() // 0.3.0: how fresh the copy is, on every page
        chromeLook = lookOf(fresh)
        val (dotGreen, dotWords) = when (fresh?.kind) {
            Offline.Kind.UP_TO_DATE -> true to getString(R.string.status_dot_up_to_date)
            Offline.Kind.UPDATING -> false to getString(R.string.status_dot_updating)
            Offline.Kind.NOT_CONNECTED, Offline.Kind.NO_COPY -> false to getString(R.string.status_dot_not_connected)
            else -> (status.second == true) to
                getString(if (status.second == true) R.string.status_dot_connected else R.string.status_dot_looking)
        }
        headerSlot?.let { slot ->
            slot.removeAllViews()
            val header = ui.header(pageTitle, today(), dotGreen, dotWords)
            header.tag = HEADER
            padHeader(header)
            slot.addView(header)
        }
        askBar?.visibility = if (waiting != null && screenOfFrame != Screen.APPROVE) View.VISIBLE else View.GONE
        badge?.visibility = if (waiting != null) View.VISIBLE else View.GONE
        amberBar?.let { bar ->
            val warning = deletesOn()?.let { getString(R.string.copy_deletes, Calc.formatDate(it)) }
            if (fresh?.kind == Offline.Kind.NOT_CONNECTED) {
                bar.text = listOfNotNull(getString(R.string.copy_not_connected, copyTime(fresh.copyFrom)), warning).joinToString("\n")
                ui.barLook(bar, amber = fresh.amber || warning != null)
            } else {
                bar.text = status.first
                ui.barLook(bar, amber = true)
            }
            bar.visibility = if (status.second == false) View.VISIBLE else View.GONE
        }
    }

    /** Today, small under the title: the PC's own words when it has said them. */
    private fun today(): String = list?.today?.takeIf { it.isNotEmpty() }
        ?: SimpleDateFormat("EEE d MMM yyyy", Locale.UK).format(java.util.Date())

    /** The page shown: a page of the set-up phone goes into the frame; any other replaces everything. */
    private fun show(next: Screen, view: View) {
        val motion = pendingMotion
        pendingMotion = Motion.NONE
        val page = view.tag as? TabPage
        if (page != null) return showInFrame(next, view, page, motion)
        screen = next
        countdown = null
        shell = null
        pages = null
        tabBar = null
        currentPage = null
        headerSlot = null
        askBar = null
        amberBar = null
        badge = null
        root.removeAllViews()
        root.addView(view, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        root.requestApplyInsets()
    }

    /**
     * A page under the header and above the bottom bar, which stay where they are (0.2.2): over
     * the light grey, between tabs a quick fade with a slight slide from the tab's side (about
     * 200 ms); a page inside a tab (an item's details) slides in from the right, and Back slides
     * it out again. Each page comes back at the place it was scrolled to. With Android's
     * "Remove animations" on, nothing moves.
     */
    private fun showInFrame(next: Screen, view: View, page: TabPage, motion: Motion) {
        val frame = shell?.takeIf { shellBackup == saved.isBackup } ?: makeShell()
        if (frame.parent !== root) {
            root.removeAllViews()
            root.addView(frame, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
            root.requestApplyInsets()
        }
        (currentPage?.tag as? TabPage)?.let { leaving -> if (screen in tabScreens) places[screen] = leaving.scroll.scrollY }
        screen = next
        countdown = null
        scroll = page.scroll
        refresher = page.refresher
        pageBody = page.body
        pageTitle = page.title
        screenOfFrame = page.tab
        page.body.setPadding(page.body.paddingLeft, page.body.paddingTop, page.body.paddingRight, barSpace)
        swapPage(view, motion)
        keepPlace(page.scroll, places[next] ?: 0)
        tabBar?.select(tabOf(page.tab))
        updateChrome()
    }

    private val ease = PathInterpolator(0.2f, 0f, 0f, 1f)

    private fun swapPage(next: View, motion: Motion) {
        val holder = pages ?: return
        val old = currentPage
        currentPage = next
        for (index in holder.childCount - 1 downTo 0) { // what an earlier movement left
            val child = holder.getChildAt(index)
            if (child !== old) {
                child.animate().cancel()
                holder.removeViewAt(index)
            }
        }
        val params = FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT)
        if (old == null || motion == Motion.NONE || !ui.moving || holder.width == 0) {
            holder.removeAllViews()
            holder.addView(next, params)
            return
        }
        old.animate().cancel()
        val width = holder.width.toFloat()
        when (motion) {
            Motion.IN_FROM_RIGHT -> {
                next.translationX = width
                holder.addView(next, params)
                next.animate().translationX(0f).setDuration(Ui.MOVE_MS).setInterpolator(ease)
                    .withEndAction { holder.removeView(old) }.start()
            }
            Motion.OUT_TO_RIGHT -> {
                holder.addView(next, 0, params)
                old.animate().translationX(width).setDuration(Ui.MOVE_MS).setInterpolator(ease)
                    .withEndAction { holder.removeView(old) }.start()
            }
            else -> {
                next.alpha = 0f
                next.translationX = ui.dp(if (motion == Motion.FROM_RIGHT) 24 else -24).toFloat()
                holder.addView(next, params)
                next.animate().alpha(1f).translationX(0f).setDuration(Ui.MOVE_MS).setInterpolator(ease)
                    .withEndAction { holder.removeView(old) }.start()
            }
        }
    }

    /** The page scrolled to `y` before it is first drawn (so it never jumps). */
    private fun keepPlace(view: ScrollView, y: Int) {
        if (y <= 0) return
        view.viewTreeObserver.addOnPreDrawListener(object : ViewTreeObserver.OnPreDrawListener {
            override fun onPreDraw(): Boolean {
                view.viewTreeObserver.removeOnPreDrawListener(this)
                view.scrollTo(0, y)
                return true
            }
        })
    }

    /** The red bar and Approve's badge, as the request waiting is now, without drawing the page again. */
    private fun showAsking() = updateChrome()

    private fun back(to: () -> Unit) = ui.button(getString(R.string.back), Ui.Kind.QUIET) { outward(to) }

    private fun small(words: String) = ui.text(words, 15f, R.color.secondary)

    // ------------------------------------------------------------ the copy (0.3.0)

    /**
     * Asks the laptop; if it can't be reached, the copy answers (and says so). While the laptop is
     * known to be away, the copy answers at once (the poll keeps looking for the laptop).
     */
    private fun <T> askOrCopy(needs: Int, fromLaptop: () -> T, fromCopy: () -> T?): Pair<T, Boolean> {
        if (status.second == false) fromCopy()?.let { return it to true }
        return try {
            fromLaptop() to false
        } catch (error: LaptopError) {
            if (!error.unreachable) throw error
            fromCopy()?.let { it to true }
                ?: if (saved.isBackup) throw error // its copy isn't there yet
                else throw LaptopError(getString(needs), unreachable = true) // 24 Nov 2026: an approval phone keeps no copy
        }
    }

    private fun blocked(): Offline.Blocked? = offline?.totalsBlocked(saved.pcRules, saved.pcClock)

    private fun shortDay(day: LocalDate) = "${day.format(DateTimeFormatter.ofPattern("EEE d MMM", Locale.UK))}"

    /** When the copy last had the PC's newest: 2:14 PM today, else 20 Nov · 2:14 PM. */
    private fun copyTime(at: LocalDateTime?): String = when {
        at == null -> "–"
        at.toLocalDate() == LocalDate.now() -> Words.clockTime(at)
        else -> "${at.format(DateTimeFormatter.ofPattern("d MMM", Locale.UK))} · ${Words.clockTime(at)}"
    }

    private fun freshness(): Offline.Freshness? {
        val copy = offline ?: return null
        if (saved.pcLatest < 0 && runCatching { Copies.get(this).has() }.getOrDefault(false).not()) return null // an older PC app
        return runCatching { copy.freshness(status.second, saved.pcLatest, saved.checkOk, saved.caughtUpAt, saved.contactAt) }.getOrNull()
    }

    /** "From the copy · 2:14 PM" at the top of a page from the copy; with totals, the day they are for, or why there are none. */
    private fun copyMark(totals: Boolean): View {
        val from = copyTime(freshness()?.copyFrom)
        val lines = mutableListOf(getString(R.string.copy_mark, from))
        if (totals) {
            lines += when (totalsBlocked) {
                null -> getString(R.string.copy_totals_for, shortDay(LocalDate.now()))
                Offline.Blocked.RULES -> getString(R.string.copy_update_for_totals)
                Offline.Blocked.DATE -> getString(R.string.copy_date_wrong,
                    offline?.lastKnownTime(saved.pcClock)?.let { Words.logTime(it.format(CopySync.STAMP)) } ?: "–")
            }
        }
        return ui.text(lines.joinToString("\n"), 15f, if (totals && totalsBlocked != null) R.color.amber_ink else R.color.secondary,
            bold = true)
    }

    /** From 7 days before the copy would delete itself (90 days without the laptop): the date, else null. */
    private fun deletesOn(): LocalDate? {
        if (!saved.isBackup) return null // an approval phone keeps no copy
        if (saved.contactAt.isEmpty() || runCatching { !Copies.get(this).has() }.getOrDefault(true)) return null
        val on = LocalDateTime.parse(saved.contactAt, CopySync.STAMP).toLocalDate().plusDays(CopySync.KEEP_DAYS)
        return if (LocalDate.now() >= on.minusDays(CopySync.WARN_DAYS)) on else null
    }

    /** A button that needs the laptop, while the page is from the copy: greyed, and it does nothing. */
    private fun needsLaptop(button: Button) = button.apply {
        isEnabled = false
        alpha = 0.45f
    }

    // ------------------------------------------------------------ setting the phone up

    private fun defaultName(): String =
        Settings.Global.getString(contentResolver, "device_name")?.takeIf { it.isNotBlank() }
            ?: Facts.phoneName(Build.MANUFACTURER, Build.MODEL)

    private fun showSetup(problem: String?) {
        val name = ui.field(getString(R.string.setup_name_hint)).apply { setText(saved.phoneName.ifEmpty { defaultName() }) }
        val parts = mutableListOf<View>(
            ui.card(
                ui.text(getString(R.string.setup_steps_title), 20f, bold = true),
                ui.text(getString(R.string.setup_step1), 18f),
                ui.text(getString(R.string.setup_step2), 18f),
                ui.text(getString(R.string.setup_step3), 18f),
            ),
            ui.card(ui.text(getString(R.string.setup_name), 16f, R.color.secondary, bold = true), name, gap = 8),
        )
        if (problem != null) parts += ui.note(problem, false)
        parts += ui.button(getString(R.string.setup_scan)) {
            saved.phoneName = name.text.toString().trim().ifEmpty { defaultName() }
            if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) showScan()
            else askCamera.launch(Manifest.permission.CAMERA)
        }
        parts += ui.button(getString(R.string.about_title), Ui.Kind.QUIET) { showAbout() }
        show(Screen.SETUP, page(ui.header(getString(R.string.app_name), getString(R.string.setup_subtitle)), parts))
    }

    private fun showScan(forRestore: Boolean = false) {
        scanForRestore = forRestore
        val scanning = Scanner(this) { text -> onScanned(text) }
        scanner = scanning
        val frame = FrameLayout(this).apply { setBackgroundColor(0xFF000000.toInt()) }
        frame.addView(scanning.view, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        val panel = ui.column().apply {
            setBackgroundColor(ui.color(R.color.scan_panel))
            setPadding(ui.dp(20), ui.dp(20), ui.dp(20), ui.dp(20))
            add(ui.text(getString(R.string.scan_point), 22f, android.R.color.white, bold = true))
            add(ui.text(getString(R.string.scan_hint), 17f, R.color.on_navy), top = ui.dp(6))
            add(ui.button(getString(R.string.cancel), Ui.Kind.SECOND) {
                stopScan()
                if (forRestore) showRestore() else showSetup(null)
            }, top = ui.dp(16))
        }
        frame.addView(panel, FrameLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT, Gravity.BOTTOM))
        show(Screen.SCAN, frame)
        scanning.start()
    }

    private fun stopScan() {
        scanner?.stop()
        scanner = null
    }

    private fun showAdding(what: String) {
        val spinner = ProgressBar(this).apply { isIndeterminate = true }
        show(Screen.ADDING, page(ui.header(getString(R.string.app_name), getString(R.string.adding_subtitle)),
            listOf(ui.card(spinner, ui.text(what, 20f, bold = true).apply { gravity = Gravity.CENTER }))))
    }

    /** Admin's QR code read: a key for this phone (after the fingerprint), then added on the laptop. */
    private fun onScanned(text: String) {
        stopScan()
        val read = SetupLink.parse(text)
        // 0.3.0: a PC's restore code (More → Restore a PC from this phone), not Admin's Add a phone
        if (scanForRestore || (read?.restore == true && saved.isSetUp)) return onRestoreScanned(read)
        if (read?.restore == true) return showSetup(getString(R.string.setup_restore_code))
        val link = read ?: return showSetup(getString(R.string.setup_not_ours))
        showAdding(getString(R.string.adding_key))
        val key = try {
            Keys.create()
        } catch (error: Exception) {
            return showSetup(getString(R.string.setup_key_failed, error.message ?: error.javaClass.simpleName))
        }
        if (!SecureKeys.usable(Keys.securityLevel(), SecureKeys.testBuild(this))) { // 24 Nov 2026: never one only in software
            Keys.delete()
            return showSetup(getString(R.string.setup_no_secure_keys))
        }
        Keys.confirmAndSign(this, getString(R.string.adding_prompt), getString(R.string.adding_prompt_sub),
            Protocol.addMessage(link.code)) { proof, problem ->
            if (proof == null) return@confirmAndSign showSetup(problem ?: getString(R.string.error_refused))
            showAdding(getString(R.string.adding_finding))
            io.execute {
                val outcome = runCatching {
                    val address = laptop.find(link.pin, link.port, link.addresses)
                    val body = laptop.call("POST", "/app/add", JSONObject().put("code", link.code).put("name", saved.phoneName)
                        .put("key", key).put("proof", proof), address = address, pin = link.pin, port = link.port, token = null)
                    if (saved.phoneName.isBlank()) saved.phoneName = body.optString("phone") // the name the PC gave it
                    saved.kindHeard = false // a phone set up again: its kind as the PC says now
                    Kinds.heard(this, saved, Kinds.of(body))
                    Triple(address, body.getString("token"), body.optString("computer"))
                }
                main.post {
                    outcome.onSuccess { (address, token, computer) ->
                        saved.pin = link.pin
                        saved.port = link.port
                        saved.address = address
                        saved.addresses = listOf(address) + link.addresses
                        saved.computer = computer
                        saved.token = token
                        Buzz.startIfNeeded(this) // the backup phone: connected from now on, its copy comes at once
                        listNote = getString(R.string.added, saved.phoneName) to true
                        main.removeCallbacks(forgetAdded)
                        main.postDelayed(forgetAdded, ADDED_SHOWN_MS) // it goes by itself
                        status = getString(R.string.status_connected, computer) to true
                        shell = null
                        if (saved.isBackup) showLookup() else showItems()
                    }.onFailure { showSetup(it.message) }
                }
            }
        }
    }

    // ------------------------------------------------------------ Items to fetch (0.2.0)

    private var listNote: Pair<String, Boolean>? = null // what the last Done did, or "Added"
    private var addedNote: View? = null // the green "Added: ..." note, while it shows

    /** The green "Added: ... The PC shows it in Boss's phones." note goes away by itself after a few seconds (0.2.2). */
    private val forgetAdded = Runnable {
        if (listNote?.second == true) {
            listNote = null
            val note = addedNote
            if (screen == Screen.ITEMS && note != null && note.isAttachedToWindow && ui.moving) {
                note.animate().alpha(0f).setDuration(Ui.MOVE_MS)
                    .withEndAction { if (screen == Screen.ITEMS) showItems(keepPlace = true) }.start()
            } else if (screen == Screen.ITEMS) {
                showItems(keepPlace = true)
            }
        }
    }

    private val cards = mutableMapOf<Int, Ui.ItemCard>() // the list's cards, so Done can move them in place
    private var knownLines: Set<Int>? = null // the lines shown before: a new one slides in

    /**
     * The Items page. `keepPlace`: the list as it is now, filled again where it shows (the
     * laptop answered with something new), keeping its place; else the page drawn afresh,
     * back at the place it had (Back from an item's details).
     */
    private fun showItems(keepPlace: Boolean = false) {
        if (!saved.isSetUp) return showSetup(null)
        if (saved.isBackup) return showLookup() // 24 Nov 2026: no Items to fetch on the backup phone
        val parts = itemsParts()
        val body = pageBody
        if (keepPlace && screen == Screen.ITEMS && body != null) {
            fill(body, parts)
            updateChrome()
        } else {
            show(Screen.ITEMS, tabPage(Screen.ITEMS, getString(R.string.items_title), parts) { pulled(Screen.ITEMS) })
        }
        Buzz.clearItems(this)
        startPolling()
    }

    private fun itemsParts(): List<View> {
        val current = list
        val parts = mutableListOf<View>()
        cards.clear()
        addedNote = null
        listNote?.let { note -> parts += ui.note(note.first, note.second).also { if (note.second) addedNote = it } }
        if (listFromCopy) parts += copyMark(totals = false)
        if (listFromCopy) parts += ui.text(getString(R.string.copy_done_needs), 15f, R.color.secondary)
        if (listOld) parts += ui.note(getString(R.string.items_old_pc), null)
        else if (current == null) parts += ui.text(listProblem ?: getString(R.string.loading), 17f, R.color.secondary)
        if (current != null) {
            // The laptop doesn't answer: said first, above the list from its last answer (25 Nov 2026: in view)
            listProblem?.let { parts += ui.note(it, false) }
            val earlier = current.lines.filter { it.earlier }
            val today = current.lines.filterNot { it.earlier }
            val before = knownLines
            if (earlier.isNotEmpty()) {
                parts += ui.text(getString(R.string.items_earlier), 17f, R.color.bad, bold = true)
                earlier.forEach { parts += itemRow(it, before) }
            }
            if (earlier.isNotEmpty() || today.isNotEmpty()) parts += ui.text(getString(R.string.items_today), 17f, R.color.secondary, bold = true)
            today.forEach { parts += itemRow(it, before) }
            if (current.lines.isEmpty()) {
                parts += ui.empty(R.drawable.ic_empty_tray, getString(R.string.items_none), getString(R.string.items_none_hint))
            }
            knownLines = current.lines.map { it.id }.toSet()
        }
        return parts
    }

    /**
     * One item as a card: the number (big), its type as a tag, when it came out, and Done; a
     * done one struck through and greyed, with a tick and Undo. A line new since the list was
     * last shown slides in at the top.
     */
    private fun itemRow(line: FetchLine, before: Set<Int>?): View {
        val toggle = ui.button(doneWords(line.done, line.cancelled), doneKind(line.done, line.cancelled)) {
            markDone(line.id, !line.done)
        }.also { if (listFromCopy) needsLaptop(it) } // 0.3.0: Done needs the laptop
        val joined = { words: String -> words.replace(' ', ' ') } // a line breaks only between the day and the time
        val time = if (line.earlier && line.time.isNotEmpty()) "${joined(line.day)} · ${joined(line.time)}" else joined(line.time)
        val state = Buzz.stateWords(line.state)?.let { getString(it) } ?: "" // 0.2.3: Counting, Paid, Cancelled · put it back
        val card = ui.itemCard(line.code, line.type, line.typeKey, state, line.state, time, line.done, toggle) {
            inward { showItem(line.id) }
        }
        cards[line.id] = card
        if (before != null && line.id !in before) ui.arrive(card.view, -ui.dp(28))
        return card.view
    }

    /**
     * Done (or Undo, after a mistake): the strike-through draws across and the card greys, with
     * a small vibration tick, at once; then the laptop is told (and every phone sees it).
     */
    /** The button of an item: Done; Undo once done; Put back (0.2.3) while its count is cancelled. */
    private fun doneWords(done: Boolean, cancelled: Boolean): String =
        getString(if (done) R.string.item_undo else if (cancelled) R.string.item_put_back else R.string.item_done)

    private fun doneKind(done: Boolean, cancelled: Boolean): Ui.Kind =
        if (done) Ui.Kind.SECOND else if (cancelled) Ui.Kind.DANGER else Ui.Kind.MAIN

    private fun markDone(id: Int, done: Boolean) {
        if (listFromCopy && screen == Screen.ITEMS || itemFromCopy && screen == Screen.ITEM) return // needs the laptop
        val cancelled = list?.lines?.firstOrNull { it.id == id }?.cancelled ?: (item?.takeIf { it.id == id }?.cancelled == true)
        list = list?.let { current -> current.copy(lines = current.lines.map { if (it.id == id) it.copy(done = done) else it }) }
        val card = cards[id]
        if (screen == Screen.ITEMS && card != null) {
            ui.markCard(card, done)
            card.view.background = ui.itemBack(cancelled && !done)
            ui.style(card.button, doneKind(done, cancelled))
            card.button.text = doneWords(done, cancelled)
            card.button.setOnClickListener { markDone(id, !done) }
            card.view.performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK)
        }
        if (screen == Screen.ITEM && itemId == id) {
            item = item?.copy(done = done)
            root.performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK)
            renderItem()
        }
        items.execute {
            val outcome = runCatching { FetchDetail.parse(laptop.reach("POST", "/app/items/done",
                JSONObject().put("id", id).put("done", done))) }
            main.post {
                outcome.onSuccess { if (screen == Screen.ITEM && itemId == id) { item = it; renderItem() } }
                    .onFailure { error ->
                        if (error is LaptopError && error.notAPhone) return@post removed()
                        listNote = (error.message ?: getString(R.string.error_unreachable)) to false
                    }
                lastList = 0L
                fetchList()
            }
        }
    }

    /** Everything about one item (it slides in from the right), and Back to the list where it was. */
    private fun showItem(id: Int) {
        if (id != itemId) places.remove(Screen.ITEM) // another item starts at its top
        itemId = id
        item = null
        renderItem()
        fetchItem()
    }

    private fun fetchItem() {
        val id = itemId
        items.execute {
            val outcome = runCatching {
                askOrCopy(R.string.needs_items, { FetchDetail.parse(laptop.reach("GET", "/app/items/$id")) },
                    { offline?.item(id.toLong())?.let { FetchDetail.parse(it) } })
            }
            main.post {
                if (screen != Screen.ITEM || itemId != id) return@post
                outcome.onSuccess { (got, copied) ->
                    if (got != item || copied != itemFromCopy) { item = got; itemFromCopy = copied; renderItem() }
                }.onFailure { error ->
                    if (error is LaptopError && error.notAPhone) return@post removed()
                }
            }
        }
    }

    private fun backToList() = outward { showItems() }

    private fun renderItem() {
        val shown = item
        val parts = mutableListOf<View>()
        if (shown == null) {
            parts += ui.text(getString(R.string.loading), 17f, R.color.secondary)
        } else {
            val stateWords = Buzz.stateWords(shown.state)
            val number = ui.column().apply {
                add(ui.oneLine(shown.code, 34, 20, bold = true))
                add(FitRow(this@MainActivity, ui.dp(10), ui.dp(4)).apply {
                    addView(ui.tag(shown.type, shown.typeKey))
                    if (stateWords != null) addView(ui.statusTag(getString(stateWords), shown.state))
                }, top = ui.dp(6))
            }
            val rows = mutableListOf(
                getString(R.string.item_number) to number,
                getString(R.string.item_customer) to ui.text(shown.name, 22f, bold = true),
                getString(R.string.item_address) to ui.text(shown.address, 18f),
                getString(R.string.item_description) to ui.text(shown.description, 18f),
            )
            // 0.2.3: what is (or was) to pay while counting or cancelled, and its state with the time
            rows += when (shown.state) {
                FetchLine.COUNTING -> getString(R.string.item_to_pay) to
                    ui.text(getString(R.string.item_paid_value, shown.paid, shown.loan, shown.interest), 18f)
                FetchLine.CANCELLED -> getString(R.string.item_to_pay) to ui.text(getString(R.string.item_not_paid, shown.paid), 18f)
                else -> getString(R.string.item_paid) to
                    ui.text(getString(R.string.item_paid_value, shown.paid, shown.loan, shown.interest), 18f)
            }
            rows += when (shown.state) {
                FetchLine.COUNTING -> getString(R.string.item_state) to ui.text(
                    if (shown.count > 0) getString(R.string.item_counting_count, shown.cameOut, shown.count)
                    else getString(R.string.item_counting_since, shown.cameOut), 18f, R.color.amber_ink, bold = true)
                FetchLine.PAID -> getString(R.string.item_state) to ui.text(
                    if (shown.count > 0) getString(R.string.item_paid_after_count, shown.paidAt.ifEmpty { shown.cameOut }, shown.cameOut)
                    else getString(R.string.item_paid_at, shown.paidAt.ifEmpty { shown.cameOut }), 18f, R.color.good, bold = true)
                FetchLine.CANCELLED -> getString(R.string.item_state) to
                    ui.text(getString(R.string.item_cancelled_at, shown.cancelledAt), 18f, R.color.bad, bold = true)
                else -> getString(R.string.item_came_out) to ui.text(shown.cameOut, 18f) // an older PC app
            }
            rows += getString(R.string.item_fetched) to ui.text(when {
                shown.done && shown.cancelled -> getString(R.string.item_put_back_by, shown.doneBy, shown.doneAt)
                shown.done -> getString(R.string.item_done_by, shown.doneBy, shown.doneAt)
                shown.cancelled -> getString(R.string.item_not_put_back)
                else -> getString(R.string.item_not_done)
            }, 18f, if (shown.done) R.color.good else R.color.bad, bold = true)
            if (itemFromCopy) parts += copyMark(totals = false)
            parts += ui.facts(rows)
            parts += ui.button(doneWords(shown.done, shown.cancelled), doneKind(shown.done, shown.cancelled)) {
                markDone(shown.id, !shown.done)
            }.also { if (itemFromCopy) needsLaptop(it) }
            if (itemFromCopy) parts += ui.text(getString(R.string.copy_done_needs), 15f, R.color.secondary)
        }
        parts += ui.button(getString(R.string.item_back), Ui.Kind.QUIET) { backToList() }
        val body = pageBody
        if (screen == Screen.ITEM && body != null) {
            fill(body, parts)
            updateChrome()
        } else {
            show(Screen.ITEM, tabPage(Screen.ITEMS, getString(R.string.item_notify_title), parts))
        }
        startPolling()
    }

    private fun fetchList() {
        val now = SystemClock.elapsedRealtime()
        if (listFetching || now - lastList < POLL_MS) return
        listFetching = true
        lastList = now
        items.execute {
            val outcome = runCatching {
                askOrCopy(R.string.needs_items, { FetchList.parse(laptop.reach("GET", "/app/items")) },
                    { offline?.items()?.let { FetchList.parse(it) } })
            }
            main.post {
                listFetching = false
                if (screen == Screen.ITEMS) refreshed()
                val before = Triple(list, listProblem, listOld) to listFromCopy
                outcome.onSuccess { (got, copied) ->
                    list = got
                    listFromCopy = copied
                    listProblem = null
                    listOld = false
                }.onFailure { error ->
                    if (error is LaptopError && error.notAPhone) return@post removed()
                    if (error is LaptopError && error.message == "Not here") listOld = true // an older PC app
                    else listProblem = error.message ?: getString(R.string.error_unreachable)
                }
                if (screen == Screen.ITEMS && (Triple(list, listProblem, listOld) to listFromCopy) != before) showItems(keepPlace = true)
            }
        }
    }

    // ------------------------------------------------------------ Approve: the request waiting for the boss

    private fun secondsLeft(request: Waiting): Int =
        maxOf(0, request.seconds - ((SystemClock.elapsedRealtime() - waitingRead) / 1000).toInt())

    private fun clock(seconds: Int) = "%d:%02d".format(seconds / 60, seconds % 60)

    private var shownRequest: String? = null // the request last shown: a new one slides up

    /** The Approve page; `ticked`: the boss has just approved (a green tick, for a moment). */
    private fun showApprove(ticked: String? = null) {
        if (!saved.isSetUp) return showSetup(null)
        if (saved.isBackup) return showLookup() // 24 Nov 2026: it approves nothing
        val parts = mutableListOf<View>()
        val request = waiting
        var left: TextView? = null
        var arriving: View? = null
        if (ticked != null) {
            parts += ui.approvedTick(getString(R.string.approved_tick)).also { arriving = it }
        } else {
            result?.let { parts += ui.note(it.first, it.second) }
        }
        if (ticked == null && request != null) {
            left = ui.text(getString(R.string.request_left, clock(secondsLeft(request))), 22f, R.color.navy, bold = true)
            val card = ui.card(
                ui.text(getString(R.string.request_asks), 16f, R.color.secondary, bold = true),
                ui.text(request.action, 26f, bold = true),
                ui.text(getString(R.string.request_on, request.computer), 16f, R.color.secondary),
                left,
                ui.button(getString(R.string.approve)) { approve(request) },
                ui.button(getString(R.string.use_password), Ui.Kind.SECOND) { inward { showPassword(request) } },
                ui.button(getString(R.string.refuse), Ui.Kind.DANGER) { refuse(request) },
            )
            parts += card
            if (request.id != shownRequest) arriving = card
        } else if (ticked == null && status.second == false) { // 0.3.0: approving needs the laptop
            parts += ui.card(ui.text(getString(R.string.copy_approve_needs), 22f, R.color.secondary, bold = true),
                ui.text(getString(R.string.copy_approve_needs_hint), 17f, R.color.secondary), gap = 8)
        } else if (ticked == null) {
            parts += ui.card(ui.text(getString(R.string.home_nothing), 22f, bold = true),
                ui.text(getString(R.string.home_nothing_hint), 17f, R.color.secondary), gap = 8)
        }
        shownRequest = request?.id
        val body = pageBody
        if (screen == Screen.APPROVE && body != null) {
            fill(body, parts)
            updateChrome()
        } else {
            show(Screen.APPROVE, tabPage(Screen.APPROVE, getString(R.string.tab_approve), parts) { pulled(Screen.APPROVE) })
        }
        arriving?.let { ui.arrive(it, ui.dp(if (ticked != null) 16 else 64)) }
        countdown = left
        Buzz.clear(this)
        startPolling()
    }

    // ------------------------------------------------------------ Look up a loan (0.2.0; 0.2.3: as the Counter)

    private var byCode = false // the small "By item number" switch: typing an item number instead
    private var lookupDay: LocalDate? = null // the receipt's first line: its date ...
    private var lookupAmount = "" // ... and its amount (digits), or none: every loan from that day
    private var found: Found? = null // the loans of that first line
    private var amountField: EditText? = null
    private var loanId = 0 // the loan whose details show
    private var shownLoan: Lookup? = null
    private var loanProblem: String? = null

    /**
     * Look up (0.2.3): the receipt's first line, as the Counter's search: the date (a calendar,
     * with Today) and the amount (optional: the date alone lists every loan from that day); the
     * loans found as short cards, as Pick the customer. Or, behind a small switch, an item number.
     * `inPlace`: filled again where it shows (an answer came), keeping its place.
     */
    private fun showLookup(inPlace: Boolean = false) {
        if (!saved.isSetUp) return showSetup(null)
        val parts = mutableListOf<View>()
        var focus: EditText? = null
        if (byCode) {
            val field = ui.field(getString(R.string.lookup_hint)).apply {
                setText(lookupTyped)
                inputType = InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_CHARACTERS
                imeOptions = EditorInfo.IME_ACTION_SEARCH
            }
            val go = { lookUp(field.text.toString()) }
            field.setOnEditorActionListener { _, _, _ -> go(); true }
            parts += ui.card(field, ui.button(getString(R.string.lookup_button)) { go() },
                small(getString(R.string.lookup_subtitle)), byCodeSwitch(), gap = 12)
            if (lookupTyped.isEmpty() && lookupProblem == null) focus = field
        } else {
            parts += lineForm()
        }
        lookupProblem?.let { parts += ui.note(it, false) }
        if (lookupFromCopy && (found != null || lookupProblem != null)) parts += copyMark(totals = false)
        var results: View? = null
        if (!byCode) found?.let { result -> foundParts(result).also { results = it.first() }.forEach { parts += it } }
        val body = pageBody
        if (inPlace && screen == Screen.LOOKUP && body != null) {
            fill(body, parts)
            updateChrome()
        } else {
            show(Screen.LOOKUP, tabPage(Screen.LOOKUP, getString(R.string.lookup_title), parts) { pulled(Screen.LOOKUP) })
        }
        refresher?.isEnabled = !byCode && found != null // only the results refresh
        focus?.requestFocus()
        // A new answer: the page scrolls up to it, under the form
        val top = results
        val page = scroll
        if (jumpToResults && top != null && page != null) {
            top.post {
                val y = (top.top - ui.dp(12)).coerceAtLeast(0)
                if (ui.moving) page.smoothScrollTo(0, y) else page.scrollTo(0, y)
            }
        }
        jumpToResults = false
        startPolling()
    }

    private var jumpToResults = false

    /** The first line: its date (tap: the calendar) and its amount (the number keys, commas as it is typed). */
    private fun lineForm(): View {
        val day = lookupDay
        val date = ui.pickBox(day?.let { dayText(it) } ?: "", getString(R.string.lookup_date_hint), R.drawable.ic_calendar) {
            pickDate()
        }
        val amount = ui.field(getString(R.string.lookup_amount_hint)).apply {
            inputType = InputType.TYPE_CLASS_NUMBER
            keyListener = DigitsKeyListener.getInstance("0123456789,")
            imeOptions = EditorInfo.IME_ACTION_SEARCH
            setText(Facts.withCommas(lookupAmount))
            addTextChangedListener(commas(this))
            setOnEditorActionListener { _, _, _ -> searchLine(); true }
        }
        amountField = amount
        return ui.card(
            ui.text(getString(R.string.lookup_first_line), 17f, bold = true),
            labelled(getString(R.string.lookup_date), date),
            labelled(getString(R.string.lookup_amount_label), amount),
            ui.button(getString(R.string.lookup_button)) { searchLine() },
            small(getString(R.string.lookup_line_subtitle)),
            byCodeSwitch(),
            gap = 12,
        )
    }

    private fun labelled(label: String, view: View): View = ui.column().apply {
        add(ui.text(label, 14f, R.color.secondary, bold = true))
        add(view, top = ui.dp(4))
    }

    /** "20 Oct 2026", as the PC writes a date. */
    private fun dayText(day: LocalDate): String = day.format(DateTimeFormatter.ofPattern("d MMM yyyy", Locale.US))

    /** The amount's commas, put in as it is typed; the cursor stays among the same digits. */
    private fun commas(field: EditText) = object : TextWatcher {
        private var busy = false
        override fun beforeTextChanged(text: CharSequence?, start: Int, count: Int, after: Int) = Unit
        override fun onTextChanged(text: CharSequence?, start: Int, before: Int, count: Int) = Unit
        override fun afterTextChanged(text: Editable) {
            if (busy) return
            val shaped = Facts.withCommas(text)
            lookupAmount = shaped.replace(",", "")
            if (shaped == text.toString()) return
            val after = text.subSequence(field.selectionEnd.coerceIn(0, text.length), text.length).count { it.isDigit() }
            busy = true
            text.replace(0, text.length, shaped)
            busy = false
            var at = shaped.length
            var digits = 0
            while (at > 0 && digits < after) {
                at--
                if (shaped[at].isDigit()) digits++
            }
            field.setSelection(at)
        }
    }

    /** The calendar, in navy, with Today; no day after today (a first line is never in the future). */
    private fun pickDate() {
        val today = LocalDate.now()
        val start = lookupDay ?: today
        val dialog = DatePickerDialog(this, R.style.Theme_BossOk_Date, { _, year, month, day ->
            chooseDay(LocalDate.of(year, month + 1, day))
        }, start.year, start.monthValue - 1, start.dayOfMonth)
        dialog.datePicker.maxDate = System.currentTimeMillis()
        dialog.setButton(DialogInterface.BUTTON_NEUTRAL, getString(R.string.lookup_today)) { _, _ -> chooseDay(today) }
        dialog.show()
        // As the app's own: rounded, and its buttons in its font, not in capitals
        dialog.window?.let { window ->
            window.setBackgroundDrawable(android.graphics.drawable.InsetDrawable(
                ui.rounded(ui.color(R.color.card), radius = Ui.CARD), ui.dp(16)))
            window.decorView.clipToOutline = true
        }
        listOf(DialogInterface.BUTTON_NEUTRAL, DialogInterface.BUTTON_NEGATIVE, DialogInterface.BUTTON_POSITIVE).forEach {
            dialog.getButton(it)?.apply {
                isAllCaps = false
                typeface = Fonts.of(this@MainActivity, bold = true)
                textSize = 17f
            }
        }
    }

    /** A date picked: the amount is next, as on the PC. */
    private fun chooseDay(day: LocalDate) {
        lookupDay = day
        lookupProblem = null
        showLookup(inPlace = true)
        amountField?.let { field ->
            field.requestFocus()
            field.setSelection(field.text.length)
            // once the calendar has gone and the page has the window again
            field.postDelayed({ if (field.isAttachedToWindow) field.windowInsetsController?.show(WindowInsets.Type.ime()) }, 250)
        }
    }

    private fun byCodeSwitch(): View = Switch(this).apply {
        text = getString(R.string.lookup_by_code)
        textSize = 16f
        setTextColor(ui.color(R.color.secondary))
        typeface = Fonts.of(this@MainActivity, bold = true)
        isChecked = byCode
        minHeight = ui.dp(48)
        setOnCheckedChangeListener { _, on ->
            byCode = on
            lookupProblem = null
            hideKeyboard()
            showLookup(inPlace = true)
        }
    }

    private fun hideKeyboard() {
        (getSystemService(INPUT_METHOD_SERVICE) as InputMethodManager).hideSoftInputFromWindow(root.windowToken, 0)
    }

    /** The loans of the first line as short cards (a tap: its details), or why none was found. */
    private fun foundParts(result: Found): List<View> {
        if (result.loans.isEmpty()) {
            return listOf(ui.note(listOf(result.problem, result.hint).filter { it.isNotEmpty() }.joinToString("\n"), false))
        }
        val cards = ui.column()
        result.loans.forEachIndexed { index, loan ->
            cards.add(ui.loanLine(loan.code, loan.type, loan.typeKey, loan.name, getString(R.string.lookup_found_amount, loan.amount),
                loan.tag, loan.tagKey) { inward { showLoan(loan.id) } }, top = if (index == 0) 0 else ui.dp(10))
        }
        return listOf(ui.text(result.matches, 16f, R.color.secondary, bold = true), cards)
    }

    private fun searchLine(jump: Boolean = true) {
        val day = lookupDay
        if (day == null) {
            lookupProblem = getString(R.string.lookup_pick_first)
            found = null
            return showLookup(inPlace = true)
        }
        hideKeyboard()
        val path = "/app/find?date=$day" + if (lookupAmount.isNotEmpty()) "&amount=$lookupAmount" else ""
        val amount = lookupAmount.toLongOrNull()
        io.execute {
            val outcome = runCatching {
                askOrCopy(R.string.needs_lookup, { Found.parse(laptop.reach("GET", path)) },
                    { offline?.find(day, amount)?.let { Found.parse(it) } })
            }
            main.post {
                if (screen == Screen.LOOKUP) refreshed()
                outcome.onSuccess { (got, copied) -> found = got; lookupFromCopy = copied; lookupProblem = null; jumpToResults = jump }
                    .onFailure { error ->
                    if (error is LaptopError && error.notAPhone) return@post removed()
                    found = null
                    lookupProblem = if (error is LaptopError && error.message == "Not here") getString(R.string.lookup_old_pc_line)
                    else error.message ?: getString(R.string.error_unreachable)
                }
                if (screen == Screen.LOOKUP) showLookup(inPlace = true)
            }
        }
    }

    private fun lookUp(typed: String) {
        lookupTyped = typed.trim()
        if (lookupTyped.isEmpty()) {
            lookupProblem = getString(R.string.lookup_type_first)
            lookup = null
            return showLookup(inPlace = true)
        }
        hideKeyboard()
        val typed = lookupTyped
        io.execute {
            val outcome = runCatching {
                val stop = blocked()
                askOrCopy(R.string.needs_lookup, { Lookup.parse(laptop.reach("GET", "/app/lookup?code=" + Uri.encode(typed))) to null },
                    { offline?.lookup(typed, stop)?.let { Lookup.parse(it) to stop } })
            }
            main.post {
                outcome.onSuccess { (got, copied) ->
                    lookup = got.first
                    lookupFromCopy = copied
                    totalsBlocked = got.second
                    lookupProblem = if (got.first.found) null else getString(R.string.lookup_none, got.first.code)
                }
                    .onFailure { error ->
                        if (error is LaptopError && error.notAPhone) return@post removed()
                        lookup = null
                        lookupProblem = if (error is LaptopError && error.message == "Not here") getString(R.string.lookup_old_pc)
                        else error.message ?: getString(R.string.error_unreachable)
                    }
                if (screen != Screen.LOOKUP) return@post
                val shown = lookup
                if (shown != null && shown.found) inward { showLoan(shown.id, shown) } else showLookup(inPlace = true)
            }
        }
    }

    /** One loan's details (it slides in from the right); Back returns to the results where they were. */
    private fun showLoan(id: Int, known: Lookup? = null) {
        if (id != loanId || known != null) places.remove(Screen.LOAN) // another loan starts at its top
        loanId = id
        shownLoan = known
        loanProblem = null
        renderLoan()
        if (known == null) fetchLoan()
    }

    private fun fetchLoan() {
        val id = loanId
        io.execute {
            val outcome = runCatching {
                val stop = blocked()
                askOrCopy(R.string.needs_lookup, { Lookup.parse(laptop.reach("GET", "/app/loans/$id")) to null },
                    { offline?.loan(id.toLong(), stop)?.let { Lookup.parse(it) to stop } })
            }
            main.post {
                if (screen != Screen.LOAN || loanId != id) return@post
                refreshed()
                outcome.onSuccess { (got, copied) ->
                    shownLoan = got.first; lookupFromCopy = copied; totalsBlocked = got.second; loanProblem = null
                }.onFailure { error ->
                    if (error is LaptopError && error.notAPhone) return@post removed()
                    loanProblem = error.message ?: getString(R.string.error_unreachable)
                }
                renderLoan()
            }
        }
    }

    private fun renderLoan() {
        val shown = shownLoan
        val parts = mutableListOf<View>()
        when {
            shown != null && shown.found -> {
                if (lookupFromCopy) parts += copyMark(totals = shown.active)
                parts += loanCard(shown)
            }
            loanProblem != null -> parts += ui.note(loanProblem ?: "", false)
            else -> parts += ui.text(getString(R.string.loading), 17f, R.color.secondary)
        }
        parts += ui.button(getString(if (byCode) R.string.back else R.string.lookup_back), Ui.Kind.QUIET) { backToLookup() }
        val body = pageBody
        if (screen == Screen.LOAN && body != null) {
            fill(body, parts)
            updateChrome()
        } else {
            show(Screen.LOAN, tabPage(Screen.LOOKUP, getString(R.string.lookup_title), parts) { pulled(Screen.LOAN) })
        }
    }

    private fun backToLookup() = outward { showLookup() }

    /**
     * A loan, read-only (0.2.3: smaller and tighter, so most of it fits on one screen): the item
     * number and the customer side by side at the top, the status as a coloured tag in the top
     * corner; the type and the address small under them; the other facts in two columns; what
     * the tag leaves out in red; and today's total to redeem highlighted at the bottom.
     */
    private fun loanCard(found: Lookup): View {
        val keep = { words: String -> words.replace(' ', ' ') } // a value breaks only between its parts
        val who = FitRow(this, ui.dp(12), ui.dp(2)).apply {
            addView(ui.text(found.code, 26f, bold = true).apply { maxLines = 1 })
            addView(ui.text(found.name, 20f, bold = true))
        }
        val top = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            addView(who, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            addView(ui.statusTag(found.tag, found.tagKey).apply { maxWidth = ui.dp(180) },
                LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { leftMargin = ui.dp(10) })
        }
        val under = FitRow(this, ui.dp(10), ui.dp(4)).apply {
            addView(ui.tag(found.type, found.typeKey))
            if (found.address.isNotEmpty()) addView(ui.text(found.address, 15f, R.color.secondary))
        }
        val cells = mutableListOf<Pair<String, CharSequence>>(
            getString(R.string.lookup_pawned) to "${keep(found.pawnDate)} · ${keep(found.original)}",
            getString(R.string.lookup_amount) to getString(R.string.lookup_amount_short, keep(found.amount), keep(found.rate)),
            getString(R.string.lookup_forfeit) to keep(found.forfeit),
            getString(R.string.lookup_item) to found.description,
        )
        if (found.closed.isNotEmpty()) cells += getString(R.string.lookup_closed) to keep(found.closed)
        val card = ui.card(gap = 0)
        card.add(top)
        card.add(under, top = ui.dp(6))
        card.add(ui.pairs(cells), top = ui.dp(16))
        found.extra.forEach { card.add(ui.text(it, 15f, R.color.bad, bold = true), top = ui.dp(10)) }
        if (found.total.isNotEmpty()) {
            card.add(ui.totalBox(getString(R.string.lookup_total), getString(R.string.lookup_found_amount, found.total),
                getString(R.string.lookup_total_detail, found.interest, found.months)), top = ui.dp(16))
        }
        return card
    }

    // ------------------------------------------------------------ More

    private fun showMore() {
        if (!saved.isSetUp) return showSetup(null)
        val parts = mutableListOf<View>()
        if (screen == Screen.MORE || result?.first == getString(R.string.buzz_notify_refused)) result?.let { parts += ui.note(it.first, it.second) }
        if (saved.isBackup) return showMoreBackup(parts)
        parts += ui.button(getString(R.string.today_title), Ui.Kind.SECOND) { inward { showToday() } }
        parts += ui.button(getString(R.string.recent_title), Ui.Kind.SECOND) { inward { showHistory() } }
        parts += ui.button(getString(R.string.change_title), Ui.Kind.SECOND) { inward { showChangePassword() } }
        parts += buzzCard()
        parts += ui.button(getString(R.string.about_title), Ui.Kind.SECOND) { inward { showAbout() } }
        show(Screen.MORE, tabPage(Screen.MORE, getString(R.string.more_title), parts))
        startPolling()
    }

    /** 24 Nov 2026: More on the shop's backup phone: its copy, Restore a PC, About; no OKs, no money of the day. */
    private fun showMoreBackup(parts: MutableList<View>) {
        val note = runCatching { Copies.get(this).state()?.note }.getOrNull().orEmpty()
        if (note.isNotEmpty()) { // 0.3.0: the PC was restored from an older backup; this phone had newer records
            parts += ui.notice(getString(R.string.copy_newer_title), note)
            parts += ui.button(getString(R.string.copy_note_ok), Ui.Kind.QUIET) {
                runCatching { Copies.get(this).clearNote() }
                showMore()
            }
        }
        val free = Buzz.unrestricted(this)
        val card = ui.card(ui.text(getString(R.string.backup_title), 20f, bold = true),
            ui.text(getString(R.string.backup_hint), 16f, R.color.secondary),
            ui.text(copyFacts(), 16f),
            ui.text(getString(if (RestoreCodes.guard(this).has()) R.string.backup_restore_code_set else R.string.backup_restore_code_none),
                16f, if (RestoreCodes.guard(this).has()) R.color.secondary else R.color.amber_ink, bold = !RestoreCodes.guard(this).has()),
            gap = 8)
        card.add(ui.note(getString(if (free) R.string.buzz_battery_ok else R.string.backup_battery_not), free), top = ui.dp(10))
        if (!free) card.add(ui.button(getString(R.string.buzz_battery_button), Ui.Kind.SECOND) { askBattery() }, top = ui.dp(10))
        parts += card
        if (runCatching { Copies.get(this).has() }.getOrDefault(false)) { // 0.3.0: a new or repaired PC
            parts += ui.button(getString(R.string.more_restore), Ui.Kind.SECOND) { inward { showRestore() } }
        }
        parts += ui.button(getString(R.string.about_title), Ui.Kind.SECOND) { inward { showAbout() } }
        show(Screen.MORE, tabPage(Screen.MORE, getString(R.string.more_title), parts))
        startPolling()
    }

    // ------------------------------------------------------------ restore a PC from this phone (0.3.0, stage 5)

    private var scanForRestore = false // the camera reads a PC's restore code, not Admin's Add a phone code
    private var restoring: String? = null // the code of the restore this phone's copy went to (its answers are watched)
    private var codeRightFor: String? = null // 24 Nov 2026: the PC's code the boss typed the right restore code for
    private var restoreAddress: String? = null

    /** A copy this phone can send: its newest, the one before the last refresh, or a nightly one (`name`: a saved one). */
    private data class Sendable(val kind: String, val name: String?, val title: String, val time: String, val made: String,
                                val change: Long)

    private fun sendables(): List<Sendable> {
        val store = runCatching { Copies.get(this) }.getOrNull() ?: return emptyList()
        val state = runCatching { store.state() }.getOrNull() ?: return emptyList()
        val newestAt = saved.caughtUpAt.ifEmpty { state.builtAt }
        val list = mutableListOf(Sendable("newest", null, getString(R.string.restore_newest),
            runCatching { Words.logTime(newestAt) }.getOrDefault(newestAt), newestAt, state.change))
        val kept = runCatching { store.saved() }.getOrDefault(emptyList())
        kept.filter { it.kind == CopyStore.BEFORE_REFRESH }.forEach { c ->
            list += Sendable(c.kind, c.name, getString(R.string.restore_before), Words.logTime(c.madeAt), c.madeAt, c.change)
        }
        kept.filter { it.kind == CopyStore.NIGHTLY }.sortedByDescending { it.day }.forEach { c ->
            list += Sendable(c.kind, c.name, getString(R.string.restore_nightly), Calc.formatDate(LocalDate.parse(c.day)),
                "${c.day} 00:00:00", c.change)
        }
        return list
    }

    /** More → Restore a PC from this phone: what to do on the PC, then the camera for its QR code. */
    private fun showRestore(problem: String? = null) {
        if (!saved.isSetUp) return showSetup(null)
        restoring = null
        val parts = mutableListOf<View>(
            ui.card(
                ui.text(getString(R.string.restore_steps_title), 20f, bold = true),
                ui.text(getString(R.string.restore_step1), 18f),
                ui.text(getString(R.string.restore_step2), 18f),
                ui.text(getString(R.string.restore_step3), 18f),
            ),
        )
        if (problem != null) parts += ui.note(problem, false)
        parts += ui.button(getString(R.string.restore_scan)) {
            scanForRestore = true
            if (checkSelfPermission(Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED) showScan(forRestore = true)
            else askCamera.launch(Manifest.permission.CAMERA)
        }
        parts += ui.button(getString(R.string.back), Ui.Kind.QUIET) { outward { showMore() } }
        show(Screen.RESTORE, tabPage(Screen.MORE, getString(R.string.restore_title), parts))
    }

    private fun onRestoreScanned(link: SetupLink?) {
        scanForRestore = false
        when {
            link == null -> showRestore(getString(R.string.restore_not_ours))
            !link.restore -> showRestore(getString(R.string.restore_add_code))
            sendables().isEmpty() -> showRestore(getString(R.string.about_copy_none))
            !RestoreCodes.guard(this).has() -> showRestore(getString(R.string.restore_code_none))
            else -> showRestoreCode(link)
        }
    }

    /**
     * 24 Nov 2026: the restore code (the boss chose it on the PC), before the copies and the phone's PIN.
     * 5 wrong tries lock Restore for an hour; each is told to the shop's laptop (History).
     */
    private fun showRestoreCode(link: SetupLink, problem: String? = null) {
        codeRightFor = null
        val guard = RestoreCodes.guard(this)
        val locked = guard.lockedMs()
        val field = ui.field(getString(R.string.restore_code_field), password = true).apply {
            inputType = InputType.TYPE_CLASS_NUMBER or InputType.TYPE_NUMBER_VARIATION_PASSWORD
            typeface = Fonts.of(this@MainActivity, false) // (a password box would turn to a typewriter font)
            imeOptions = EditorInfo.IME_ACTION_DONE
        }
        val next = ui.button(getString(R.string.restore_code_next)) { checkCode(link, field.text.toString()) }
        field.setOnEditorActionListener { _, action, event ->
            // Enter once: the keyboard's Done, or a key's press (not its release too: that would be a second try)
            val enter = action == EditorInfo.IME_ACTION_DONE || (event?.keyCode == KeyEvent.KEYCODE_ENTER && event.action == KeyEvent.ACTION_DOWN)
            if (enter && next.isEnabled) checkCode(link, field.text.toString())
            true
        }
        val parts = mutableListOf<View>(ui.card(
            ui.text(getString(R.string.restore_code_ask), 20f, bold = true),
            ui.text(getString(R.string.restore_code_hint), 16f, R.color.secondary),
            field, next, gap = 12))
        val note = if (locked > 0) {
            val minutes = ((locked + 59_999) / 60_000).toInt()
            resources.getQuantityString(R.plurals.restore_code_locked, minutes, minutes)
        } else problem
        if (note != null) parts.add(0, ui.note(note, false)) // above the box: the keyboard never hides it
        if (locked > 0) { // greyed while locked: nothing can be typed
            needsLaptop(next)
            field.isEnabled = false
            field.alpha = 0.45f
            hideKeyboard()
        }
        parts += ui.button(getString(R.string.cancel), Ui.Kind.QUIET) { showRestore() }
        show(Screen.RESTORE, tabPage(Screen.MORE, getString(R.string.restore_code_title), parts))
        if (locked <= 0) field.requestFocus()
    }

    private var checkingCode = false // one try at a time

    private fun checkCode(link: SetupLink, typed: String) {
        if (checkingCode) return
        checkingCode = true
        hideKeyboard()
        val pc = link.addresses.firstOrNull().orEmpty()
        io.execute {
            val checked = runCatching { RestoreCodes.guard(this).check(typed.trim(), pc) }
            main.post {
                checkingCode = false
                when (val answer = checked.getOrElse { error -> return@post showRestore(error.message ?: error.javaClass.simpleName) }) {
                    RestoreGuard.Checked.Right -> {
                        codeRightFor = link.code
                        showRestoreChoose(link)
                    }
                    is RestoreGuard.Checked.Wrong -> {
                        Buzz.nudge(this) // the laptop hears of it soon
                        showRestoreCode(link, resources.getQuantityString(R.plurals.restore_code_wrong, answer.left, answer.left))
                    }
                    is RestoreGuard.Checked.Locked -> {
                        Buzz.nudge(this)
                        showRestoreCode(link)
                    }
                    RestoreGuard.Checked.NotSet -> showRestore(getString(R.string.restore_code_none))
                }
            }
        }
    }

    /** Which copy goes to the PC: the newest, the one before the last refresh, or a nightly one. */
    private fun showRestoreChoose(link: SetupLink) {
        val parts = mutableListOf<View>(ui.text(getString(R.string.restore_choose_hint), 17f, R.color.secondary))
        sendables().forEach { c ->
            parts += ui.card(
                ui.text(c.title, 19f, bold = true),
                ui.text(getString(R.string.restore_copy_detail, c.time, Calc.formatKs(c.change)), 16f, R.color.secondary),
                ui.button(getString(R.string.restore_send)) { sendCopy(link, c) },
                gap = 8,
            )
        }
        parts += ui.button(getString(R.string.cancel), Ui.Kind.QUIET) { showRestore() }
        show(Screen.RESTORE, tabPage(Screen.MORE, getString(R.string.restore_choose_title), parts))
    }

    /** While the copy goes to the PC and the PC checks it: what is happening, and Cancel. */
    private fun showRestoreWait(what: String, hint: String? = null, cancel: (() -> Unit)? = null) {
        val spinner = ProgressBar(this).apply { isIndeterminate = true }
        val parts = mutableListOf<View>(ui.card(spinner, ui.text(what, 20f, bold = true).apply { gravity = Gravity.CENTER }))
        if (hint != null) parts += ui.text(hint, 17f, R.color.secondary)
        if (cancel != null) parts += ui.button(getString(R.string.cancel), Ui.Kind.SECOND) { cancel() }
        show(Screen.RESTORE_WAIT, tabPage(Screen.MORE, getString(R.string.restore_title), parts))
    }

    /** The chosen copy, ready (its fingerprint), then the boss's fingerprint: the key signs the PC's code and the copy's fingerprint. */
    private fun sendCopy(link: SetupLink, copy: Sendable) {
        if (codeRightFor != link.code) return showRestoreCode(link) // never without the restore code
        val key = Keys.publicKey() ?: return showRestore(getString(R.string.error_key_gone))
        showRestoreWait(getString(R.string.restore_preparing))
        io.execute {
            val prepared = runCatching {
                val store = Copies.get(this)
                if (copy.name == null) {
                    val out = ByteArrayOutputStream()
                    val (mark, _) = store.export(out)
                    out.toByteArray() to mark
                } else {
                    store.openSaved(copy.name) to store.saved().first { it.name == copy.name }.fingerprint
                }
            }
            main.post {
                val (body, mark) = prepared.getOrElse { error ->
                    showRestore(error.message ?: error.javaClass.simpleName)
                    return@post
                }
                Keys.confirmAndSign(this, getString(R.string.restore_prompt), getString(R.string.restore_prompt_sub, copy.title, copy.time),
                    Protocol.restoreMessage(link.code, mark)) { proof, problem ->
                    if (proof == null) showRestore(problem ?: getString(R.string.error_refused))
                    else sendTo(link, copy, body, key, proof)
                }
            }
        }
    }

    private fun enc(value: String): String = URLEncoder.encode(value, "UTF-8")

    /** To the PC that showed the code (by its key's pin only); then its answers, until it is restored or not. */
    private fun sendTo(link: SetupLink, copy: Sendable, body: ByteArray, key: String, proof: String) {
        val code = link.code
        restoring = code
        restoreAddress = null
        val ticket = Protocol.b64u(ByteArray(24).also { SecureRandom().nextBytes(it) }) // its answer (its token) only to this phone
        val cancel = { cancelRestore(code, link) }
        showRestoreWait(getString(R.string.restore_finding), cancel = cancel)
        io.execute {
            val outcome = runCatching {
                val address = laptop.find(link.pin, link.port, link.addresses, keep = false)
                restoreAddress = address
                main.post { if (restoring == code) showRestoreWait(getString(R.string.restore_sending), cancel = cancel) }
                val query = listOf("code" to code, "phone" to saved.phoneName, "key" to key, "proof" to proof, "ticket" to ticket,
                    "kind" to copy.kind, "made" to copy.made).joinToString("&") { (name, value) -> "$name=${enc(value)}" }
                laptop.upload("/app/restore/copy?$query", body, address, link.pin, link.port)
                address
            }
            outcome.onSuccess { address -> watchRestore(link, address, ticket, cancel) }
                .onFailure { error -> endRestore(code) { showRestore(error.message ?: error.javaClass.simpleName) } }
        }
    }

    private fun endRestore(code: String, then: () -> Unit) {
        main.post {
            if (restoring == code) {
                restoring = null
                then()
            }
        }
    }

    /** The PC's answers: checking, then asking on the PC, then restored (this phone is added to it) or not. */
    private fun watchRestore(link: SetupLink, address: String, ticket: String, cancel: () -> Unit) {
        val code = link.code
        Thread({
            var where = address
            var heard = SystemClock.elapsedRealtime()
            val started = heard
            var shown = ""
            while (restoring == code) {
                val answer = try {
                    laptop.call("GET", "/app/restore/state?code=${enc(code)}&ticket=${enc(ticket)}", address = where,
                        pin = link.pin, port = link.port, token = null, timeoutMs = 3000).also { heard = SystemClock.elapsedRealtime() }
                } catch (error: LaptopError) {
                    if (!error.unreachable) return@Thread endRestore(code) { showRestore(error.message) }
                    if (SystemClock.elapsedRealtime() - heard > RESTORE_LOST_MS) {
                        return@Thread endRestore(code) { showRestore(getString(R.string.restore_lost)) }
                    }
                    runCatching { where = laptop.find(link.pin, link.port, listOf(where) + link.addresses, keep = false) }
                    null
                }
                when (val state = answer?.optString("state").orEmpty()) {
                    "checking", "ready" -> if (state != shown) {
                        shown = state
                        main.post {
                            if (restoring == code) {
                                if (state == "checking") showRestoreWait(getString(R.string.restore_checking), cancel = cancel)
                                else showRestoreWait(getString(R.string.restore_ready), getString(R.string.restore_ready_hint), cancel)
                            }
                        }
                    }
                    "restored" -> {
                        val token = answer!!.optString("token")
                        val at = where
                        if (token.isNotEmpty()) {
                            main.post { restoredOn(link, at, token, answer.optString("computer")) }
                            return@Thread
                        }
                    }
                    "failed" -> return@Thread endRestore(code) { showRestore(getString(R.string.restore_failed, answer!!.optString("problem"))) }
                    "cancelled" -> return@Thread endRestore(code) { showRestore(getString(R.string.restore_cancelled)) }
                }
                if (SystemClock.elapsedRealtime() - started > RESTORE_LONGEST_MS) {
                    return@Thread endRestore(code) { showRestore(getString(R.string.restore_lost)) }
                }
                try { Thread.sleep(RESTORE_POLL_MS) } catch (stopped: InterruptedException) { return@Thread }
            }
        }, "boss-ok-restore").start()
    }

    /** Cancel on the phone: the PC is told (nothing is restored), and this page again. */
    private fun cancelRestore(code: String, link: SetupLink) {
        if (restoring != code) return
        restoring = null
        val address = restoreAddress
        if (address != null) io.execute {
            runCatching { laptop.call("POST", "/app/restore/cancel", JSONObject().put("code", code), address = address,
                pin = link.pin, port = link.port, token = null, timeoutMs = 3000) }
        }
        showRestore(getString(R.string.restore_cancelled_here))
    }

    /** Restored on the PC: this phone is linked to it now (its copy refreshes from the restored records). */
    private fun restoredOn(link: SetupLink, address: String, token: String, computer: String) {
        if (restoring != link.code) return
        restoring = null
        saved.pin = link.pin
        saved.port = link.port
        saved.address = address
        saved.addresses = listOf(address) + link.addresses
        saved.computer = computer
        saved.token = token
        saved.pcLatest = -1L // what the old laptop said of its copy counts no more
        saved.kind = Kinds.BACKUP // 24 Nov 2026: the PC adds a phone that restored it back as the shop's backup phone
        saved.kindHeard = true
        shell = null
        Buzz.startIfNeeded(this)
        Buzz.nudge(this)
        status = getString(R.string.status_looking) to null
        val parts = listOf<View>(
            ui.note(getString(R.string.restore_done_title, computer), true),
            ui.text(getString(R.string.restore_done), 18f),
            ui.button(getString(R.string.restore_done_ok)) { goTab(homeScreen()) { home() } },
        )
        show(Screen.RESTORE, tabPage(Screen.MORE, getString(R.string.restore_title), parts))
    }

    // ------------------------------------------------------------ the buzz (B3)

    private fun buzzCard(): View {
        val switch = Switch(this).apply {
            text = getString(R.string.buzz_switch)
            textSize = 20f
            setTextColor(ui.color(R.color.text))
            typeface = Fonts.of(this@MainActivity, bold = true)
            isChecked = saved.buzz
            minHeight = ui.dp(56)
            setOnCheckedChangeListener { _, on -> if (on) buzzOn() else buzzOff() }
        }
        val card = ui.card(switch, ui.text(getString(if (saved.buzz) R.string.buzz_on_hint else R.string.buzz_off_hint),
            16f, R.color.secondary), gap = 6)
        if (saved.buzz) {
            val free = Buzz.unrestricted(this)
            card.add(ui.note(getString(if (free) R.string.buzz_battery_ok else R.string.buzz_battery_not), free), top = ui.dp(10))
            if (!free) card.add(ui.button(getString(R.string.buzz_battery_button), Ui.Kind.SECOND) { askBattery() }, top = ui.dp(10))
        }
        return card
    }

    private fun buzzOn() {
        if (Build.VERSION.SDK_INT >= 33 &&
            checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            return askNotify.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
        saved.buzz = true
        Buzz.startIfNeeded(this)
        showMore()
        if (!Buzz.unrestricted(this)) askBattery()
    }

    private fun buzzOff() {
        saved.buzz = false
        Buzz.clear(this)
        Buzz.startIfNeeded(this) // 24 Nov 2026: an approval phone keeps no copy: no background connection without the buzz
        showMore()
    }

    /** Android's own question: "Let Boss OK always run in the background?" (the battery's "Unrestricted"). */
    @android.annotation.SuppressLint("BatteryLife") // the buzz is what the boss chose; it needs to run with the screen off
    private fun askBattery() {
        startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
    }

    // ------------------------------------------------------------ asking the laptop while the app is open

    private val tabScreens = setOf(Screen.ITEMS, Screen.ITEM, Screen.APPROVE, Screen.LOOKUP, Screen.LOAN, Screen.MORE,
        Screen.PASSWORD, Screen.HISTORY, Screen.CHANGE_PASSWORD, Screen.ABOUT, Screen.TODAY, Screen.RESTORE, Screen.RESTORE_WAIT)

    private val poll = object : Runnable {
        override fun run() {
            main.removeCallbacks(this)
            if (!resumed || !saved.isSetUp || screen !in tabScreens) return
            if (hasRecords() && Kinds.forgetDue(saved.isBackup, heardAt, SystemClock.elapsedRealtime())) forgetRecords()
            fetch()
            if (screen == Screen.ITEMS) fetchList()
            if (screen == Screen.TODAY) fetchToday()
            if (screen == Screen.ITEM && SystemClock.elapsedRealtime() - lastList >= POLL_MS) {
                lastList = SystemClock.elapsedRealtime()
                fetchItem()
            }
            countdown?.let { label -> waiting?.let { label.text = getString(R.string.request_left, clock(secondsLeft(it))) } }
            main.postDelayed(this, TICK_MS)
        }
    }

    private fun startPolling() {
        main.removeCallbacks(poll)
        main.post(poll)
    }

    private fun fetch() {
        val now = SystemClock.elapsedRealtime()
        if (fetching || now - lastFetch < POLL_MS) return
        fetching = true
        lastFetch = now
        val mayLook = now - lastFind > FIND_EVERY_MS
        io.execute {
            val outcome = runCatching {
                val body = try {
                    laptop.call("GET", "/app/requests")
                } catch (error: LaptopError) {
                    if (!error.unreachable || !mayLook) throw error
                    lastFind = SystemClock.elapsedRealtime()
                    laptop.call("GET", "/app/requests", address = laptop.find())
                }
                kindFrom(body)
                Waiting.list(body)
            }
            main.post {
                fetching = false
                // 24 Nov 2026: Admin changed this phone's kind (heard here or by the background connection): its pages
                if (outcome.isSuccess && screen in tabScreens && shell != null && shellBackup != saved.isBackup) return@post kindChanged()
                onFetched(outcome)
            }
        }
    }

    private fun onFetched(outcome: Result<List<Waiting>>) {
        if (screen !in tabScreens) return
        if (screen == Screen.APPROVE) refreshed()
        val before = Triple(waiting?.id, status, result)
        outcome.onSuccess { found ->
            heardAt = SystemClock.elapsedRealtime()
            // The laptop is back: the background connection asks at once (not after its pause), so the copy catches up
            if (before.second.second != true) Buzz.nudge(this)
            status = getString(R.string.status_connected, saved.computer) to true
            val next = found.firstOrNull()
            if (next != null && next.id != waiting?.id) result = null // a new request: the old answer goes
            waiting = next
            waitingRead = SystemClock.elapsedRealtime()
        }.onFailure { error ->
            if (error is LaptopError && error.notAPhone) return removed()
            status = (error.message ?: getString(R.string.error_unreachable)) to false
            waiting = null
        }
        // Nothing new from the laptop: the bar is still drawn again when its look changes by itself
        // (0.3.0: the copy turns 15 minutes old while the boss stays on one page: amber)
        if (Triple(waiting?.id, status, result) == before && lookOf(freshness()) == chromeLook) return
        if (screen == Screen.APPROVE && (waiting?.id != before.first || result != before.third)) showApprove()
        else updateChrome() // the header's dot, the bars and the badge
    }

    /** Removed on the PC (or set up again): this phone starts again from the beginning, and its copy goes (0.3.0). */
    private fun removed() {
        saved.forget()
        Keys.delete()
        runCatching { Copies.forget(this) }
        RestoreCodes.forget(this) // 24 Nov 2026
        waiting = null
        result = null
        status = "" to null
        list = null
        listNote = null
        todayData = null
        lookup = null
        found = null
        shownLoan = null
        places.clear()
        showSetup(getString(R.string.setup_removed))
    }

    /** The laptop's answer; `tick`: an approval, which shows a green tick for a moment first. */
    private fun answered(outcome: Result<JSONObject>, done: String, tick: Boolean = false) {
        if (screen == Screen.PASSWORD) pendingMotion = Motion.OUT_TO_RIGHT
        outcome.onSuccess { result = done to true }.onFailure { error ->
            if (error is LaptopError && error.notAPhone) return removed()
            result = (error.message ?: getString(R.string.error_refused)) to false
        }
        waiting = null
        lastFetch = 0L
        if (tick && outcome.isSuccess && ui.moving) {
            showApprove(ticked = done)
            main.postDelayed({ if (screen == Screen.APPROVE) showApprove() }, TICK_SHOWN_MS)
        } else {
            showApprove()
        }
    }

    private fun approve(request: Waiting) {
        // Android draws this box in the phone's own font: only the kind, no Burmese name.
        Keys.confirmAndSign(this, getString(R.string.approve_prompt, request.kind),
            getString(R.string.request_on, request.computer), Protocol.approveMessage(request.id, request.challenge)) { signature, problem ->
            if (signature == null) {
                result = (problem ?: getString(R.string.error_refused)) to false
                return@confirmAndSign showApprove()
            }
            io.execute {
                val outcome = runCatching {
                    laptop.reach("POST", "/app/approve", JSONObject().put("id", request.id).put("signature", signature))
                }
                main.post { answered(outcome, getString(R.string.result_approved, request.action), tick = true) }
            }
        }
    }

    private fun refuse(request: Waiting) {
        io.execute {
            val outcome = runCatching { laptop.reach("POST", "/app/refuse", JSONObject().put("id", request.id)) }
            main.post { answered(outcome, getString(R.string.result_refused, request.action)) }
        }
    }

    private fun showPassword(request: Waiting) {
        val field = ui.field(getString(R.string.password_hint), password = true)
        val problem = ui.note("", false).apply { visibility = View.GONE }
        val send = ui.button(getString(R.string.password_send)) {
            val password = field.text.toString()
            if (password.isEmpty()) {
                problem.text = getString(R.string.password_type_first)
                problem.visibility = View.VISIBLE
                return@button
            }
            io.execute {
                val outcome = runCatching {
                    laptop.reach("POST", "/app/password", JSONObject().put("id", request.id).put("password", password))
                }
                main.post {
                    val error = outcome.exceptionOrNull() as? LaptopError
                    val wrong = error != null && !error.notAPhone && !error.unreachable &&
                        error.message?.startsWith("This request is") != true
                    if (wrong) { // stay here and try again (5 wrong in a row, then a wait)
                        problem.text = error?.message
                        problem.visibility = View.VISIBLE
                        field.setText("")
                    } else {
                        answered(outcome, getString(R.string.result_approved, request.action), tick = true)
                    }
                }
            }
        }
        show(Screen.PASSWORD, tabPage(Screen.APPROVE, getString(R.string.password_title), listOf(
            ui.card(ui.text(request.action, 22f, bold = true), ui.text(getString(R.string.password_explain), 17f, R.color.secondary),
                field, send),
            problem, back { showApprove() },
        )))
        field.requestFocus()
    }

    // ------------------------------------------------------------ Today (0.2.4)

    /**
     * Today, live and read-only: Total collected (Reports' own figure), the items given back and
     * the receipts still with the boss; what is not done yet; and the closing summary: when it
     * goes, when it was sent, or, if money came in after it, "Changed after the summary at …" and
     * what it said. It updates by itself; pull it down to refresh. `again`: drawn again in place.
     */
    private fun showToday(again: Boolean = false) {
        if (!saved.isSetUp) return showSetup(null)
        if (saved.isBackup) return showMore() // 24 Nov 2026: no money of the day on the backup phone
        // 27 Nov 2026: the summary's notification stays until he swipes it away (or the next opening time)
        show(Screen.TODAY, tabPage(Screen.MORE, getString(R.string.today_title), todayParts()) { pulled(Screen.TODAY) })
        if (!again) {
            startPolling()
            fetchToday(now = true)
        }
    }

    private fun todayParts(): List<View> {
        val parts = mutableListOf<View>()
        val data = todayData
        val kept = if (data == null && todayAway && !saved.isBackup) saved.summaryKept() else null
        if (kept != null) { // 27 Nov 2026: away from the laptop, the closing summary he was sent, until opening time
            parts += keptSummary(kept)
            parts += back { showMore() }
            return parts
        }
        if (data == null) {
            parts += when {
                todayOld -> ui.note(getString(R.string.today_old_pc), null)
                todayProblem != null -> ui.note(todayProblem!!, false)
                else -> small(getString(R.string.loading))
            }
            parts += back { showMore() }
            return parts
        }
        if (todayFromCopy) parts += copyMark(totals = true) // 0.3.0: from the copy, for the phone's date
        else todayProblem?.let { parts += ui.bar(it, amber = true) } // the figures below are from the last answer
        if (todayFromCopy && totalsBlocked != null) { // no figures of the phone's own: they could be wrong
            parts += small(getString(R.string.today_read_only))
            parts += back { showMore() }
            return parts
        }
        parts += ui.totalBox(getString(R.string.today_collected),
            if (data.nothing) getString(R.string.today_nothing) else getString(R.string.lookup_found_amount, data.collected),
            getString(R.string.today_collected_detail))
        parts += ui.card(ui.pairs(listOf(
            getString(R.string.today_items_out) to data.itemsOut.toString(),
            getString(R.string.today_with_you) to data.withBoss.toString(),
        )))
        if (data.warning.isNotEmpty()) parts += ui.notice(getString(R.string.today_not_done), data.warning)
        if (data.changed.isNotEmpty()) parts += ui.notice(data.changed, data.said)
        else parts += ui.text(data.summary, 16f, R.color.secondary, bold = true)
        // 24 Nov 2026: the last USB backup, the shop's backup phone (amber when something is to do)
        data.notes.forEach { parts += if (it.warn) ui.notice(it.text, "") else ui.text(it.text, 16f, R.color.secondary) }
        parts += small(getString(R.string.today_read_only))
        parts += back { showMore() }
        return parts
    }

    /** The closing summary this phone was sent, as it was (no customer's name), while the laptop isn't connected. */
    private fun keptSummary(kept: Summary): List<View> {
        val parts = mutableListOf<View>(ui.card(
            ui.text(getString(R.string.today_kept_title, kept.time), 20f, bold = true),
            ui.text(kept.line, 18f),
            gap = 10,
        ))
        if (kept.warning.isNotEmpty()) parts += ui.notice(getString(R.string.today_not_done), kept.warning)
        kept.notes.forEach { parts += if (it.warn) ui.notice(it.text, "") else ui.text(it.text, 16f, R.color.secondary) }
        val until = kept.until()?.let { copyTime(it) } ?: "–"
        parts += small(getString(R.string.today_kept_hint, until))
        return parts
    }

    /** The figures from the laptop; drawn again only if they changed. `now`: not waiting for the next poll. */
    private fun fetchToday(now: Boolean = false) {
        val at = SystemClock.elapsedRealtime()
        if (todayFetching || (!now && at - lastToday < TODAY_POLL_MS)) return
        todayFetching = true
        lastToday = at
        io.execute {
            val outcome = runCatching {
                val stop = blocked()
                askOrCopy(R.string.needs_today, { Today.parse(laptop.reach("GET", "/app/today")) to null },
                    { offline?.todayPage(stop)?.let { Today.parse(it) to stop } })
            }
            main.post {
                todayFetching = false
                if (screen == Screen.TODAY) refreshed()
                val before = Triple(todayData, todayProblem, todayOld) to (todayFromCopy to totalsBlocked)
                outcome.onSuccess { (got, copied) ->
                    todayData = got.first
                    todayFromCopy = copied
                    totalsBlocked = got.second
                    todayProblem = null
                    todayOld = false
                    todayAway = false
                }.onFailure { error ->
                    todayAway = error is LaptopError && error.unreachable
                    if (error is LaptopError && error.notAPhone) return@post removed()
                    if (error is LaptopError && error.message == "Not here") todayOld = true // an older PC app
                    else todayProblem = error.message ?: getString(R.string.error_unreachable)
                }
                if (screen == Screen.TODAY && (Triple(todayData, todayProblem, todayOld) to (todayFromCopy to totalsBlocked)) != before) {
                    showToday(again = true)
                }
            }
        }
    }

    // ------------------------------------------------------------ the boss's recent OKs

    private var historyList: LinearLayout? = null

    private fun showHistory() {
        val list = ui.column()
        list.add(ui.text(getString(R.string.loading), 17f, R.color.secondary))
        historyList = list
        show(Screen.HISTORY, tabPage(Screen.MORE, getString(R.string.recent_title),
            listOf(small(getString(R.string.recent_subtitle)), list, back { showMore() })) { pulled(Screen.HISTORY) })
        loadHistory()
    }

    /** The recent OKs from the laptop, into the page (again, when it is pulled down). */
    private fun loadHistory() {
        val list = historyList ?: return refreshed()
        io.execute {
            val outcome = runCatching { PastOk.list(laptop.reach("GET", "/app/history")) }
            main.post {
                if (screen != Screen.HISTORY || historyList !== list) return@post
                refreshed()
                list.removeAllViews()
                outcome.onSuccess { oks ->
                    if (oks.isEmpty()) list.add(ui.card(ui.text(getString(R.string.recent_none), 18f)))
                    oks.forEachIndexed { index, ok -> list.add(pastCard(ok), top = if (index == 0) 0 else ui.dp(10)) }
                }.onFailure {
                    if (it is LaptopError && it.notAPhone) return@post removed()
                    list.add(ui.note(it.message ?: getString(R.string.error_unreachable), false))
                }
            }
        }
    }

    private fun pastCard(ok: PastOk): View {
        val (words, good) = when (ok.status) {
            "approved" -> when (ok.how) {
                "password on the PC" -> getString(R.string.past_approved_pc) to true
                "password on the phone" -> getString(R.string.past_approved_password, ok.phone) to true
                "the app" -> getString(R.string.past_approved_app, ok.phone) to true
                else -> getString(R.string.past_approved_web, ok.phone) to true
            }
            "refused" -> getString(R.string.past_refused, ok.phone) to false
            "expired" -> getString(R.string.past_expired) to null
            "cancelled" -> getString(R.string.past_cancelled) to null
            else -> getString(R.string.past_check_failed, ok.phone) to false
        }
        return ui.card(
            ui.text(ok.action, 19f, bold = true),
            ui.text(words, 16f, when (good) { true -> R.color.good; false -> R.color.bad; null -> R.color.secondary }, bold = true),
            ui.text(whenText(ok.at), 15f, R.color.secondary),
            gap = 4,
        )
    }

    private fun whenText(at: String): String = try {
        val parsed = SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.US).parse(at)
        SimpleDateFormat("d MMM yyyy · h:mm a", Locale.getDefault()).format(parsed!!)
    } catch (error: Exception) {
        at
    }

    // ------------------------------------------------------------ the boss password

    private fun showChangePassword() {
        val current = ui.field(getString(R.string.change_current), password = true)
        val new = ui.field(getString(R.string.change_new), password = true)
        val repeat = ui.field(getString(R.string.change_repeat), password = true)
        val holder = ui.column()
        val send = ui.button(getString(R.string.change_send)) {
            val body = JSONObject().put("current", current.text.toString()).put("new", new.text.toString())
                .put("repeat", repeat.text.toString())
            io.execute {
                val outcome = runCatching { laptop.reach("POST", "/app/change-password", body) }
                main.post {
                    if (screen != Screen.CHANGE_PASSWORD) return@post
                    val error = outcome.exceptionOrNull()
                    if (error is LaptopError && error.notAPhone) return@post removed()
                    holder.removeAllViews()
                    holder.add(ui.note(if (outcome.isSuccess) getString(R.string.change_done) else error?.message.orEmpty(),
                        outcome.isSuccess))
                    if (outcome.isSuccess) listOf(current, new, repeat).forEach { it.setText("") } else current.setText("")
                }
            }
        }
        show(Screen.CHANGE_PASSWORD, tabPage(Screen.MORE, getString(R.string.change_title),
            listOf(small(getString(R.string.change_subtitle)), ui.card(current, new, repeat, send, gap = 10), holder, back { showMore() })))
    }

    // ------------------------------------------------------------ this phone

    private fun showAbout() {
        val info = packageInfo()
        val version = info.versionName ?: getString(R.string.b0_unknown)
        val kept = KeptFacts.remember(getSharedPreferences("b0", MODE_PRIVATE), info.longVersionCode, version)
        val signer = info.signingInfo?.apkContentsSigners?.firstOrNull()?.toByteArray()
        val bio = getSystemService(BiometricManager::class.java).canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG)
        val lock = getSystemService(KeyguardManager::class.java).isDeviceSecure
        val rows = listOf(
            Triple(R.string.b0_version, kept.updatedFrom?.let { getString(R.string.b0_updated_from, version, it) }
                ?: getString(R.string.b0_first_install, version), null),
            Triple(R.string.b0_phone, Facts.phoneName(Build.MANUFACTURER, Build.MODEL), null),
            Triple(R.string.b0_android, getString(R.string.b0_android_value, Build.VERSION.RELEASE, Build.VERSION.SDK_INT), null),
            Triple(R.string.b0_fingerprint, getString(when {
                bio == BiometricManager.BIOMETRIC_SUCCESS -> R.string.b0_fingerprint_ready
                saved.isBackup -> R.string.b0_fingerprint_pin // 24 Nov 2026: its screen lock PIN is enough
                bio == BiometricManager.BIOMETRIC_ERROR_NONE_ENROLLED -> R.string.b0_fingerprint_none
                else -> R.string.b0_fingerprint_no_sensor
            }), if (saved.isBackup && bio != BiometricManager.BIOMETRIC_SUCCESS) null else bio == BiometricManager.BIOMETRIC_SUCCESS),
            Triple(R.string.b0_screen_lock, getString(if (lock) R.string.b0_screen_lock_set else R.string.b0_screen_lock_none), lock),
            Triple(R.string.b0_secure_chip, getString(
                if (packageManager.hasSystemFeature(PackageManager.FEATURE_STRONGBOX_KEYSTORE)) R.string.b0_strongbox
                else R.string.b0_no_strongbox), null),
            keysRow(), // 24 Nov 2026
            Triple(R.string.about_font, getString(R.string.about_font_value), null),
            Triple(R.string.about_laptop, if (saved.isSetUp) getString(R.string.about_laptop_value, saved.computer, saved.address, saved.port)
                else getString(R.string.about_not_set_up), null),
            Triple(R.string.about_kind, getString(when {
                !saved.isSetUp || !saved.kindHeard -> R.string.about_kind_not_yet
                saved.isBackup -> R.string.about_kind_backup
                else -> R.string.about_kind_approval
            }), null),
            Triple(R.string.about_copy, if (saved.isBackup) copyFacts() else getString(R.string.about_copy_approval), null), // 0.3.0
            Triple(R.string.about_restore_code, getString(when {
                !saved.isBackup -> R.string.about_restore_code_approval
                RestoreCodes.guard(this).has() -> R.string.about_restore_code_set
                else -> R.string.about_restore_code_none
            }), if (saved.isBackup) RestoreCodes.guard(this).has() else null),
            Triple(R.string.b0_signed_by, signer?.let { Facts.inLines(Facts.sha256Fingerprint(it)) } ?: getString(R.string.b0_unknown), null),
        )
        val card = ui.card()
        rows.forEach { (label, value, good) ->
            val mono = label == R.string.b0_signed_by
            card.add(ui.column().apply {
                add(ui.text(getString(label), 14f, R.color.secondary))
                add(ui.text(value, if (mono) 13f else 17f, when (good) { true -> R.color.good; false -> R.color.bad; null -> R.color.text },
                    bold = !mono).apply { if (mono) typeface = android.graphics.Typeface.MONOSPACE }, top = ui.dp(2))
            }, top = if (card.childCount == 0) 0 else ui.dp(14))
        }
        val parts = mutableListOf<View>(card)
        if (saved.isSetUp) parts += ui.button(getString(R.string.about_again), Ui.Kind.DANGER) { confirmSetUpAgain() }
        parts += ui.button(getString(R.string.back), Ui.Kind.QUIET) { if (saved.isSetUp) outward { showMore() } else showSetup(null) }
        if (saved.isSetUp) {
            show(Screen.ABOUT, tabPage(Screen.MORE, getString(R.string.about_title), listOf(small(getString(R.string.about_subtitle))) + parts))
        } else {
            show(Screen.ABOUT, page(ui.header(getString(R.string.about_title), getString(R.string.about_subtitle)), parts))
        }
    }

    /** Where the app's keys are kept (24 Nov 2026): the secure chip or the phone's secure area; never software only. */
    private fun keysRow(): Triple<Int, String, Boolean?> {
        fun words(level: String) = getString(when (level) {
            SecureKeys.STRONGBOX -> R.string.about_keys_strongbox
            SecureKeys.TEE -> R.string.about_keys_tee
            SecureKeys.SOFTWARE -> R.string.about_keys_software
            else -> R.string.about_keys_none
        })
        val sign = Keys.securityLevel()
        val levels = mutableListOf(sign)
        val lines = mutableListOf(getString(R.string.about_keys_sign, words(sign)))
        if (saved.isBackup) {
            val copy = CopyKey.securityLevel()
            levels += copy
            lines += getString(R.string.about_keys_copy, words(copy))
        }
        val good = when {
            levels.any { it == SecureKeys.SOFTWARE } -> false
            levels.all { SecureKeys.hardware(it) } -> true
            else -> null
        }
        return Triple(R.string.about_keys, lines.joinToString("\n"), good)
    }

    /** About this phone (0.3.0): the copy's change number, when it last caught up, its last check, the copies saved. */
    private fun copyFacts(): String {
        val store = runCatching { Copies.get(this) }.getOrNull()
        val state = store?.state() ?: return getString(R.string.about_copy_none)
        val caught = saved.caughtUpAt.takeIf { it.isNotEmpty() }?.let { Words.logTime(it) } ?: "–"
        val lines = mutableListOf(getString(R.string.about_copy_value, Calc.formatKs(state.change), caught))
        if (saved.checkedAt.isNotEmpty()) {
            lines += getString(R.string.about_copy_checked, Words.logTime(saved.checkedAt),
                getString(if (saved.checkOk) R.string.about_copy_agreed else R.string.about_copy_differed))
        }
        val kept = store.saved()
        val nightly = kept.count { it.kind == CopyStore.NIGHTLY } // "1 nightly copy", "2 nightly copies"
        lines += resources.getQuantityString(R.plurals.about_copy_saved, nightly, nightly,
            if (kept.any { it.kind == CopyStore.BEFORE_REFRESH }) getString(R.string.about_copy_before) else "")
        return lines.joinToString("\n")
    }

    private fun confirmSetUpAgain() {
        AlertDialog.Builder(this)
            .setTitle(R.string.about_again_question)
            .setMessage(R.string.about_again_detail)
            .setPositiveButton(R.string.about_again_yes) { _, _ -> removed() }
            .setNegativeButton(R.string.back, null)
            .show()
    }

    private fun packageInfo(): PackageInfo =
        if (Build.VERSION.SDK_INT >= 33) {
            packageManager.getPackageInfo(packageName, PackageManager.PackageInfoFlags.of(PackageManager.GET_SIGNING_CERTIFICATES.toLong()))
        } else {
            @Suppress("DEPRECATION")
            packageManager.getPackageInfo(packageName, PackageManager.GET_SIGNING_CERTIFICATES)
        }

    private companion object {
        const val HEADER = "header"
        const val TAB_BODY = "tab body"
        const val BAR_SIDE = 16 // the floating bar's space at the sides
        const val BAR_BELOW = 12 // ... and below it
        const val TICK_MS = 1000L
        const val RESTORE_POLL_MS = 1500L // 0.3.0: how often it asks the PC being restored how it is going
        const val RESTORE_LOST_MS = 90_000L // the PC not answering that long (its link starts again as it restores)
        const val RESTORE_LONGEST_MS = 20 * 60_000L // the boss at the PC may read first
        const val POLL_MS = 1500L
        const val FIND_EVERY_MS = 30_000L
        const val TICK_SHOWN_MS = 1100L
        const val ADDED_SHOWN_MS = 5000L // the green "Added" note on Items
        const val TODAY_POLL_MS = 10_000L // the Today page asks again by itself
    }
}
