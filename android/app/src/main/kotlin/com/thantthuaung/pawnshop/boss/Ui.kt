// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.animation.ObjectAnimator
import android.animation.PropertyValuesHolder
import android.animation.StateListAnimator
import android.animation.ValueAnimator
import android.app.Activity
import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Paint
import android.graphics.drawable.GradientDrawable
import android.graphics.drawable.RippleDrawable
import android.text.InputType
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.animation.OvershootInterpolator
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.widget.Button
import android.widget.EditText
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView

/** The shop app's look (pawnshop/ui/theme.qss): navy, white cards, big clear buttons. */
class Ui(private val activity: Activity) {
    enum class Kind { MAIN, SECOND, DANGER, QUIET }

    fun dp(value: Int): Int =
        TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, value.toFloat(), activity.resources.displayMetrics).toInt()

    fun color(id: Int): Int = activity.getColor(id)

    /** Short, gentle movements (0.2.1), unless Android's "Remove animations" is on. */
    val moving: Boolean get() = ValueAnimator.areAnimatorsEnabled()

    fun text(value: CharSequence, sp: Float, color: Int = R.color.text, bold: Boolean = false): TextView =
        TextView(activity).apply {
            text = value
            setTextSize(TypedValue.COMPLEX_UNIT_SP, sp)
            setTextColor(color(color))
            typeface = Fonts.of(activity, bold) // Burmese names, whatever the phone's own font
            setLineSpacing(0f, 1.1f)
        }

    /** A line of `sp` that shrinks (down to `smallestSp`) to fit rather than wrap, at Android's largest font size too. */
    fun oneLine(value: CharSequence, sp: Int, smallestSp: Int, color: Int = R.color.text, bold: Boolean = false): TextView =
        text(value, sp.toFloat(), color, bold).apply {
            maxLines = 1
            setAutoSizeTextTypeUniformWithConfiguration(smallestSp, sp, 1, TypedValue.COMPLEX_UNIT_SP)
        }

    fun rounded(fill: Int, stroke: Int? = null, radius: Int = 14): GradientDrawable = GradientDrawable().apply {
        setColor(fill)
        cornerRadius = dp(radius).toFloat()
        if (stroke != null) setStroke(dp(2), stroke)
    }

    fun icon(id: Int, tint: Int, size: Int): ImageView = ImageView(activity).apply {
        setImageResource(id)
        imageTintList = ColorStateList.valueOf(color(tint))
        layoutParams = LinearLayout.LayoutParams(dp(size), dp(size))
    }

    /** A big button, a full pill: MAIN (navy), SECOND (navy outline), DANGER (red outline), QUIET (a link). */
    fun button(label: CharSequence, kind: Kind = Kind.MAIN, onClick: () -> Unit): Button = Button(activity).apply {
        text = label
        isAllCaps = false
        typeface = Fonts.of(activity, bold = true)
        stateListAnimator = if (moving) softPress(this) else null
        style(this, kind)
        setOnClickListener { onClick() }
    }

    /** A soft press (0.2.2): the button shrinks a little while pressed and springs back. */
    private fun softPress(view: View): StateListAnimator {
        fun scale(to: Float) = ObjectAnimator.ofPropertyValuesHolder(view,
            PropertyValuesHolder.ofFloat(View.SCALE_X, to), PropertyValuesHolder.ofFloat(View.SCALE_Y, to))
        return StateListAnimator().apply {
            addState(intArrayOf(android.R.attr.state_pressed), scale(PRESSED).setDuration(90))
            addState(intArrayOf(), scale(1f).apply {
                duration = 280
                interpolator = OvershootInterpolator(3f)
            })
        }
    }

    /** A button's look as `kind` (Done becoming Undo keeps its place and its size). */
    fun style(button: Button, kind: Kind) = button.apply {
        setTextSize(TypedValue.COMPLEX_UNIT_SP, if (kind == Kind.QUIET) 17f else 20f)
        minHeight = dp(if (kind == Kind.QUIET) 48 else 60)
        val (fill, stroke, ink) = when (kind) {
            Kind.MAIN -> Triple(color(R.color.navy), null, color(android.R.color.white))
            Kind.SECOND -> Triple(color(R.color.card), color(R.color.navy), color(R.color.navy))
            Kind.DANGER -> Triple(color(R.color.card), color(R.color.bad), color(R.color.bad))
            Kind.QUIET -> Triple(0x00000000, null, color(R.color.link))
        }
        setTextColor(ink)
        setPadding(dp(22), paddingTop, dp(22), paddingBottom)
        background = RippleDrawable(ColorStateList.valueOf(0x33000000), rounded(fill, stroke, PILL),
            rounded(0xFF000000.toInt(), radius = PILL))
    }

    fun field(hint: String, password: Boolean = false): EditText = EditText(activity).apply {
        this.hint = hint
        setTextSize(TypedValue.COMPLEX_UNIT_SP, 20f)
        setTextColor(color(R.color.text))
        setSingleLine()
        inputType = if (password) InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_VARIATION_PASSWORD
        else InputType.TYPE_CLASS_TEXT or InputType.TYPE_TEXT_FLAG_CAP_WORDS
        typeface = Fonts.of(activity) // Burmese typed in, too (and not the typewriter font of password boxes)
        background = rounded(color(R.color.card), color(R.color.border), 18)
        setPadding(dp(18), dp(14), dp(18), dp(14))
        minHeight = dp(60)
    }

    fun card(vararg views: View, gap: Int = 14): LinearLayout = LinearLayout(activity).apply {
        orientation = LinearLayout.VERTICAL
        background = rounded(color(R.color.card), radius = CARD)
        setPadding(dp(20), dp(20), dp(20), dp(20))
        views.forEachIndexed { index, view -> add(view, top = if (index == 0) 0 else dp(gap)) }
    }

    /** A coloured line: what happened (good, bad) or a note. */
    fun note(value: CharSequence, good: Boolean?): TextView =
        text(value, 17f, when (good) { true -> R.color.good; false -> R.color.bad; null -> R.color.secondary },
            bold = good != null).apply {
            if (good != null) {
                background = rounded(color(if (good) R.color.good_back else R.color.bad_back), radius = 18)
                setPadding(dp(16), dp(12), dp(16), dp(12))
            }
        }

    /**
     * The header (0.2.1): the page's title on one line, with a small status dot beside it
     * (green: connected; amber: looking for the laptop; none before the phone is set up), and
     * a small line under it (the date). The phone's status bar above it is the same navy; its
     * bottom corners are rounded (0.2.2).
     */
    fun header(title: String, small: CharSequence?, connected: Boolean? = null, statusWords: String? = null): LinearLayout =
        LinearLayout(activity).apply {
            orientation = LinearLayout.VERTICAL
            background = GradientDrawable().apply {
                setColor(color(R.color.navy))
                val round = dp(HEADER_CORNER).toFloat()
                cornerRadii = floatArrayOf(0f, 0f, 0f, 0f, round, round, round, round)
            }
            val top = LinearLayout(activity).apply {
                orientation = LinearLayout.HORIZONTAL
                gravity = Gravity.CENTER_VERTICAL
            }
            // 24 Nov 2026: at the largest font on a narrow phone (the Infinix, 720 wide) the title can't fit
            // beside the status even at its smallest size: then it is shown in full, and the status under it
            val beside = statusWords == null || fitsBeside(title, statusWords)
            if (beside) {
                top.addView(oneLine(title, 24, 16, android.R.color.white, bold = true),
                    LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            } else {
                addView(text(title, 22f, android.R.color.white, bold = true))
            }
            if (statusWords != null) {
                val ink = if (connected == true) R.color.status_good else R.color.amber
                top.addView(View(activity).apply { background = rounded(color(ink), radius = 5) },
                    LinearLayout.LayoutParams(dp(10), dp(10)).apply { leftMargin = if (beside) dp(10) else 0 })
                top.addView(text(statusWords, 13f, ink, bold = true).apply { maxLines = 1 },
                    LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { leftMargin = dp(6) })
            }
            addView(top, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT).apply { if (!beside) topMargin = dp(4) })
            if (small != null) addView(text(small, 14f, R.color.on_navy).apply { setPadding(0, dp(2), 0, 0) })
        }

    /** Whether the header's title, at its smallest (16 sp), fits on one line beside the status dot and words. */
    private fun fitsBeside(title: String, words: String): Boolean {
        val metrics = activity.resources.displayMetrics
        fun width(value: String, sp: Float) = Paint().apply {
            typeface = Fonts.of(activity, true)
            textSize = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, sp, metrics)
        }.measureText(value)
        val room = metrics.widthPixels - dp(40) - dp(8) // the header's sides (20 dp each), and a little to spare
        return width(title, 16f) + dp(10 + 10 + 6) + width(words, 13f) <= room
    }

    /**
     * A rounded bar under the header: red when the PC asks for an OK (a tap opens Approve),
     * amber when the laptop can't be reached.
     */
    fun bar(label: String, amber: Boolean = false, onClick: (() -> Unit)? = null): TextView =
        text(label, if (amber) 16f else 19f, if (amber) R.color.amber_ink else android.R.color.white, bold = true).apply {
            background = rounded(color(if (amber) R.color.amber_back else R.color.bad), radius = 18)
            setPadding(dp(20), dp(12), dp(20), dp(12))
            minHeight = dp(48)
            gravity = Gravity.CENTER_VERTICAL
            if (onClick != null) setOnClickListener { onClick() }
        }

    /** 0.3.0: the bar under the header in amber (look at it) or grey (for information): the copy, while the laptop isn't connected. */
    fun barLook(bar: TextView, amber: Boolean) {
        bar.background = rounded(color(if (amber) R.color.amber_back else R.color.done_back), radius = 18)
        bar.setTextColor(color(if (amber) R.color.amber_ink else R.color.done_ink))
    }

    /** A page in the bottom bar (TabBar.kt). */
    data class Tab(val label: String, val icon: Int, val onClick: () -> Unit)

    /** The item type as a small coloured tag, a pill (Normal, Small box, Package). */
    fun tag(label: String, key: String): TextView {
        val (back, ink) = when (key) {
            "small_box" -> R.color.tag_small_back to R.color.tag_small_ink
            "package" -> R.color.tag_package_back to R.color.tag_package_ink
            else -> R.color.tag_normal_back to R.color.tag_normal_ink
        }
        return text(label, 14f, ink, bold = true).apply {
            background = rounded(color(back), radius = PILL)
            setPadding(dp(12), dp(3), dp(12), dp(3))
        }
    }

    /**
     * A status as a small coloured pill (0.2.3): green (Active, Paid), amber (Receipt with boss,
     * Counting), grey (Done), red (Forfeited, Receipt reported lost, Cancelled).
     */
    fun statusTag(label: String, key: String): TextView {
        val (back, ink) = when (key) {
            "active", "paid" -> R.color.good_back to R.color.good
            "with_boss", "counting" -> R.color.amber_back to R.color.amber_ink
            "forfeited", "lost", "cancelled" -> R.color.bad_back to R.color.bad
            else -> R.color.done_back to R.color.done_ink
        }
        return text(label, 14f, ink, bold = true).apply {
            background = rounded(color(back), radius = PILL)
            setPadding(dp(12), dp(3), dp(12), dp(3))
            gravity = Gravity.CENTER
        }
    }

    /** A box that looks like an input box and opens a picker when tapped (the date, 0.2.3). */
    fun pickBox(value: String, hint: String, iconId: Int, onClick: () -> Unit): TextView =
        text(value.ifEmpty { hint }, 20f, if (value.isEmpty()) R.color.secondary else R.color.text).apply {
            background = RippleDrawable(ColorStateList.valueOf(0x22000000),
                rounded(color(R.color.card), color(R.color.border), 18), rounded(0xFF000000.toInt(), radius = 18))
            setPadding(dp(18), dp(14), dp(18), dp(14))
            minHeight = dp(60)
            gravity = Gravity.CENTER_VERTICAL
            setCompoundDrawablesRelativeWithIntrinsicBounds(0, 0, iconId, 0)
            compoundDrawablePadding = dp(10)
            compoundDrawableTintList = ColorStateList.valueOf(color(R.color.navy))
            setOnClickListener { onClick() }
        }

    /**
     * One loan of a first line as a card (0.2.3), short, as the Counter's Pick the customer: the
     * item number and its type, the status as a tag in the top corner, the customer and the amount.
     */
    fun loanLine(code: String, type: String, typeKey: String, name: String, amount: String, tag: String, tagKey: String,
                 onClick: () -> Unit): LinearLayout {
        val number = FitRow(activity, dp(8), dp(4)).apply {
            addView(text(code, 22f, bold = true).apply { maxLines = 1 })
            addView(tag(type, typeKey))
        }
        val top = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            addView(number, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            addView(statusTag(tag, tagKey).apply { maxWidth = dp(160) },
                LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { leftMargin = dp(10) })
        }
        return column().apply {
            background = RippleDrawable(ColorStateList.valueOf(0x22000000), rounded(color(R.color.card), radius = CARD), null)
            elevation = dp(2).toFloat()
            setPadding(dp(18), dp(12), dp(18), dp(12))
            add(top)
            add(text(name, 19f, bold = true), top = dp(2))
            add(text(amount, 16f, R.color.secondary))
            setOnClickListener { onClick() }
        }
    }

    /**
     * Facts in two neat columns (0.2.3): a small grey label over each value, two to a row; one
     * to a row at a very large font size, where two would be too narrow to read.
     */
    fun pairs(cells: List<Pair<String, CharSequence>>): LinearLayout {
        val across = if (activity.resources.configuration.fontScale > 1.4f) 1 else 2
        return column().apply {
            cells.chunked(across).forEachIndexed { index, row ->
                val line = LinearLayout(activity).apply { orientation = LinearLayout.HORIZONTAL }
                row.forEachIndexed { at, (label, value) ->
                    line.addView(column().apply {
                        add(text(label, 13f, R.color.secondary))
                        add(text(value, 16f, bold = true), top = dp(2))
                    }, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f).apply { if (at > 0) leftMargin = dp(14) })
                }
                if (row.size < across) line.addView(View(activity), LinearLayout.LayoutParams(0, 0, 1f).apply { leftMargin = dp(14) })
                add(line, top = if (index == 0) 0 else dp(12))
            }
        }
    }

    /** Today's total to redeem, highlighted: white on the shop's navy, the interest small under it. */
    fun totalBox(label: String, total: String, detail: String): LinearLayout = column().apply {
        background = rounded(color(R.color.navy), radius = 20)
        setPadding(dp(18), dp(14), dp(18), dp(14))
        add(text(label, 14f, R.color.on_navy, bold = true))
        add(oneLine(total, 28, 18, android.R.color.white, bold = true), top = dp(2))
        add(text(detail, 14f, R.color.on_navy), top = dp(2))
    }

    /** An amber box (0.2.4): something to look at, in bold, and a line under it. */
    fun notice(title: String, detail: String): LinearLayout = column().apply {
        background = rounded(color(R.color.amber_back), radius = 18)
        setPadding(dp(18), dp(12), dp(18), dp(12))
        add(text(title, 17f, R.color.amber_ink, bold = true))
        if (detail.isNotEmpty()) add(text(detail, 16f, R.color.amber_ink), top = dp(2))
    }

    /** What an item card is made of, so Done can move its parts without drawing it again. */
    class ItemCard(val view: LinearLayout, val strike: View, val words: View, val tick: View, val button: Button)

    /** An item card's background: white, or (0.2.3) red while its count is cancelled and it is not put back yet. */
    fun itemBack(red: Boolean): RippleDrawable = RippleDrawable(ColorStateList.valueOf(0x22000000),
        if (red) rounded(color(R.color.bad_back), color(R.color.bad), CARD) else rounded(color(R.color.card), radius = CARD), null)

    /**
     * One item to fetch as a card (0.2.1): the number big (with its strike-through, drawn when
     * done), the type as a tag, when it came out, and its button; a done card has a green tick
     * and is greyed but readable. 0.2.3: its state as a tag beside the type (`state`, `stateKey`:
     * Counting amber, Paid green, Cancelled · put it back red; none from an older PC app), and a
     * cancelled one not put back yet is red.
     */
    fun itemCard(code: String, type: String, typeKey: String, state: String, stateKey: String, time: String, done: Boolean,
                 button: Button, onClick: () -> Unit): ItemCard {
        val number = text(code, 32f, bold = true).apply { maxLines = 1 } // as wide as the number, so the strike-through is too
        val strike = View(activity).apply {
            setBackgroundColor(color(R.color.text))
            pivotX = 0f
            scaleX = if (done) 1f else 0f
        }
        // The line is as wide as the number's own letters (a full-width line would make the box full width)
        val across = kotlin.math.ceil(number.paint.measureText(code)).toInt()
        val numberBox = FrameLayout(activity).apply {
            addView(number, FrameLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
            addView(strike, FrameLayout.LayoutParams(across, dp(3), Gravity.CENTER_VERTICAL))
        }
        val tick = icon(R.drawable.ic_tick, R.color.done_tick, 26).apply {
            alpha = if (done) 1f else 0f
            scaleX = if (done) 1f else 0.6f
            scaleY = scaleX
        }
        val top = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            addView(numberBox, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT))
            addView(tick, LinearLayout.LayoutParams(dp(26), dp(26)).apply { leftMargin = dp(8) })
        }
        // The tag, and the time beside it; under it when they don't fit side by side (a large
        // font, a small screen), so the time is never cut short
        val under = FitRow(activity, dp(10), dp(4)).apply {
            addView(tag(type, typeKey))
            if (state.isNotEmpty()) addView(statusTag(state, stateKey))
            if (time.isNotEmpty()) addView(text(time, 14f, R.color.secondary))
        }
        val words = column().apply {
            add(top)
            add(under, top = dp(6))
            alpha = if (done) DONE_ALPHA else 1f
        }
        button.minWidth = dp(112)
        val view = LinearLayout(activity).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            background = itemBack(stateKey == "cancelled" && !done)
            elevation = dp(if (done) 0 else 2).toFloat()
            setPadding(dp(18), dp(14), dp(14), dp(14))
            addView(words, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            addView(button, LinearLayout.LayoutParams(WRAP_CONTENT, WRAP_CONTENT).apply { leftMargin = dp(12) })
            setOnClickListener { onClick() }
        }
        return ItemCard(view, strike, words, tick, button)
    }

    /** Done drawn (or undone): the strike-through across the number, the card greys, the tick shows. */
    fun markCard(card: ItemCard, done: Boolean) {
        val to = if (done) 1f else 0f
        val small = if (done) 1f else 0.6f
        if (!moving) {
            card.strike.scaleX = to
            card.words.alpha = if (done) DONE_ALPHA else 1f
            card.tick.alpha = to
            card.tick.scaleX = small
            card.tick.scaleY = small
        } else {
            card.strike.animate().scaleX(to).setDuration(MOVE_MS).start()
            card.words.animate().alpha(if (done) DONE_ALPHA else 1f).setDuration(MOVE_MS).start()
            card.tick.animate().alpha(to).scaleX(small).scaleY(small).setDuration(MOVE_MS).start()
        }
        card.view.elevation = dp(if (done) 0 else 2).toFloat()
    }

    /** The empty page: a simple icon, a line and a hint. */
    fun empty(iconId: Int, title: String, hint: String): LinearLayout = card(gap = 10).apply {
        gravity = Gravity.CENTER_HORIZONTAL
        add(LinearLayout(activity).apply {
            gravity = Gravity.CENTER
            addView(icon(iconId, R.color.secondary, 64))
        })
        add(text(title, 21f, bold = true).apply { gravity = Gravity.CENTER }, top = dp(12))
        add(text(hint, 16f, R.color.secondary).apply { gravity = Gravity.CENTER }, top = dp(6))
    }

    /** After Approve: a green tick, for a moment. */
    fun approvedTick(words: String): LinearLayout = card(gap = 10).apply {
        gravity = Gravity.CENTER_HORIZONTAL
        add(LinearLayout(activity).apply {
            gravity = Gravity.CENTER
            addView(FrameLayout(activity).apply {
                background = rounded(color(R.color.good_back), radius = 44)
                addView(icon(R.drawable.ic_tick, R.color.done_tick, 52), FrameLayout.LayoutParams(dp(52), dp(52), Gravity.CENTER))
            }, LinearLayout.LayoutParams(dp(88), dp(88)))
        })
        add(text(words, 22f, R.color.good, bold = true).apply { gravity = Gravity.CENTER }, top = dp(12))
    }

    /** A view arriving: slides `fromY` up (or down) and fades in. */
    fun arrive(view: View, fromY: Int) {
        if (!moving) return
        view.alpha = 0f
        view.translationY = fromY.toFloat()
        view.animate().alpha(1f).translationY(0f).setDuration(MOVE_MS).start()
    }

    /** A card of facts: a small grey label over each value. */
    fun facts(rows: List<Pair<String, View>>): LinearLayout = card(gap = 0).apply {
        rows.forEachIndexed { index, (label, value) ->
            add(text(label, 14f, R.color.secondary), top = if (index == 0) 0 else dp(14))
            add(value, top = dp(2))
        }
    }

    fun column(): LinearLayout = LinearLayout(activity).apply {
        orientation = LinearLayout.VERTICAL
        gravity = Gravity.TOP
    }

    companion object {
        const val MOVE_MS = 200L
        const val DONE_ALPHA = 0.62f
        const val CARD = 26 // the cards' corners (0.2.2: big and round)
        const val PILL = 999 // a full pill: buttons, tags, the bottom bar
        const val HEADER_CORNER = 26
        const val PRESSED = 0.96f // a pressed button's size
    }
}

/**
 * A row whose parts go one under the other when they don't fit side by side (0.2.1: an item's
 * tag and its time at Android's largest font size): `gap` between them across, `drop` down.
 */
class FitRow(context: Context, private val gap: Int, private val drop: Int) : LinearLayout(context) {
    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val free = MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED)
        var needed = paddingLeft + paddingRight
        for (index in 0 until childCount) {
            val child = getChildAt(index)
            child.measure(free, free)
            needed += child.measuredWidth + if (index > 0) gap else 0
        }
        val stacked = MeasureSpec.getMode(widthMeasureSpec) != MeasureSpec.UNSPECIFIED &&
            needed > MeasureSpec.getSize(widthMeasureSpec)
        orientation = if (stacked) VERTICAL else HORIZONTAL
        gravity = if (stacked) Gravity.START else Gravity.CENTER_VERTICAL
        for (index in 1 until childCount) {
            (getChildAt(index).layoutParams as LayoutParams).apply {
                leftMargin = if (stacked) 0 else gap
                topMargin = if (stacked) drop else 0
            }
        }
        super.onMeasure(widthMeasureSpec, heightMeasureSpec)
    }
}

fun LinearLayout.add(view: View, top: Int = 0, height: Int = WRAP_CONTENT): LinearLayout {
    addView(view, LinearLayout.LayoutParams(MATCH_PARENT, height).apply { topMargin = top })
    return this
}
