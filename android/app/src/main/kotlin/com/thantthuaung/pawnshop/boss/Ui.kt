// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.app.Activity
import android.content.res.ColorStateList
import android.graphics.Paint
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.text.InputType
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.LinearLayout
import android.widget.TextView

/** The shop app's look (pawnshop/ui/theme.qss): navy, white cards, big clear buttons. */
class Ui(private val activity: Activity) {
    enum class Kind { MAIN, SECOND, DANGER, QUIET }

    fun dp(value: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value.toFloat(), activity.resources.displayMetrics).toInt()

    fun color(id: Int): Int = activity.getColor(id)

    fun text(value: CharSequence, sp: Float, color: Int = R.color.text, bold: Boolean = false): TextView =
        TextView(activity).apply {
            text = value
            setTextSize(TypedValue.COMPLEX_UNIT_SP, sp)
            setTextColor(color(color))
            typeface = Fonts.of(activity, bold) // Burmese names, whatever the phone's own font
            setLineSpacing(0f, 1.1f)
        }

    private fun rounded(fill: Int, stroke: Int? = null, radius: Int = 14): GradientDrawable = GradientDrawable().apply {
        setColor(fill)
        cornerRadius = dp(radius).toFloat()
        if (stroke != null) setStroke(dp(2), stroke)
    }

    /** A big button: MAIN (navy), SECOND (navy outline), DANGER (red outline), QUIET (a link). */
    fun button(label: CharSequence, kind: Kind = Kind.MAIN, onClick: () -> Unit): Button = Button(activity).apply {
        text = label
        isAllCaps = false
        setTextSize(TypedValue.COMPLEX_UNIT_SP, if (kind == Kind.QUIET) 17f else 20f)
        typeface = Fonts.of(activity, bold = true)
        stateListAnimator = null
        minHeight = dp(if (kind == Kind.QUIET) 48 else 64)
        val (fill, stroke, ink) = when (kind) {
            Kind.MAIN -> Triple(color(R.color.navy), null, color(android.R.color.white))
            Kind.SECOND -> Triple(color(R.color.card), color(R.color.navy), color(R.color.navy))
            Kind.DANGER -> Triple(color(R.color.card), color(R.color.bad), color(R.color.bad))
            Kind.QUIET -> Triple(0x00000000, null, color(R.color.link))
        }
        setTextColor(ink)
        background = RippleDrawable(ColorStateList.valueOf(0x33000000), rounded(fill, stroke), rounded(0xFF000000.toInt()))
        setOnClickListener { onClick() }
    }

    fun field(hint: String, password: Boolean = false): EditText = EditText(activity).apply {
        this.hint = hint
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 20f)
        setTextColor(color(R.color.text))
        setSingleLine()
        inputType = if (password) InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
        else InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_WORDS
        typeface = Fonts.of(activity) // Burmese typed in, too (and not the typewriter font of password boxes)
        background = rounded(color(R.color.card), color(R.color.border), 12)
        setPadding(dp(16), dp(14), dp(16), dp(14))
        minHeight = dp(60)
    }

    fun card(vararg views: View, gap: Int = 14): LinearLayout = LinearLayout(activity).apply {
        orientation = LinearLayout.VERTICAL
        background = rounded(color(R.color.card), radius = 18)
        setPadding(dp(20), dp(20), dp(20), dp(20))
        views.forEachIndexed { index, view -> add(view, top = if (index == 0) 0 else dp(gap)) }
    }

    /** A coloured line: what happened (good, bad) or a note. */
    fun note(value: CharSequence, good: Boolean?): TextView =
        text(value, 17f, when (good) { true -> R.color.good; false -> R.color.bad; null -> R.color.secondary },
            bold = good != null).apply {
            if (good != null) {
                background = rounded(color(if (good) R.color.good_back else R.color.bad_back), radius = 12)
                setPadding(dp(16), dp(12), dp(16), dp(12))
            }
        }

    fun header(title: String, subtitle: CharSequence?, status: CharSequence? = null, statusGood: Boolean? = null): LinearLayout =
        LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(color(R.color.navy))
            addView(text(title, 28f, android.R.color.white, bold = true))
            if (subtitle != null) addView(text(subtitle, 16f, R.color.on_navy).apply { setPadding(0, dp(4), 0, 0) })
            if (status != null) {
                addView(text(status, 15f, when (statusGood) { true -> R.color.on_navy_good; false -> R.color.amber; null -> R.color.on_navy },
                    bold = true).apply { setPadding(0, dp(8), 0, 0) })
            }
        }

    fun column(): LinearLayout = LinearLayout(activity).apply {
        orientation = LinearLayout.VERTICAL
        gravity = Gravity.TOP
    }

    /** The red bar at the top of every page while the PC asks for an OK (0.2.0): a tap opens Approve. */
    fun askBar(label: String, onClick: () -> Unit): TextView = text(label, 19f, android.R.color.white, bold = true).apply {
        setBackgroundColor(color(R.color.bad))
        setPadding(dp(20), dp(14), dp(20), dp(14))
        minHeight = dp(52)
        gravity = Gravity.CENTER_VERTICAL
        setOnClickListener { onClick() }
    }

    /**
     * The bottom bar: one big tab for each page, the chosen one navy with a line above it.
     * Gives the bar, and the red dot of tab `dotOn` (Approve's badge), to show or hide.
     */
    fun tabBar(tabs: List<Triple<String, Boolean, () -> Unit>>, dotOn: Int): Pair<View, View> {
        lateinit var dot: View
        val bar = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            setBackgroundColor(color(R.color.card))
            elevation = dp(8).toFloat()
        }
        tabs.forEachIndexed { index, (label, chosen, onClick) ->
            val cell = FrameLayout(activity).apply {
                minimumHeight = dp(64)
                background = RippleDrawable(ColorStateList.valueOf(0x22000000), null, rounded(0xFF000000.toInt(), radius = 0))
                setOnClickListener { onClick() }
            }
            if (chosen) cell.addView(View(activity).apply { setBackgroundColor(color(R.color.navy)) },
                FrameLayout.LayoutParams(MATCH_PARENT, dp(4), Gravity.TOP))
            cell.addView(text(label, 16f, if (chosen) R.color.navy else R.color.secondary, bold = chosen).apply {
                gravity = Gravity.CENTER
            }, FrameLayout.LayoutParams(MATCH_PARENT, MATCH_PARENT, Gravity.CENTER).apply { topMargin = dp(4) })
            if (index == dotOn) {
                dot = View(activity).apply { background = rounded(color(R.color.bad), radius = 7) }
                cell.addView(dot, FrameLayout.LayoutParams(dp(14), dp(14), Gravity.TOP or Gravity.END).apply {
                    topMargin = dp(10)
                    rightMargin = dp(14)
                })
            }
            bar.addView(cell, LinearLayout.LayoutParams(0, dp(64), 1f))
        }
        return bar to dot
    }

    /** One item to fetch: its number (big) and type, and its button; done: struck through and grey. */
    fun itemLine(code: String, type: String, done: Boolean, button: Button, onClick: () -> Unit): LinearLayout {
        val ink = if (done) R.color.secondary else R.color.text
        val words = column().apply {
            add(text(code, 32f, ink, bold = true).apply { if (done) paintFlags = paintFlags or Paint.STRIKE_THRU_TEXT_FLAG })
            add(text(type, 18f, R.color.secondary).apply { if (done) paintFlags = paintFlags or Paint.STRIKE_THRU_TEXT_FLAG },
                top = dp(2))
        }
        return LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = RippleDrawable(ColorStateList.valueOf(0x22000000),
                rounded(color(if (done) R.color.page else R.color.card), color(R.color.border), 18), null)
            setPadding(dp(20), dp(14), dp(14), dp(14))
            addView(words, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            addView(button, LinearLayout.LayoutParams(dp(128), dp(60)).apply { leftMargin = dp(12) })
            setOnClickListener { onClick() }
        }
    }

    /** A card of facts: a small grey label over each value. */
    fun facts(rows: List<Pair<String, View>>): LinearLayout = card(gap = 0).apply {
        rows.forEachIndexed { index, (label, value) ->
            add(text(label, 14f, R.color.secondary), top = if (index == 0) 0 else dp(14))
            add(value, top = dp(2))
        }
    }
}

fun LinearLayout.add(view: View, top: Int = 0, height: Int = WRAP_CONTENT): LinearLayout {
    addView(view, LinearLayout.LayoutParams(MATCH_PARENT, height).apply { topMargin = top })
    return this
}
