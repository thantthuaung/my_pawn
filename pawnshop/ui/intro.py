# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The start-up intro: the Axora brand animation (Navy), drawn with QPainter.

A port of design/axora/axora-intro.html. As there, one number t (seconds, 0 to 8.8)
drives everything: its CSS keyframes are the tracks below (percentages of 8.8 s,
straight lines between them) and its canvas draw() is Scene._canvas.
Phases: 01 Gather 0–2 s · 02 Form 2–3.8 s · 03 Emerge 3.8–6.8 s · 04 Arrive 6.8–8.8 s.

It fills the main window. It starts in a window of its own while the database opens,
then carries on over the main window once that is built (Intro.over), the Counter
waiting beneath. At the end the logo blurs away and the Counter fades up over the
navy. A click or any key skips straight to the Counter. If the app is still loading at
6.8 s (a database upgrade), the logo holds until it is ready, then the ending plays.
On a PC too slow for 30 frames a second the blur gets simpler (Scene.quality)."""
from __future__ import annotations

import logging
import math
import random
import time
from collections import deque
from collections.abc import Callable

from PySide6.QtCore import QEvent, QLineF, QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QBrush, QCloseEvent, QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPaintEvent, QPen,
    QPixmap, QPolygonF, QRadialGradient, QTransform,
)
from PySide6.QtWidgets import QApplication, QWidget

from pawnshop.ui import axora
from pawnshop.ui import strings as s
from pawnshop.ui.axora import ROOT, SIZE, THEME, blur, css, draw_blurred, new_image, tinted

log = logging.getLogger("pawnshop")

END = 8.8  # seconds
HOLD = 6.8  # 04 Arrive starts here; while the app is still loading, the finished logo waits here
FRAME_MS = 16  # about 60 frames a second
MAX_STEP = .05  # a late frame moves the intro on by at most this, as in the reference
MODIFIER_KEYS = (Qt.Key.Key_Shift, Qt.Key.Key_Control, Qt.Key.Key_Alt, Qt.Key.Key_Meta, Qt.Key.Key_AltGr)

# The CSS @keyframes: (percent of END, value), straight lines between, held before the
# first and after the last. Several properties together make a tuple.
NEBULA_OPACITY = ((0, 0), (25, 1))
NEBULA_SCALE = ((0, .7), (100, 1.2))
GROUND = ((20, 0), (42, 1))  # .floor and .floorline: opacity
SCULPT_OPACITY = ((17, 0), (27, .75), (44, 1))
SCULPT_TURN = ((17, (-60, 18, .65)), (44, (8, -4, 1.04)), (55, (0, 0, 1)))  # rotateY, rotateX, scale
LEFT = ((16, (-65, 30, -30)), (43, (0, 0, 0)))  # translate x, y, rotate
RIGHT = ((16, (65, -30, 30)), (43, (0, 0, 0)))
BRIDGE = ((22, (0, 50)), (43, (1, 0)))  # opacity, translateY
WORD = ((40, (0, 15, 22, 25)), (57, (1, 0, 0, 13)))  # opacity, blur, translateY, letter-spacing
TAG = ((53, (0, 8)), (65, (1, 0)))  # opacity, translateY
FLASH = ((35, 0), (40, .7), (48, 0))
BEAM = ((30, (0, 0)), (37, (.7, 1)), (44, (0, 1.3)))  # opacity, scaleY (of the line turned 20°)
IDENTITY = ((78, (1, 1, 0)), (88, (0, 1.15, 14)))  # opacity, scale, blur
CORNERS = ((78, 1), (88, 0))
COUNTER = ((85, (0, 15)), (100, (1, 0)))  # opacity, translateY
STILL_FROM = 55  # percent: from here the A has stopped turning
SHOWING_FROM = .85 * END  # the Counter starts to fade up

# The page's sizes (CSS px).
WORD_FONTS = ["Arial", "Helvetica", "Liberation Sans"]
MONO_FONTS = ["Menlo", "Consolas", "DejaVu Sans Mono", "Courier New"]  # font: 9px monospace
WORD_SIZE = (43, 5.5, 72)  # clamp(43px, 5.5vw, 72px)
WORD_LINE, WORD_PAD, WORD_GAP = 1.2, 13, 25  # line-height; padding-left; margin-top
TAG_SIZE, TAG_SPACING, TAG_GAP = 8, 4, 18
IDENTITY_PAD = 14  # padding-bottom
CORNER_SIZE, CORNER_SPACING, CORNER_X, CORNER_TOP, CORNER_BOTTOM = 9, 2, 28, 26, 25
DOT, DOT_GAP, DOT_GLOW = 5, 9, 10  # the dot before AXORA — EMERGENCE, its margin and its glow
PERSPECTIVE = 800
BEAM_ANGLE, BEAM_SPREAD, BEAM_GLOW = 20, 5, 24  # box-shadow: 0 0 24px 5px
FLOOR_BOX = (.2, .11, .6, .18)  # left, bottom, width, height
FLOOR_BLUR = 16
CANVAS_CENTRE_UP = 55  # the particles' centre is this far above the middle

# 220 particles on a golden-angle spiral: angle, radius, depth, size.
POINTS = [(i * 2.399963, 70 + (i * 47 % 240), (i % 17) / 17, .5 + (i % 5) * .3) for i in range(220)]
RING = QPolygonF([QPointF(math.cos(i / 190 * math.tau), math.sin(i / 190 * math.tau)) for i in range(190)])


def smooth(x: float) -> float:
    c = max(0.0, min(1.0, x))
    return c * c * (3 - 2 * c)


def track(t: float, frames: tuple) -> float | tuple:
    """A keyframe track's value at t."""
    percent = t / END * 100
    if percent <= frames[0][0]:
        return frames[0][1]
    for (p0, v0), (p1, v1) in zip(frames, frames[1:]):
        if percent <= p1:
            k = (percent - p0) / (p1 - p0)
            if isinstance(v0, tuple):
                return tuple(a + (b - a) * k for a, b in zip(v0, v1))
            return v0 + (v1 - v0) * k
    return frames[-1][1]


def _noise_tile(size: int = 128) -> QImage:
    """Random amounts of 0 to 1 level (8-bit) for each colour, at 16 bits a channel; the same each time."""
    rnd = random.Random(7).randbytes(size * size * 3)
    data = bytearray(size * size * 8)  # red, green, blue, alpha: 16 bits each, low byte first
    data[0::8], data[2::8], data[4::8] = rnd[0::3], rnd[1::3], rnd[2::3]
    return QImage(bytes(data), size, size, size * 8, QImage.Format.Format_RGBA64_Premultiplied).copy()


def box_shadow_sigma(blur_radius: float) -> float:
    """CSS box-shadow's blur radius is twice the Gaussian's standard deviation."""
    return blur_radius / 2


def make_font(families: list[str], px: float, spacing: float = 0) -> QFont:
    font = QFont()
    font.setFamilies(families)
    font.setPixelSize(max(1, round(px)))
    font.setWeight(QFont.Weight.Normal)
    if families is MONO_FONTS:
        font.setStyleHint(QFont.StyleHint.Monospace)
    if spacing:
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
    return font


def radial(painter: QPainter, centre: QPointF, rx: float, ry: float, color: QColor, stop: float) -> None:
    """CSS radial-gradient(ellipse, color, transparent stop%) whose 100% ellipse is rx × ry."""
    gradient = QRadialGradient(QPointF(0, 0), 1)
    gradient.setColorAt(0, color)
    clear = QColor(color)
    clear.setAlpha(0)
    gradient.setColorAt(stop, clear)
    brush = QBrush(gradient)
    brush.setTransform(QTransform().translate(centre.x(), centre.y()).scale(rx, ry))
    painter.fillRect(QRectF(centre.x() - rx * stop, centre.y() - ry * stop, 2 * rx * stop, 2 * ry * stop), brush)


def homography(m: list[list[float]], centre: QPointF, origin: QPointF, d: float = PERSPECTIVE) -> QTransform:
    """A flat element turned in 3D (CSS matrix m, about its centre) and seen through
    `perspective: d` from `origin`: as a 2D projective transform from its own
    coordinates (relative to its centre) to the page."""
    ox, oy = origin.x(), origin.y()
    m20, m21 = m[2][0] / d, m[2][1] / d
    return QTransform(
        m[0][0] - ox * m20, m[1][0] - oy * m20, -m20,
        m[0][1] - ox * m21, m[1][1] - oy * m21, -m21,
        centre.x(), centre.y(), 1,
    )


def turned(rotate_y: float, rotate_x: float, scale: float) -> list[list[float]]:
    """CSS rotateY(a) rotateX(b) scale(s) as a 3 × 3 matrix (the columns x, y, z)."""
    a, b = math.radians(rotate_y), math.radians(rotate_x)
    return [
        [scale * math.cos(a), scale * math.sin(a) * math.sin(b), math.sin(a) * math.cos(b)],
        [0, scale * math.cos(b), -math.sin(b)],
        [-scale * math.sin(a), scale * math.cos(a) * math.sin(b), math.cos(a) * math.cos(b)],
    ]


class Layout:
    """Where everything goes on a w × h stage, as the page's CSS puts it."""

    def __init__(self, w: float, h: float, ratio: float):
        self.w, self.h, self.ratio = w, h, ratio
        self.centre = QPointF(w / 2, h / 2)  # also the 3D turn's point of view (perspective-origin)
        self.canvas_centre = QPointF(w / 2, h / 2 - CANVAS_CENTRE_UP)
        self.scale = min(w / 800, h / 570, 1.25)
        low, vw, high = WORD_SIZE
        self.word_font = make_font(WORD_FONTS, min(max(low, w * vw / 100), high))
        word = QFontMetricsF(self.word_font)
        self.word_line = WORD_LINE * self.word_font.pixelSize()
        self.tag_font = make_font(WORD_FONTS, TAG_SIZE, TAG_SPACING)
        tag = QFontMetricsF(self.tag_font)
        tag_line = tag.lineSpacing()  # line-height: normal
        # .identity: a centred column (the A, the word, the tagline) above 14 px of padding.
        top = (h - IDENTITY_PAD - (SIZE + WORD_GAP + self.word_line + TAG_GAP + tag_line)) / 2
        # The A's box, on whole screen pixels so the finished A is sharp.
        self.sculpture = QRectF(self.snap(w / 2 - SIZE / 2), self.snap(top), SIZE, SIZE)
        self.word_top = top + SIZE + WORD_GAP
        self.word_baseline = self.word_top + (self.word_line - word.ascent() - word.descent()) / 2 + word.ascent()
        tag_top = self.word_top + self.word_line + TAG_GAP
        self.tag_text = s.INTRO_TAGLINE.upper()
        self.tag_x = w / 2 - tag.horizontalAdvance(self.tag_text) / 2  # its width ends with the spacing too
        self.tag_baseline = tag_top + (tag_line - tag.ascent() - tag.descent()) / 2 + tag.ascent()
        self.corner_font = make_font(MONO_FONTS, CORNER_SIZE, CORNER_SPACING)
        # The particles' and rings' room (the canvas, but only where they can be).
        half_w, half_h = 309 * self.scale + 3, (154.5 + 22) * self.scale + 3
        c = self.canvas_centre
        self.canvas = QRectF(math.floor(c.x() - half_w), math.floor(c.y() - half_h),
                             math.ceil(2 * half_w) + 1, math.ceil(2 * half_h) + 1)

    def snap(self, x: float) -> float:
        return round(x * self.ratio) / self.ratio

    def word_x(self, font: QFont) -> tuple[float, float]:
        """The word's left and width: centred with its padding, its width ending with the spacing."""
        advance = QFontMetricsF(font).horizontalAdvance(s.INTRO_WORD)
        return self.w / 2 - (WORD_PAD + advance) / 2 + WORD_PAD, advance


class Scene:
    """Paints the intro at time t onto a w × h stage. Keeps what does not change
    (the floor, the beam, the corners, the finished A) as images."""

    def __init__(self):
        self.quality = 2  # of the blur: 2 full, 1 simpler, 0 none (axora.blur)
        self.counter: QPixmap | None = None  # the main window, fading up at the end
        self.counter_at = QPointF(0, 0)
        self.layout: Layout | None = None
        self._pens: tuple[float, dict, dict] | None = None

    # ------------------------------------------------------------ caches

    def _prepare(self, w: float, h: float, ratio: float) -> Layout:
        layout = self.layout
        if layout and (layout.w, layout.h, layout.ratio) == (w, h, ratio):
            return layout
        self.layout = layout = Layout(w, h, ratio)
        self._floor = self._make_floor(layout)
        self._glow = self._make_beam_glow(layout)
        self._corners = self._make_corners(layout)
        self._layer = new_image(layout.canvas.width(), layout.canvas.height(), 1)
        self._crystal: tuple[QImage, QRectF] | None = None
        self._identity_cache: tuple[QImage, QRectF] | None = None
        # The soft layers, a pixel per CSS px: the glows at 16 bits, then all of them at 8.
        self._deep = QImage(math.ceil(w), math.ceil(h), QImage.Format.Format_RGBA64_Premultiplied)
        self._soft = QImage(math.ceil(w), math.ceil(h), QImage.Format.Format_ARGB32_Premultiplied)
        # The noise (0 to 1 level) rounds to the nearest level, so the background starts
        # half a level down: where nothing is drawn it comes out exactly the stage colour.
        stage = css(ROOT["stage"])
        self._stage_below = QColor.fromRgba64(*(c * 257 - 128 for c in stage.getRgb()[:3]), 65535)
        self._noise = QBrush(_noise_tile())
        self._flash_image = self._make_flash(layout)
        # Made now (the first frame, before anything moves) rather than when first needed,
        # which would cost a frame in the middle of the animation.
        self._finished_crystal(layout)
        self._identity_image(layout)
        return layout

    @staticmethod
    def _make_flash(layout: Layout) -> QImage:
        """.flash: a soft ellipse of light over the whole stage. Only its opacity changes,
        so it is made once (smooth, so one pixel per CSS px is enough)."""
        w, h = layout.w, layout.h
        image = QImage(math.ceil(w), math.ceil(h), QImage.Format.Format_ARGB32_Premultiplied)
        image.fill(Qt.GlobalColor.transparent)
        q = QPainter(image)
        radial(q, layout.centre, math.sqrt(2) * w / 2, math.sqrt(2) * h / 2, css(ROOT["flash"]), .65)
        q.end()
        return image

    def _make_floor(self, layout: Layout) -> tuple[QImage, QRectF]:
        """.floor: a soft ellipse of light under the logo, blurred 16 px."""
        left, bottom, width, height = FLOOR_BOX
        w, h = layout.w, layout.h
        box = QRectF(left * w, h - (bottom + height) * h, width * w, height * h)
        margin = 3 * FLOOR_BLUR + 2
        area = box.adjusted(-margin, -margin, margin, margin)
        image = new_image(area.width(), area.height(), 1)  # a soft layer (paint)
        p = QPainter(image)
        p.translate(-area.topLeft())
        radial(p, box.center(), math.sqrt(2) * box.width() / 2, math.sqrt(2) * box.height() / 2, css(ROOT["floor"]), .65)
        p.end()
        return blur(image, FLOOR_BLUR), area

    def _make_beam_glow(self, layout: Layout) -> tuple[QImage, QRectF]:
        """.beam's box-shadow (0 0 24px 5px): its 1 px line, 5 px wider each side, blurred.
        A box-shadow is not drawn under the box itself, so the line's own pixel is left clear."""
        sigma = box_shadow_sigma(BEAM_GLOW)
        line = self._beam_box(layout)
        box = line.adjusted(-BEAM_SPREAD, -BEAM_SPREAD, BEAM_SPREAD, BEAM_SPREAD)
        margin = 3 * sigma + 2
        area = box.adjusted(-margin, -margin, margin, margin)
        area = QRectF(math.floor(area.x()), math.floor(area.y()), math.ceil(area.width()), math.ceil(area.height()))
        shape = new_image(area.width(), area.height(), 1)  # a soft layer (paint)
        p = QPainter(shape)
        p.fillRect(box.translated(-area.topLeft()), css(ROOT["beamglow"]))
        p.end()
        glow = new_image(area.width(), area.height(), 1)
        p = QPainter(glow)
        p.setRenderHints(QPainter.RenderHint.SmoothPixmapTransform | QPainter.RenderHint.Antialiasing)
        draw_blurred(p, QRectF(0, 0, area.width(), area.height()), blur(shape, sigma))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Clear)
        p.fillRect(line.translated(-area.topLeft()), Qt.GlobalColor.transparent)
        p.end()
        return glow, area

    @staticmethod
    def _beam_box(layout: Layout) -> QRectF:
        return QRectF(layout.w / 2, -.05 * layout.h, 1, 1.1 * layout.h)

    def _make_corners(self, layout: Layout) -> list[tuple[QImage, QPointF]]:
        """The four corner labels (and the glowing dot), each a small image with its place."""
        font, ratio = layout.corner_font, layout.ratio
        metrics = QFontMetricsF(font)
        line = metrics.lineSpacing()
        lead = (line - metrics.ascent() - metrics.descent()) / 2 + metrics.ascent()  # top of the line → baseline
        glow = box_shadow_sigma(DOT_GLOW)
        pad = math.ceil(3 * glow + 2)
        labels = []
        for text, right, bottom in (
            (s.INTRO_TOP_LEFT, False, False), (s.INTRO_TOP_RIGHT, True, False),
            (s.INTRO_BOTTOM_LEFT, False, True), (s.INTRO_VERSION, True, True),
        ):
            dot = text == s.INTRO_TOP_LEFT
            width = metrics.horizontalAdvance(text) + (DOT + DOT_GAP if dot else 0)
            x = layout.w - CORNER_X - width if right else CORNER_X
            top = layout.h - CORNER_BOTTOM - line if bottom else CORNER_TOP
            area = QRectF(math.floor(x) - pad, math.floor(top) - pad, math.ceil(width) + 2 * pad + 1, math.ceil(line) + 2 * pad)
            image = new_image(area.width(), area.height(), ratio)
            p = QPainter(image)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.translate(-area.topLeft())
            baseline = top + lead
            if dot:
                circle = QRectF(x, baseline - DOT, DOT, DOT)
                halo = new_image(area.width(), area.height(), ratio)
                h = QPainter(halo)
                h.setRenderHint(QPainter.RenderHint.Antialiasing)
                h.translate(-area.topLeft())
                h.setPen(Qt.PenStyle.NoPen)
                h.setBrush(css(ROOT["dotglow"]))
                h.drawEllipse(circle)
                h.end()
                draw_blurred(p, area, blur(halo, glow))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(css(ROOT["dot"]))
                p.drawEllipse(circle)
                x += DOT + DOT_GAP
            p.setFont(font)
            p.setPen(css(ROOT["corner"]))
            p.drawText(QPointF(x, baseline), text)
            p.end()
            labels.append((image, area.topLeft()))
        return labels

    # ------------------------------------------------------------ a frame

    def paint(self, p: QPainter, w: float, h: float, t: float, held: float = 0.0) -> None:
        """The frame at t. `held`: how long the logo has waited at HOLD (the dust keeps twinkling).

        The soft layers (the background's glows, the floor, the particles, the beam, the
        flash) are painted at one pixel per CSS px, as on the shop's screen, even on a
        sharper one, and copied up; the logo, the corners and the Counter are painted
        sharp on top. The glows are painted at 16 bits a channel and a level of noise
        added as they come down to the screen's 8 (dithering, as the browser does), or
        the dark gradients show rings."""
        layout = self._prepare(w, h, p.device().devicePixelRatioF())
        hints = (
            QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform
            | QPainter.RenderHint.TextAntialiasing
        )
        q = QPainter(self._deep)
        q.setRenderHints(hints)
        q.fillRect(QRectF(0, 0, w, h), self._stage_below)
        self._nebula(q, layout, t)
        self._ground(q, layout, t)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        q.fillRect(QRectF(0, 0, w, h), self._noise)
        q.end()
        q = QPainter(self._soft)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        q.drawImage(QPointF(0, 0), self._deep)
        q.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        q.setRenderHints(hints)
        self._canvas(q, layout, t, held)
        self._beam(q, layout, t)
        self._flash(q, layout, t)
        q.end()
        # Copied up pixel for pixel (smoothing would wash out the dithering), unless the
        # screen's scale isn't a whole number.
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, layout.ratio != int(layout.ratio))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
        p.drawImage(QRectF(0, 0, w, h), self._soft)
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        p.setRenderHints(hints)
        self._identity(p, layout, t)
        opacity = track(t, CORNERS)
        if opacity > 0:
            p.setOpacity(opacity)
            for image, at in self._corners:
                p.drawImage(at, image)
            p.setOpacity(1)
        self._counter(p, t)

    def _nebula(self, p: QPainter, layout: Layout, t: float) -> None:
        """.nebula: two soft ellipses of navy and blue, growing slowly (inset −30%)."""
        opacity = track(t, NEBULA_OPACITY)
        if opacity <= 0:
            return
        w, h = layout.w, layout.h
        scale = track(t, NEBULA_SCALE)
        p.save()
        p.setOpacity(opacity)
        p.translate(layout.centre)
        p.scale(scale, scale)
        p.translate(-layout.centre)
        big_w, big_h = 1.6 * w, 1.6 * h  # the box is 30% bigger each way
        # radial-gradient(ellipse at 65% 60%, ...): the lower layer first, then the one at 50% 44%.
        radial(p, QPointF(-.3 * w + .65 * big_w, -.3 * h + .6 * big_h), math.sqrt(2) * .65 * big_w,
               math.sqrt(2) * .6 * big_h, css(ROOT["neb2"]), .35)
        radial(p, QPointF(-.3 * w + .5 * big_w, -.3 * h + .44 * big_h), math.sqrt(2) * .5 * big_w,
               math.sqrt(2) * .56 * big_h, css(ROOT["neb1"]), .36)
        p.restore()

    def _ground(self, p: QPainter, layout: Layout, t: float) -> None:
        opacity = track(t, GROUND)
        if opacity <= 0:
            return
        p.setOpacity(opacity)
        small, area = self._floor
        draw_blurred(p, area, small)
        line = QLinearGradient(0, 0, layout.w, 0)
        color = css(ROOT["floorline"])
        clear = QColor(color)
        clear.setAlpha(0)
        line.setColorAt(0, clear)
        line.setColorAt(.5, color)
        line.setColorAt(1, clear)
        p.fillRect(QRectF(0, .8 * layout.h - 1, layout.w, 1), line)
        p.setOpacity(1)

    def _particle_paint(self, strength: float) -> tuple[dict, dict]:
        """The particles' pens (trails) and brushes (dots) at this strength (emerge × fade)."""
        if self._pens and self._pens[0] == strength:
            return self._pens[1], self._pens[2]
        trail, dot = THEME["trail"], THEME["dot"]
        pens, brushes = {}, {}
        for _, _, z, size in POINTS:
            alpha = strength * (.25 + z * .6)
            if (z, size) not in pens:
                pen = QPen(trail(alpha), size * .7)
                pen.setCapStyle(Qt.PenCapStyle.FlatCap)  # the canvas's lineCap: butt
                pens[z, size] = pen
            if z not in brushes:
                brushes[z] = QBrush(dot(z, alpha))
        self._pens = (strength, pens, brushes)
        return pens, brushes

    def _canvas(self, p: QPainter, layout: Layout, t: float, held: float) -> None:
        """The reference's draw(): particles with trails, three tilted rings (added up,
        'lighter'), then the faint dust."""
        cx, cy, scale = layout.canvas_centre.x(), layout.canvas_centre.y(), layout.scale
        emerge, collapse, fade = smooth(t / 1.4), smooth((t - 1.5) / 2), 1 - smooth((t - 3.4) / 1.2)
        strength = emerge * fade
        orbit = smooth((t - .5) / 1) * (1 - smooth((t - 3.1) / 1))
        if strength > 0 or orbit > 0:
            layer = self._layer
            layer.fill(Qt.GlobalColor.transparent)
            lp = QPainter(layer)
            lp.setRenderHint(QPainter.RenderHint.Antialiasing)
            lp.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
            lp.translate(-layout.canvas.topLeft())
            if strength > 0:
                pens, brushes = self._particle_paint(strength)
                trails: dict = {key: [] for key in pens}
                dots: dict = {key: [] for key in brushes}
                reach, wave = (1 - collapse * .87) * scale, 22 * scale
                cos, sin = math.cos, math.sin
                for a, r, z, size in POINTS:
                    angle = a + t * (.45 + z * .3)
                    r *= reach
                    x, y = cx + cos(angle) * r, cy + sin(angle) * r * .5 + sin(angle * 2 + t) * wave
                    back = angle - .06
                    trails[z, size].append(QLineF(x, y, cx + cos(back) * r, cy + sin(back) * r * .5 + sin(back * 2 + t) * wave))
                    dots[z].append((QPointF(x, y), size))
                lp.setBrush(Qt.BrushStyle.NoBrush)
                for key, lines in trails.items():
                    lp.setPen(pens[key])
                    lp.drawLines(lines)
                lp.setPen(Qt.PenStyle.NoPen)
                for z, points in dots.items():
                    lp.setBrush(brushes[z])
                    for point, size in points:
                        lp.drawEllipse(point, size, size)
            if orbit > 0:
                pen = QPen(THEME["orbit"](orbit), 1)
                pen.setCapStyle(Qt.PenCapStyle.FlatCap)
                pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
                lp.setPen(pen)
                lp.setBrush(Qt.BrushStyle.NoBrush)
                for j in range(3):
                    # x = r·cos a, y = .34·r·sin a + 35·cos(a + j): an ellipse through 190 points.
                    r = (160 - collapse * 90 + j * 12) * scale
                    ring = QTransform(r, 35 * scale * math.cos(j), 0, .34 * r - 35 * scale * math.sin(j), cx, cy)
                    lp.drawPolyline((QTransform().rotateRadians(t * .7 + j * 2.1) * ring).map(RING))
            lp.end()
            p.drawImage(layout.canvas.topLeft(), layer)
        dust = smooth((t - 3) / 2) * (1 - smooth((t - 7) / 1))
        if dust > 0:
            twinkle = t + held
            p.setPen(Qt.PenStyle.NoPen)
            for i in range(24):
                x, y = (i * 127.3) % layout.w, (i * 67.1) % layout.h
                p.setBrush(THEME["dust"](dust * (.1 + .15 * math.sin(twinkle + i) ** 2)))
                p.drawRect(QRectF(x, y - math.sin(twinkle * .3 + i) * 8, 1.2, 1.2))

    def _beam(self, p: QPainter, layout: Layout, t: float) -> None:
        """.beam: a 1 px line of light and its glow, turned 20° and stretched down the screen."""
        opacity, stretch = track(t, BEAM)
        if opacity <= 0 or stretch <= 0:
            return
        box = self._beam_box(layout)
        origin = box.center()
        p.save()
        p.setOpacity(opacity)
        p.translate(origin)
        p.scale(1, stretch)
        p.rotate(BEAM_ANGLE)
        p.translate(-origin)
        small, area = self._glow
        draw_blurred(p, area, small)
        core = QLinearGradient(0, box.top(), 0, box.bottom())
        color = css(ROOT["beam"])
        clear = QColor(color)
        clear.setAlpha(0)
        core.setColorAt(0, clear)
        core.setColorAt(.5, color)
        core.setColorAt(1, clear)
        p.fillRect(box, core)
        p.restore()

    def _flash(self, p: QPainter, layout: Layout, t: float) -> None:
        opacity = track(t, FLASH)
        if opacity <= 0:
            return
        p.setOpacity(opacity)
        p.drawImage(QRectF(0, 0, layout.w, layout.h), self._flash_image)
        p.setOpacity(1)

    # ------------------------------------------------------------ the logo

    def _identity(self, p: QPainter, layout: Layout, t: float) -> None:
        """.identity: the A, the word and the tagline; at the end all of it blurs, grows and fades."""
        opacity, scale, sigma = track(t, IDENTITY)
        if opacity <= 0:
            return
        if opacity >= 1:
            self._sculpture(p, layout, t)
            self._word(p, layout, t)
            self._tagline(p, layout, t)
            return
        image, area = self._identity_image(layout)
        if sigma >= .5:
            image = self._identity_soft  # blurred anyway: a pixel per CSS px is enough
        p.save()
        p.setOpacity(opacity)
        p.translate(layout.centre)
        p.scale(scale, scale)
        p.translate(-layout.centre)
        draw_blurred(p, area, blur(image, sigma, self.quality))
        p.restore()

    def _identity_image(self, layout: Layout) -> tuple[QImage, QRectF]:
        """The finished logo as one image, for the ending."""
        if self._identity_cache:
            return self._identity_cache
        crystal, crystal_area = self._finished_crystal(layout)
        left, width = layout.word_x(self._word_font(layout, 13))
        word = QRectF(left, layout.word_top, width, layout.word_line)
        margin = 3 * IDENTITY[-1][1][2] + 2
        area = crystal_area.united(word).united(QRectF(layout.tag_x, layout.tag_baseline - TAG_SIZE, 1, TAG_SIZE * 2))
        area = area.adjusted(-margin, -margin, margin, margin)
        area = QRectF(math.floor(area.x()), math.floor(area.y()), math.ceil(area.width()) + 1, math.ceil(area.height()) + 1)
        image = new_image(area.width(), area.height(), layout.ratio)
        q = QPainter(image)
        q.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.TextAntialiasing)
        q.translate(-area.topLeft())
        q.drawImage(crystal_area.topLeft(), crystal)
        self._word(q, layout, END)
        self._tagline(q, layout, END)
        q.end()
        self._identity_cache = (image, area)
        self._identity_soft = image if layout.ratio == 1 else image.scaled(
            round(area.width()), round(area.height()), Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._identity_soft.setDevicePixelRatio(1)
        return self._identity_cache

    def _finished_crystal(self, layout: Layout) -> tuple[QImage, QRectF]:
        """The A once it has stopped turning, with its drop shadow (made once)."""
        if not self._crystal:
            image = axora.crystal_image(SIZE, layout.ratio)
            margin = axora.crystal_margin(SIZE)
            self._crystal = (image, QRectF(layout.sculpture.topLeft() - QPointF(margin, margin),
                                           image.deviceIndependentSize()))
        return self._crystal

    def _sculpture(self, p: QPainter, layout: Layout, t: float) -> None:
        """.sculpture: the A turns in from rotateY(−60°) as its strokes slide together and
        the bridge rises, with its drop shadow; then it stays (an image made once)."""
        opacity = track(t, SCULPT_OPACITY)
        if opacity <= 0:
            return
        p.setOpacity(opacity)
        if t / END * 100 >= STILL_FROM:
            image, area = self._finished_crystal(layout)
            p.drawImage(area.topLeft(), image)
            p.setOpacity(1)
            return
        image, area = self._turning_crystal(layout, t)
        box = layout.sculpture
        place = homography(turned(*track(t, SCULPT_TURN)), box.center(), layout.centre)
        # The image's own pixels → the A's box, centred → the page.
        p.save()
        p.setTransform(QTransform.fromTranslate(area.x() - SIZE / 2, area.y() - SIZE / 2) * place)
        p.drawImage(QPointF(0, 0), image)
        p.restore()
        p.setOpacity(1)

    def _turning_crystal(self, layout: Layout, t: float) -> tuple[QImage, QRectF]:
        """The A at t, flat (in its own 178 px box), with its drop shadow; and where the
        image sits in that box."""
        facets = axora.facets()
        lx, ly, la = track(t, LEFT)
        rx, ry, ra = track(t, RIGHT)
        bridge_opacity, bridge_y = track(t, BRIDGE)
        moves = {
            "left": facets["left"].moved(lx, ly, la),
            "right": facets["right"].moved(rx, ry, ra),
            "bridge": facets["bridge"].moved(0, bridge_y),
        }
        k = SIZE / axora.VIEWBOX
        bounds = QRectF()
        for name, facet in facets.items():
            if name != "bridge" or bridge_opacity > 0:
                bounds = bounds.united(moves[name].mapRect(facet.box))
        bounds = QRectF(bounds.x() * k, bounds.y() * k, bounds.width() * k, bounds.height() * k)
        sigma = axora.shadow_sigma()
        margin = 3 * sigma + 2
        area = bounds.adjusted(-margin, -margin, margin, margin + axora.SHADOW_Y)
        area = QRectF(math.floor(area.x()), math.floor(area.y()), math.ceil(area.width()) + 1, math.ceil(area.height()) + 1)
        content = new_image(area.width(), area.height(), layout.ratio)
        q = QPainter(content)
        q.setRenderHint(QPainter.RenderHint.Antialiasing)
        q.translate(-area.topLeft())
        q.scale(k, k)
        axora.paint_crystal(q, moves, bridge_opacity)
        q.end()
        if self.quality <= 0:
            return content, area
        image = new_image(area.width(), area.height(), layout.ratio)
        q = QPainter(image)
        q.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        shadow = tinted(blur(content, sigma, self.quality), css(ROOT["shadow"]))  # its shape, blurred, in blue
        draw_blurred(q, QRectF(0, axora.SHADOW_Y, area.width(), area.height()), shadow)
        q.drawImage(QPointF(0, 0), content)
        q.end()
        return image, area

    @staticmethod
    def _word_font(layout: Layout, spacing: float) -> QFont:
        font = QFont(layout.word_font)
        font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, spacing)
        return font

    def _word(self, p: QPainter, layout: Layout, t: float) -> None:
        """.word: AXORA un-blurs (15 px → 0) as its letters close up (25 → 13 px) and it rises."""
        opacity, sigma, rise, spacing = track(t, WORD)
        if opacity <= 0:
            return
        font = self._word_font(layout, spacing)
        left, width = layout.word_x(font)
        p.setOpacity(p.opacity() * opacity)
        if sigma <= 0 or self.quality <= 0:
            p.setFont(font)
            p.setPen(css(ROOT["word"]))
            p.drawText(QPointF(left, layout.word_baseline + rise), s.INTRO_WORD)
        else:
            margin = 3 * sigma + 2
            area = QRectF(left - margin, layout.word_top - margin, width + 2 * margin, layout.word_line + 2 * margin)
            image = new_image(area.width(), area.height(), layout.ratio)
            q = QPainter(image)
            q.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            q.setFont(font)
            q.setPen(css(ROOT["word"]))
            q.drawText(QPointF(left - area.x(), layout.word_baseline - area.y()), s.INTRO_WORD)
            q.end()
            draw_blurred(p, area.translated(0, rise), blur(image, sigma, self.quality))
        p.setOpacity(p.opacity() / opacity)

    def _tagline(self, p: QPainter, layout: Layout, t: float) -> None:
        opacity, rise = track(t, TAG)
        if opacity <= 0:
            return
        p.setOpacity(p.opacity() * opacity)
        p.setFont(layout.tag_font)
        p.setPen(css(ROOT["tag"]))
        p.drawText(QPointF(layout.tag_x, layout.tag_baseline + rise), layout.tag_text)
        p.setOpacity(p.opacity() / opacity)

    def _counter(self, p: QPainter, t: float) -> None:
        """The Counter fades up, rising 15 px (a picture of the real main window beneath)."""
        if self.counter is None:
            return
        opacity, rise = track(t, COUNTER)
        if opacity <= 0:
            return
        p.setOpacity(opacity)
        p.drawPixmap(self.counter_at + QPointF(0, rise), self.counter)
        p.setOpacity(1)


class IntroView(QWidget):
    """Shows the intro: first as a window of its own, then over the main window."""

    def __init__(self, intro: Intro, parent: QWidget | None = None):
        super().__init__(parent)
        self.intro = intro
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)  # every pixel is painted
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(s.INTRO_NAME)
        self.closing = False  # True when the intro closes it (the user can't, while the app loads)

    def paintEvent(self, event: QPaintEvent) -> None:
        start = time.perf_counter()
        p = QPainter(self)
        self.intro.scene.paint(p, self.width(), self.height(), self.intro.t, self.intro.held)
        p.end()
        self.intro.painted(time.perf_counter() - start)

    def closeEvent(self, event: QCloseEvent) -> None:
        if not self.closing:
            event.ignore()  # the window's × while the database opens: it carries on


class Pace:
    """Watches how long frames take to paint. If the PC can't keep 30 frames a second,
    the blur gets simpler, then goes, before frames are dropped."""

    FRAMES = 8
    LIMIT = .028  # seconds to paint a frame, leaving room to put it on screen within 1/30 s

    def __init__(self):
        self.times: deque[float] = deque(maxlen=self.FRAMES)

    def slow(self, seconds: float) -> bool:
        self.times.append(seconds)
        if len(self.times) == self.FRAMES and sum(self.times) / self.FRAMES > self.LIMIT:
            self.times.clear()
            return True
        return False


class Intro(QObject):
    """Plays the intro (the timeline, skipping, holding) and hands over to the main window."""

    finished = Signal()  # the Counter is showing

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        super().__init__()
        self.scene = Scene()
        self.t = 0.0
        self.held = 0.0  # seconds spent holding on the logo while the app loaded
        self.running = False  # moving (start()); before that it shows its first frame
        self.skipped = False
        self.done = False
        self.window: QWidget | None = None  # the main window, once built
        self.alone: IntroView | None = None  # the intro's own window, while there is no main window
        self.overlay: IntroView | None = None  # over the main window
        self.pace = Pace()
        self.has_painted = False
        self._clock = clock
        self._last: float | None = None
        self._ticks_ready = 0
        self.timer = QTimer(self)
        self.timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.timer.setInterval(FRAME_MS)
        self.timer.timeout.connect(self.tick)

    # ------------------------------------------------------------ showing it

    def show_alone(self, title: str, minimum: tuple[int, int]) -> IntroView:
        """Its own window, in the main window's place (maximized), while the database opens."""
        self.alone = IntroView(self)
        self.alone.setWindowTitle(title)
        self.alone.setMinimumSize(*minimum)
        self.alone.showMaximized()
        QApplication.instance().installEventFilter(self)
        return self.alone

    def over(self, window: QWidget) -> None:
        """The main window is built: play on over it (call before showing it). The intro's
        own window closes once the main window is up."""
        self.window = window
        self.overlay = IntroView(self, window)
        self.overlay.setGeometry(window.rect())
        self.overlay.show()
        self.overlay.raise_()
        if not self.alone:
            QApplication.instance().installEventFilter(self)
        self._ticks_ready = 0
        if self.skipped:
            QTimer.singleShot(0, self.finish)

    def start(self) -> None:
        """Start moving (the first frame is already showing)."""
        if self.running or self.done:
            return
        self.running = True
        self._last = None
        self.timer.start()

    @property
    def waiting(self) -> bool:
        """It needs the main window now: holding on the logo, or skipped."""
        return self.window is None and (self.skipped or self.t >= HOLD)

    # ------------------------------------------------------------ time

    def tick(self) -> None:
        now = self._clock()
        step = 0.0 if self._last is None else min(max(now - self._last, 0.0), MAX_STEP)
        self._last = now
        self.advance(step)

    def advance(self, step: float) -> None:
        """Move the intro on by `step` seconds (or hold on the logo)."""
        if self.done:
            return
        if self.window is not None:
            self._ticks_ready += 1
            if self.skipped:
                self.finish()
                return
            if self.alone and self._ticks_ready > 15:  # the main window has been up a moment
                self.alone.closing = True
                self.alone.close()
                self.alone.deleteLater()
                self.alone = None
        t = self.t + step
        ready = self.window is not None and self._ticks_ready >= 3
        if t >= HOLD and not ready:
            self.held += t - max(self.t, HOLD)
            t = HOLD
        elif t >= HOLD and self._picture_needed():
            self._take_picture()
        self.t = min(t, END)
        if self.t >= END:
            self.finish()
            return
        # Once the main window is up, its overlay is the one on screen (the intro's own
        # window is beneath it until it closes, and keeps its last frame).
        view = self.overlay or self.alone
        if view:
            view.update()

    def _picture_needed(self) -> bool:
        counter = self.scene.counter
        page = self.window.centralWidget() if hasattr(self.window, "centralWidget") else self.window
        return counter is None or counter.deviceIndependentSize().toSize() != page.size()

    def _take_picture(self) -> None:
        """A picture of the main window for the Counter to fade up (taken while the logo
        stands still, so the moment it takes isn't seen)."""
        page = self.window.centralWidget() if hasattr(self.window, "centralWidget") else self.window
        self.scene.counter = page.grab()
        self.scene.counter_at = QPointF(page.mapTo(self.window, page.rect().topLeft()))

    def painted(self, seconds: float) -> None:
        self.has_painted = True
        if self.running and self.pace.slow(seconds) and self.scene.quality > 0:
            self.scene.quality -= 1
            log.info("The intro is slow on this PC (%.0f ms a frame): simpler blur (%d)", seconds * 1000, self.scene.quality)

    # ------------------------------------------------------------ skipping and the end

    def skip(self) -> None:
        """A click or a key: straight to the Counter (as soon as it is built)."""
        if self.done:
            return
        self.skipped = True
        if self.window is not None:
            self.finish()

    def finish(self) -> None:
        """The Counter is showing: the intro goes."""
        if self.done:
            return
        self.done = True
        self.timer.stop()
        QApplication.instance().removeEventFilter(self)
        for view in (self.overlay, self.alone):
            if view:
                view.closing = True
                view.hide()
                view.deleteLater()
        self.overlay = self.alone = None
        self.scene.counter = None
        if self.window is not None:
            self.window.activateWindow()
        self.finished.emit()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        kind = event.type()
        if kind == QEvent.Type.Resize and watched is self.window and self.overlay:
            self.overlay.setGeometry(self.window.rect())
            return False
        if kind == QEvent.Type.KeyPress and event.key() in MODIFIER_KEYS:
            return True  # Ctrl, Shift or Alt on its own (Alt+Tab to another program) does not skip
        if kind in (QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress):
            self.skip()
            return True
        if kind == QEvent.Type.ShortcutOverride:
            event.accept()  # no shortcut (Ctrl+1 …) acts behind the intro
            return True
        if kind in (QEvent.Type.KeyRelease, QEvent.Type.MouseButtonRelease, QEvent.Type.MouseButtonDblClick,
                    QEvent.Type.Wheel):
            return True
        return False
