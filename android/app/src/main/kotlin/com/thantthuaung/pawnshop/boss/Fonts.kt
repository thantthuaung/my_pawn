// Pawn Shop Counter, made by Thant Thu Aung (Teddy).
// Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
package com.thantthuaung.pawnshop.boss

import android.content.Context
import android.graphics.Typeface
import android.graphics.fonts.Font
import android.graphics.fonts.FontFamily
import android.graphics.fonts.FontStyle
import java.io.IOException

/**
 * Burmese in Unicode whatever the phone's own font: many phones in Myanmar have a Zawgyi
 * system font, which shows Unicode Burmese (the shop's names) as broken text. Every text in
 * the app uses Noto Sans Myanmar v2.107, bundled (SIL Open Font License 1.1: its text is in
 * assets/fonts/NotoSansMyanmar-OFL.txt), then the phone's own sans-serif for anything it has
 * no letter for.
 */
object Fonts {
    private val made = HashMap<Boolean, Typeface>()

    fun of(context: Context, bold: Boolean = false): Typeface = made.getOrPut(bold) {
        try {
            val font = Font.Builder(context.resources,
                if (bold) R.font.noto_sans_myanmar_bold else R.font.noto_sans_myanmar_regular).build()
            Typeface.CustomFallbackBuilder(FontFamily.Builder(font).build())
                .setSystemFallback("sans-serif")
                .setStyle(FontStyle(if (bold) FontStyle.FONT_WEIGHT_BOLD else FontStyle.FONT_WEIGHT_NORMAL,
                    FontStyle.FONT_SLANT_UPRIGHT))
                .build()
        } catch (error: IOException) {
            if (bold) Typeface.DEFAULT_BOLD else Typeface.DEFAULT
        }
    }
}
