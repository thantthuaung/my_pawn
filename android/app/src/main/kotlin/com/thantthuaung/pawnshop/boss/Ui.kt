// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.app.Activity
import android.content.res.ColorStateList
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
}

fun LinearLayout.add(view: View, top: Int = 0, height: Int = WRAP_CONTENT): LinearLayout {
    addView(view, LinearLayout.LayoutParams(MATCH_PARENT, height).apply { topMargin = top })
    return this
}
