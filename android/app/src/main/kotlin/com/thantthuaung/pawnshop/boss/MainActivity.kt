// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.Manifest
import android.app.AlertDialog
import android.app.KeyguardManager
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
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.widget.FrameLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.Switch
import android.widget.TextView
import androidx.activity.ComponentActivity
import androidx.activity.OnBackPressedCallback
import androidx.activity.result.contract.ActivityResultContracts
import org.json.JSONObject
import java.text.SimpleDateFormat
import java.util.Locale
import java.util.concurrent.Executors

/**
 * Boss OK (PHONE_APP_PLAN.md, B2): set up by scanning Admin's QR code once; then the request
 * the PC is waiting for, with Approve (the fingerprint or the phone's PIN), Use password and
 * Refuse; the boss's recent OKs; changing the boss password; this phone's facts.
 */
class MainActivity : ComponentActivity() {
    private enum class Screen { SETUP, SCAN, ADDING, HOME, PASSWORD, HISTORY, CHANGE_PASSWORD, ABOUT }

    private lateinit var ui: Ui
    private lateinit var saved: Saved
    private lateinit var laptop: Laptop
    private val io = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    private lateinit var root: FrameLayout
    private var screen = Screen.HOME
    private var insetTop = 0
    private var resumed = false
    private var scanner: Scanner? = null

    // What Home shows, kept between polls.
    private var waiting: Waiting? = null
    private var waitingRead = 0L // when its seconds were read (SystemClock.elapsedRealtime)
    private var result: Pair<String, Boolean>? = null // what the last answer did
    private var status: Pair<String, Boolean?> = "" to null // the line about the laptop
    private var countdown: TextView? = null
    private var fetching = false
    private var lastFetch = 0L
    private var lastFind = 0L

    private val askCamera = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) showScan() else showSetup(getString(R.string.setup_camera_refused))
    }

    private val askNotify = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        if (granted) buzzOn() else {
            saved.buzz = false
            result = getString(R.string.buzz_notify_refused) to false
            showHome()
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
            insets
        }
        setContentView(root)
        window.insetsController?.setSystemBarsAppearance(
            WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS,
            WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS)
        onBackPressedDispatcher.addCallback(this, object : OnBackPressedCallback(true) {
            override fun handleOnBackPressed() {
                when (screen) {
                    Screen.HOME, Screen.SETUP -> finish()
                    Screen.SCAN -> { stopScan(); showSetup(null) }
                    Screen.ADDING -> Unit
                    else -> showHome()
                }
            }
        })
        if (saved.isSetUp) showHome() else showSetup(null)
        if (saved.isSetUp && saved.buzz) Buzz.start(this) // in case it was stopped
        testScan(intent)
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        testScan(intent)
    }

    /** Only in a test build (debuggable): the QR code's text handed to the app, for a phone with no camera to point. */
    private fun testScan(intent: Intent?) {
        if (applicationInfo.flags and ApplicationInfo.FLAG_DEBUGGABLE == 0) return
        intent?.getStringExtra("scanned")?.let { text -> main.post { onScanned(text) } }
    }

    override fun onResume() {
        super.onResume()
        resumed = true
        if (screen == Screen.HOME) showHome() // the buzz's battery line may have changed meanwhile
    }

    override fun onPause() {
        resumed = false
        super.onPause()
    }

    override fun onDestroy() {
        stopScan()
        io.shutdownNow()
        super.onDestroy()
    }

    // ------------------------------------------------------------ pages

    private fun padHeader(header: View) = header.setPadding(ui.dp(20), ui.dp(20) + insetTop, ui.dp(20), ui.dp(22))

    private fun page(header: View, parts: List<View>): View {
        header.tag = HEADER
        padHeader(header)
        val body = ui.column().apply { setPadding(ui.dp(16), ui.dp(16), ui.dp(16), ui.dp(28)) }
        parts.forEachIndexed { index, view -> body.add(view, top = if (index == 0) 0 else ui.dp(14)) }
        val column = ui.column().apply {
            add(header)
            add(body)
        }
        return ScrollView(this).apply {
            isFillViewport = true
            setBackgroundColor(ui.color(R.color.page))
            addView(column)
        }
    }

    private fun show(next: Screen, view: View) {
        screen = next
        countdown = null
        root.removeAllViews()
        root.addView(view, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        root.requestApplyInsets()
    }

    private fun back() = ui.button(getString(R.string.back), Ui.Kind.QUIET) { showHome() }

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

    private fun showScan() {
        val scanning = Scanner(this) { text -> onScanned(text) }
        scanner = scanning
        val frame = FrameLayout(this).apply { setBackgroundColor(0xFF000000.toInt()) }
        frame.addView(scanning.view, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT))
        val panel = ui.column().apply {
            setBackgroundColor(ui.color(R.color.scan_panel))
            setPadding(ui.dp(20), ui.dp(20), ui.dp(20), ui.dp(20))
            add(ui.text(getString(R.string.scan_point), 22f, android.R.color.white, bold = true))
            add(ui.text(getString(R.string.scan_hint), 17f, R.color.on_navy), top = ui.dp(6))
            add(ui.button(getString(R.string.cancel), Ui.Kind.SECOND) { stopScan(); showSetup(null) }, top = ui.dp(16))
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
        val link = SetupLink.parse(text) ?: return showSetup(getString(R.string.setup_not_ours))
        showAdding(getString(R.string.adding_key))
        val key = try {
            Keys.create()
        } catch (error: Exception) {
            return showSetup(getString(R.string.setup_key_failed, error.message ?: error.javaClass.simpleName))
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
                        result = getString(R.string.added, saved.phoneName) to true
                        status = getString(R.string.status_connected, computer) to true
                        showHome()
                    }.onFailure { showSetup(it.message) }
                }
            }
        }
    }

    // ------------------------------------------------------------ the request waiting for the boss

    private fun secondsLeft(request: Waiting): Int =
        maxOf(0, request.seconds - ((SystemClock.elapsedRealtime() - waitingRead) / 1000).toInt())

    private fun clock(seconds: Int) = "%d:%02d".format(seconds / 60, seconds % 60)

    private fun showHome() {
        if (!saved.isSetUp) return showSetup(null)
        if (status.first.isEmpty()) status = getString(R.string.status_looking) to null
        val header = ui.header(getString(R.string.app_name), getString(R.string.home_for, saved.phoneName, saved.computer),
            status.first, status.second)
        val parts = mutableListOf<View>()
        result?.let { parts += ui.note(it.first, it.second) }
        val request = waiting
        var left: TextView? = null
        if (request != null) {
            left = ui.text(getString(R.string.request_left, clock(secondsLeft(request))), 22f, R.color.navy, bold = true)
            parts += ui.card(
                ui.text(getString(R.string.request_asks), 16f, R.color.secondary, bold = true),
                ui.text(request.action, 26f, bold = true),
                ui.text(getString(R.string.request_on, request.computer), 16f, R.color.secondary),
                left,
                ui.button(getString(R.string.approve)) { approve(request) },
                ui.button(getString(R.string.use_password), Ui.Kind.SECOND) { showPassword(request) },
                ui.button(getString(R.string.refuse), Ui.Kind.DANGER) { refuse(request) },
            )
        } else {
            parts += ui.card(ui.text(getString(R.string.home_nothing), 22f, bold = true),
                ui.text(getString(R.string.home_nothing_hint), 17f, R.color.secondary), gap = 8)
        }
        parts += ui.button(getString(R.string.recent_title), Ui.Kind.SECOND) { showHistory() }
        parts += ui.button(getString(R.string.change_title), Ui.Kind.SECOND) { showChangePassword() }
        parts += buzzCard()
        parts += ui.button(getString(R.string.about_title), Ui.Kind.QUIET) { showAbout() }
        show(Screen.HOME, page(header, parts))
        countdown = left
        startPolling()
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
        Buzz.start(this)
        showHome()
        if (!Buzz.unrestricted(this)) askBattery()
    }

    private fun buzzOff() {
        saved.buzz = false
        Buzz.stop(this)
        showHome()
    }

    /** Android's own question: "Let Boss OK always run in the background?" (the battery's "Unrestricted"). */
    @android.annotation.SuppressLint("BatteryLife") // the buzz is what the boss chose; it needs to run with the screen off
    private fun askBattery() {
        startActivity(Intent(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS, Uri.parse("package:$packageName")))
    }

    private val poll = object : Runnable {
        override fun run() {
            main.removeCallbacks(this)
            if (!resumed || screen != Screen.HOME) return
            fetch()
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
                Waiting.list(body)
            }
            main.post {
                fetching = false
                onFetched(outcome)
            }
        }
    }

    private fun onFetched(outcome: Result<List<Waiting>>) {
        if (screen != Screen.HOME) return
        val before = Triple(waiting?.id, status, result)
        outcome.onSuccess { list ->
            status = getString(R.string.status_connected, saved.computer) to true
            val next = list.firstOrNull()
            if (next != null && next.id != waiting?.id) result = null // a new request: the old answer goes
            waiting = next
            waitingRead = SystemClock.elapsedRealtime()
        }.onFailure { error ->
            if (error is LaptopError && error.notAPhone) return removed()
            status = (error.message ?: getString(R.string.error_unreachable)) to false
            waiting = null
        }
        if (Triple(waiting?.id, status, result) != before) showHome()
    }

    /** Removed on the PC (or set up again): this phone starts again from the beginning. */
    private fun removed() {
        saved.forget()
        Keys.delete()
        waiting = null
        result = null
        status = "" to null
        showSetup(getString(R.string.setup_removed))
    }

    private fun answered(outcome: Result<JSONObject>, done: String) {
        outcome.onSuccess { result = done to true }.onFailure { error ->
            if (error is LaptopError && error.notAPhone) return removed()
            result = (error.message ?: getString(R.string.error_refused)) to false
        }
        waiting = null
        lastFetch = 0L
        showHome()
    }

    private fun approve(request: Waiting) {
        // Android draws this box in the phone's own font: only the kind, no Burmese name.
        Keys.confirmAndSign(this, getString(R.string.approve_prompt, request.kind),
            getString(R.string.request_on, request.computer), Protocol.approveMessage(request.id, request.challenge)) { signature, problem ->
            if (signature == null) {
                result = (problem ?: getString(R.string.error_refused)) to false
                return@confirmAndSign showHome()
            }
            io.execute {
                val outcome = runCatching {
                    laptop.reach("POST", "/app/approve", JSONObject().put("id", request.id).put("signature", signature))
                }
                main.post { answered(outcome, getString(R.string.result_approved, request.action)) }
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
                        answered(outcome, getString(R.string.result_approved, request.action))
                    }
                }
            }
        }
        show(Screen.PASSWORD, page(ui.header(getString(R.string.password_title), request.action), listOf(
            ui.card(ui.text(getString(R.string.password_explain), 17f, R.color.secondary), field, send),
            problem, back(),
        )))
        field.requestFocus()
    }

    // ------------------------------------------------------------ the boss's recent OKs

    private fun showHistory() {
        val list = ui.column()
        list.add(ui.text(getString(R.string.loading), 17f, R.color.secondary))
        show(Screen.HISTORY, page(ui.header(getString(R.string.recent_title), getString(R.string.recent_subtitle)), listOf(list, back())))
        io.execute {
            val outcome = runCatching { PastOk.list(laptop.reach("GET", "/app/history")) }
            main.post {
                if (screen != Screen.HISTORY) return@post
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
        show(Screen.CHANGE_PASSWORD, page(ui.header(getString(R.string.change_title), getString(R.string.change_subtitle)), listOf(
            ui.card(current, new, repeat, send, gap = 10), holder, back(),
        )))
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
            Triple(R.string.b0_fingerprint, getString(when (bio) {
                BiometricManager.BIOMETRIC_SUCCESS -> R.string.b0_fingerprint_ready
                BiometricManager.BIOMETRIC_ERROR_NONE_ENROLLED -> R.string.b0_fingerprint_none
                else -> R.string.b0_fingerprint_no_sensor
            }), bio == BiometricManager.BIOMETRIC_SUCCESS),
            Triple(R.string.b0_screen_lock, getString(if (lock) R.string.b0_screen_lock_set else R.string.b0_screen_lock_none), lock),
            Triple(R.string.b0_secure_chip, getString(
                if (packageManager.hasSystemFeature(PackageManager.FEATURE_STRONGBOX_KEYSTORE)) R.string.b0_strongbox
                else R.string.b0_no_strongbox), null),
            Triple(R.string.about_font, getString(R.string.about_font_value), null),
            Triple(R.string.about_laptop, if (saved.isSetUp) getString(R.string.about_laptop_value, saved.computer, saved.address, saved.port)
                else getString(R.string.about_not_set_up), null),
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
        parts += ui.button(getString(R.string.back), Ui.Kind.QUIET) { if (saved.isSetUp) showHome() else showSetup(null) }
        show(Screen.ABOUT, page(ui.header(getString(R.string.about_title), getString(R.string.about_subtitle)), parts))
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
        const val TICK_MS = 1000L
        const val POLL_MS = 1500L
        const val FIND_EVERY_MS = 30_000L
    }
}
