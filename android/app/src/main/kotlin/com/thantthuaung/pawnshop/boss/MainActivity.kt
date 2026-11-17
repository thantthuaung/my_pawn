// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.app.Activity
import android.app.KeyguardManager
import android.content.pm.PackageInfo
import android.content.pm.PackageManager
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.hardware.biometrics.BiometricManager
import android.os.Build
import android.os.Bundle
import android.util.TypedValue
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.WindowInsets
import android.view.WindowInsetsController
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import java.text.DateFormat
import java.util.Date

/**
 * Stage B0 (PHONE_APP_PLAN.md): one screen showing that the app installs, updates (keeping
 * its data) and opens, which key signed it, and what the phone offers for B2: a strong
 * fingerprint, a screen lock, a secure chip.
 */
class MainActivity : Activity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val info = packageInfo()
        val version = info.versionName ?: getString(R.string.b0_unknown)
        val kept = KeptFacts.remember(getSharedPreferences("b0", MODE_PRIVATE), info.longVersionCode, version)
        val signer = info.signingInfo?.apkContentsSigners?.firstOrNull()?.toByteArray()

        val rows = listOf(
            Row(R.string.b0_version, kept.updatedFrom?.let { getString(R.string.b0_updated_from, version, it) }
                ?: getString(R.string.b0_first_install, version)),
            Row(R.string.b0_first_opened, DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.SHORT)
                .format(Date(kept.firstOpened))),
            Row(R.string.b0_phone, Facts.phoneName(Build.MANUFACTURER, Build.MODEL)),
            Row(R.string.b0_android, getString(R.string.b0_android_value, Build.VERSION.RELEASE, Build.VERSION.SDK_INT)),
            fingerprintRow(),
            screenLockRow(),
            Row(R.string.b0_secure_chip, getString(
                if (packageManager.hasSystemFeature(PackageManager.FEATURE_STRONGBOX_KEYSTORE)) R.string.b0_strongbox
                else R.string.b0_no_strongbox)),
            Row(R.string.b0_signed_by, signer?.let { Facts.inLines(Facts.sha256Fingerprint(it)) }
                ?: getString(R.string.b0_unknown),
                mono = true),
        )
        setContentView(screen(rows))
        // Light icons on the navy top, dark ones at the bottom. Only once the screen is set:
        // the window has no bars to colour before.
        window.insetsController?.setSystemBarsAppearance(
            WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS,
            WindowInsetsController.APPEARANCE_LIGHT_STATUS_BARS or WindowInsetsController.APPEARANCE_LIGHT_NAVIGATION_BARS)
    }

    private fun packageInfo(): PackageInfo =
        if (Build.VERSION.SDK_INT >= 33) {
            packageManager.getPackageInfo(
                packageName, PackageManager.PackageInfoFlags.of(PackageManager.GET_SIGNING_CERTIFICATES.toLong()))
        } else {
            @Suppress("DEPRECATION")
            packageManager.getPackageInfo(packageName, PackageManager.GET_SIGNING_CERTIFICATES)
        }

    private fun fingerprintRow(): Row {
        val result = getSystemService(BiometricManager::class.java)
            .canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG)
        val (text, good) = when (result) {
            BiometricManager.BIOMETRIC_SUCCESS -> R.string.b0_fingerprint_ready to true
            BiometricManager.BIOMETRIC_ERROR_NONE_ENROLLED -> R.string.b0_fingerprint_none to false
            BiometricManager.BIOMETRIC_ERROR_SECURITY_UPDATE_REQUIRED -> R.string.b0_fingerprint_update to false
            else -> R.string.b0_fingerprint_no_sensor to false
        }
        return Row(R.string.b0_fingerprint, getString(text), good = good)
    }

    private fun screenLockRow(): Row {
        val set = getSystemService(KeyguardManager::class.java).isDeviceSecure
        return Row(R.string.b0_screen_lock,
            getString(if (set) R.string.b0_screen_lock_set else R.string.b0_screen_lock_none), good = set)
    }

    // ------------------------------------------------------------ the screen

    private class Row(val label: Int, val value: String, val good: Boolean? = null, val mono: Boolean = false)

    private fun dp(value: Int) = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value.toFloat(),
        resources.displayMetrics).toInt()

    private fun text(value: String, sp: Float, color: Int, bold: Boolean = false) = TextView(this).apply {
        text = value
        setTextSize(TypedValue.COMPLEX_UNIT_SP, sp)
        setTextColor(getColor(color))
        if (bold) typeface = Typeface.DEFAULT_BOLD
    }

    private fun screen(rows: List<Row>): ScrollView {
        val header = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(getColor(R.color.navy))
            addView(text(getString(R.string.app_name), 28f, android.R.color.white, bold = true))
            addView(text(getString(R.string.b0_subtitle), 16f, R.color.on_navy).apply { setPadding(0, dp(6), 0, 0) })
        }
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            background = GradientDrawable().apply {
                setColor(getColor(R.color.card))
                cornerRadius = dp(16).toFloat()
            }
            setPadding(dp(20), dp(8), dp(20), dp(8))
        }
        for (row in rows) {
            card.addView(LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                setPadding(0, dp(12), 0, dp(12))
                addView(text(getString(row.label), 14f, R.color.secondary))
                val color = when (row.good) { true -> R.color.good; false -> R.color.bad; null -> R.color.text }
                addView(text(row.value, if (row.mono) 13f else 17f, color, bold = !row.mono).apply {
                    if (row.mono) typeface = Typeface.MONOSPACE
                    setPadding(0, dp(2), 0, 0)
                })
            })
        }
        val page = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            addView(header, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            addView(card, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply {
                setMargins(dp(16), dp(16), dp(16), dp(16))
            })
        }
        // The app draws under the status and navigation bars (Android 15 and later): room for them.
        page.setOnApplyWindowInsetsListener { _, insets ->
            val bars = insets.getInsets(WindowInsets.Type.systemBars())
            header.setPadding(dp(20) + bars.left, dp(20) + bars.top, dp(20) + bars.right, dp(24))
            page.setPadding(0, 0, 0, bars.bottom)
            insets
        }
        return ScrollView(this).apply {
            isFillViewport = true
            setBackgroundColor(getColor(R.color.page))
            addView(page)
        }
    }
}
