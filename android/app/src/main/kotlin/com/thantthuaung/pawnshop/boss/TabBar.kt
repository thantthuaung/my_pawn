// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.content.Context
import android.content.res.ColorStateList
import android.graphics.Canvas
import android.graphics.Outline
import android.graphics.Paint
import android.graphics.RenderEffect
import android.graphics.RenderNode
import android.graphics.Shader
import android.graphics.drawable.RippleDrawable
import android.os.Build
import android.text.TextUtils
import android.util.TypedValue
import android.view.Gravity
import android.view.View
import android.view.ViewGroup.LayoutParams.MATCH_PARENT
import android.view.ViewGroup.LayoutParams.WRAP_CONTENT
import android.view.ViewOutlineProvider
import android.view.ViewTreeObserver
import android.view.animation.OvershootInterpolator
import android.widget.FrameLayout
import android.widget.ImageView
import android.widget.LinearLayout
import android.widget.TextView
import androidx.annotation.RequiresApi

/**
 * The bottom bar (0.2.2): a pill floating above the page, with a soft shadow, and an icon and
 * a label for each page. On Android 12 and newer it is frosted glass: the page under it,
 * blurred, behind a strong white veil, so its own icons and labels stay easy to read (nothing
 * else sits on it); on older phones it is solid white. The chosen page's highlight, a pill,
 * slides there with a little spring (it jumps with "Remove animations"); Approve's red badge
 * stays. `source`: the pages, whose picture the glass blurs.
 */
class TabBar(private val ui: Ui, context: Context, private val source: View, tabs: List<Ui.Tab>, dotOn: Int) :
    FrameLayout(context) {
    /** Approve's red badge, shown while the PC asks for an OK. */
    val badge: View
    private val row = LinearLayout(context)
    private val cells = mutableListOf<View>()
    private val icons = mutableListOf<ImageView>()
    private val labels = mutableListOf<TextView>()
    private val highlight = View(context)
    private var chosen = -1
    private var sliding = false
    private val frost: Frost? = if (Build.VERSION.SDK_INT >= 31 && !solid) Frost(ui) else null

    /** While the pages change under frosted glass, the glass is drawn again (only then). */
    private val follow = ViewTreeObserver.OnPreDrawListener {
        if (source.isDirty) invalidate()
        true
    }

    init {
        setWillNotDraw(false)
        clipToOutline = true
        outlineProvider = object : ViewOutlineProvider() {
            override fun getOutline(view: View, outline: Outline) {
                outline.setRoundRect(0, 0, view.width, view.height, view.height / 2f)
            }
        }
        elevation = ui.dp(10).toFloat()
        outlineSpotShadowColor = ui.color(R.color.navy)
        outlineAmbientShadowColor = ui.color(R.color.navy)
        if (frost == null) background = ui.rounded(ui.color(R.color.card), radius = Ui.PILL)
        setPadding(ui.dp(6), ui.dp(6), ui.dp(6), ui.dp(6))
        highlight.background = ui.rounded(ui.color(R.color.pill), radius = Ui.PILL)
        highlight.visibility = INVISIBLE
        addView(highlight, LayoutParams(0, 0))
        row.orientation = LinearLayout.HORIZONTAL
        var dot: View? = null
        tabs.forEachIndexed { index, tab ->
            val icon = ui.icon(tab.icon, R.color.tab_ink, 24)
            val iconBox = FrameLayout(context).apply {
                addView(icon, LayoutParams(ui.dp(24), ui.dp(24), Gravity.CENTER))
            }
            if (index == dotOn) {
                dot = View(context).apply {
                    background = ui.rounded(ui.color(R.color.bad), radius = Ui.PILL)
                    visibility = GONE
                }
                iconBox.addView(dot, LayoutParams(ui.dp(11), ui.dp(11), Gravity.TOP or Gravity.END))
            }
            val label = ui.text(tab.label, LABEL_SP, R.color.tab_ink).apply {
                maxLines = 1
                ellipsize = TextUtils.TruncateAt.END
                gravity = Gravity.CENTER
                setLineSpacing(0f, 1f)
            }
            val cell = LinearLayout(context).apply {
                orientation = LinearLayout.VERTICAL
                gravity = Gravity.CENTER
                contentDescription = tab.label
                setPadding(ui.dp(2), ui.dp(6), ui.dp(2), ui.dp(5))
                background = RippleDrawable(ColorStateList.valueOf(0x1F16233F), null,
                    ui.rounded(0xFF000000.toInt(), radius = Ui.PILL))
                setOnClickListener { tab.onClick() }
                addView(iconBox, LinearLayout.LayoutParams(ui.dp(36), ui.dp(28)))
                addView(label, LinearLayout.LayoutParams(MATCH_PARENT, WRAP_CONTENT))
            }
            row.addView(cell, LinearLayout.LayoutParams(0, WRAP_CONTENT, 1f))
            cells += cell
            icons += icon
            labels += label
        }
        badge = dot ?: View(context)
        addView(row, LayoutParams(MATCH_PARENT, WRAP_CONTENT))
    }

    /** The chosen page: its icon and label navy and bold, the highlight sliding there. */
    fun select(index: Int) {
        if (index == chosen || index !in cells.indices) return
        val first = chosen < 0
        chosen = index
        cells.indices.forEach { i ->
            val on = i == index
            val ink = ui.color(if (on) R.color.navy else R.color.tab_ink)
            icons[i].imageTintList = ColorStateList.valueOf(ink)
            labels[i].setTextColor(ink)
            labels[i].typeface = Fonts.of(context, bold = on)
            cells[i].isSelected = on
        }
        highlight.animate().cancel()
        if (first || !isLaidOut || !ui.moving) {
            sliding = false
            place()
            return
        }
        sliding = true
        highlight.animate().translationX(target()).setDuration(SLIDE_MS).setInterpolator(OvershootInterpolator(1.4f))
            .withEndAction { sliding = false }.start()
    }

    private fun target(): Float = (cells[chosen].left - cells[0].left).toFloat()

    private fun place() {
        highlight.visibility = if (chosen < 0) INVISIBLE else VISIBLE
        if (chosen >= 0 && isLaidOut) highlight.translationX = target()
    }

    private val labelSize = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, LABEL_SP, resources.displayMetrics)
    private val probe = Paint()

    /** At a large font size every label gets a little smaller together, so none is cut short ("Appr…"). */
    override fun onMeasure(widthMeasureSpec: Int, heightMeasureSpec: Int) {
        val width = MeasureSpec.getSize(widthMeasureSpec)
        if (width > 0 && labels.isNotEmpty()) {
            val room = (width - paddingLeft - paddingRight) / labels.size - ui.dp(8) // a cell, less its padding
            probe.typeface = Fonts.of(context, bold = true) // the chosen page's label is bold: the widest
            probe.textSize = labelSize
            val widest = labels.maxOf { probe.measureText(it.text.toString()) }
            val size = if (widest > room && room > 0) labelSize * room / widest else labelSize
            labels.forEach { it.setTextSize(TypedValue.COMPLEX_UNIT_PX, size) }
        }
        super.onMeasure(widthMeasureSpec, heightMeasureSpec)
    }

    override fun onLayout(changed: Boolean, left: Int, top: Int, right: Int, bottom: Int) {
        super.onLayout(changed, left, top, right, bottom)
        val first = cells.firstOrNull() ?: return
        // The highlight covers the first page's cell; it moves along by translationX
        highlight.layout(row.left + first.left, row.top + first.top, row.left + first.right, row.top + first.bottom)
        if (!sliding) place()
    }

    override fun onAttachedToWindow() {
        super.onAttachedToWindow()
        if (frost != null) viewTreeObserver.addOnPreDrawListener(follow)
    }

    override fun onDetachedFromWindow() {
        viewTreeObserver.removeOnPreDrawListener(follow)
        super.onDetachedFromWindow()
    }

    override fun onDraw(canvas: Canvas) {
        frost?.draw(canvas, this, source)
        super.onDraw(canvas)
    }

    /** Android 12's blur: the pages under the bar, drawn again blurred, then the white veil. */
    @RequiresApi(31)
    private class Frost(ui: Ui) {
        private val blur = ui.dp(22).toFloat()
        private val node = RenderNode("glass").apply {
            setRenderEffect(RenderEffect.createBlurEffect(blur, blur, Shader.TileMode.CLAMP))
        }
        private val veil = Paint().apply { color = ui.color(R.color.glass_veil) }
        private val page = ui.color(R.color.page)
        private val here = IntArray(2)
        private val there = IntArray(2)
        private var drawing = false

        fun draw(canvas: Canvas, bar: View, source: View) {
            if (!canvas.isHardwareAccelerated || bar.width == 0 || bar.height == 0 || drawing) return
            drawing = true
            try {
                bar.getLocationInWindow(here)
                source.getLocationInWindow(there)
                node.setPosition(0, 0, bar.width, bar.height)
                val recording = node.beginRecording(bar.width, bar.height)
                recording.drawColor(page)
                recording.translate((there[0] - here[0]).toFloat(), (there[1] - here[1]).toFloat())
                source.draw(recording)
                node.endRecording()
                canvas.drawRenderNode(node)
                canvas.drawRect(0f, 0f, bar.width.toFloat(), bar.height.toFloat(), veil)
            } finally {
                drawing = false
            }
        }
    }

    companion object {
        const val SLIDE_MS = 260L
        const val LABEL_SP = 12.5f

        /** Only in a test build: the older phones' look (solid, no glass) on a newer phone. */
        var solid = false
    }
}
