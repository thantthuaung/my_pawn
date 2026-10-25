# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The Axora brand, drawn with QPainter: its colours, the crystal A and a quick blur.
The start-up intro (intro.py) and About use it.

Every number comes from design/axora/axora-intro.html. ROOT is its :root (the page's
colours), THEME its canvas and crystal colours. The crystal A is three groups of
three paths (left wing, right wing, bridge) in a 200 × 200 box, drawn 178 px wide.
Each gradient runs across its own path's bounding box (SVG's objectBoundingBox,
Qt's ObjectMode)."""
from __future__ import annotations

import re
from collections.abc import Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QGradient, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QTransform


def css(color: str) -> QColor:
    """A CSS colour: #RRGGBB, or #RRGGBBAA with the alpha last (Qt reads #AARRGGBB)."""
    value = color.lstrip("#")
    r, g, b = (int(value[i:i + 2], 16) for i in (0, 2, 4))
    return QColor(r, g, b, int(value[6:8], 16) if len(value) == 8 else 255)


def rgba(r: float, g: float, b: float, a: float) -> QColor:
    """CSS rgba(): channels 0–255 (rounded), alpha 0–1."""
    return QColor(round(r), round(g), round(b), round(max(0.0, min(1.0, a)) * 255))


# The page's colours (:root).
ROOT = {
    "page": "#0B1220", "stage": "#0B1220", "ink": "#F3F6FB",
    "neb1": "#24365E66", "neb2": "#1B4AA82e", "floor": "#9DB6F026", "floorline": "#9DB6F024",
    "corner": "#6F7C93", "dot": "#9DB6F0", "dotglow": "#9DB6F0",
    "word": "#F3F6FB", "tag": "#8A97AE",
    "flash": "#9DB6F05c", "beam": "#E3ECFB", "beamglow": "#9DB6F066",
    "shadow": "#1B4AA838",
}

# Every colour the canvas and the crystal use (Navy).
THEME: dict = {
    "trail": lambda a: rgba(157, 182, 240, a * .35),
    "dot": lambda z, a: rgba(185 + z * 45, 200 + z * 40, 255, a),  # silver-blue
    "orbit": lambda a: rgba(157, 182, 240, a * .13),
    "dust": lambda a: rgba(200, 215, 250, a),
    "crystal": {
        "g1": ["#2B3F6B", "#B9CBEB", "#F4F8FF", "#5D7BB8"],
        "g2": ["#DCE6F8", "#7D97CC", "#24365E", "#B8C9EE"],
        "g3": ["#9DB6F0", "#E8EFFC", "#4A67A5"],
        "L2": {"fill": "#ffffff25", "stroke": "#E3ECFB90"}, "L3": {"fill": "#9DB6F01a", "stroke": "#DCE6F855"},
        "R1": {"stroke": "#C9D6F070"}, "R2": {"fill": "#EEF3FD55"}, "R3": {"fill": "#B8C9EE40"},
        "B1": {"stroke": "#E8EFFC90"}, "B2": {"fill": "#ffffff35"}, "B3": {"fill": "#24365E30"},
    },
}

# The crystal A: a 200 × 200 box (the SVG's viewBox), drawn SIZE px wide.
VIEWBOX = 200
SIZE = 178
# <linearGradient> x1 y1 x2 y2 (across the path's bounding box) and its stop offsets.
GRADIENTS = {
    "g1": ((0, 1, 1, 0), (0, .45, .68, 1)),
    "g2": ((0, 0, 1, 1), (0, .35, .7, 1)),
    "g3": ((0, 0, 1, 0), (0, .5, 1)),
}
# The three facets, painted in this order; each path: id, d, gradient fill, stroke width.
FACETS: dict[str, tuple[tuple[str, str, str | None, float], ...]] = {
    "left": (
        ("L1", "M25 163L84 35Q91 19 106 24L120 35L60 169Z", "g1", 0),
        ("L2", "M25 163L84 35Q91 19 106 24L98 38L43 161Z", None, .65),
        ("L3", "M43 161L98 38L120 35L60 169Z", None, .6),
    ),
    "right": (
        ("R1", "M106 24L175 156L151 170L94 53Z", "g2", .7),
        ("R2", "M106 24L175 156L162 151L101 35Z", None, 1),
        ("R3", "M162 151L175 156L151 170L140 157Z", None, 1),
    ),
    "bridge": (
        ("B1", "M67 121L132 99L145 124L57 146Z", "g3", .7),
        ("B2", "M67 121L132 99L137 108L63 133Z", None, 1),
        ("B3", "M63 133L137 108L145 124L57 146Z", None, 1),
    ),
}
# The A's drop shadow (filter: drop-shadow(0 18px 24px var(--shadow))): down 18 px, blurred.
SHADOW_Y, SHADOW_BLUR = 18, 24


def _path(d: str) -> QPainterPath:
    """An SVG path with absolute M, L, Q and Z, as in FACETS."""
    path = QPainterPath()
    tokens = re.findall(r"[MLQZ]|-?\d*\.?\d+", d)
    numbers: list[float] = []
    command = ""
    for token in [*tokens, "M"]:
        if token in "MLQZ":
            if command == "M":
                path.moveTo(*numbers)
            elif command == "L":
                path.lineTo(*numbers)
            elif command == "Q":
                path.quadTo(*numbers)
            elif command == "Z":
                path.closeSubpath()
            command, numbers = token, []
        else:
            numbers.append(float(token))
    return path


class Facet:
    """One of the three groups of paths, with its fills and strokes ready to paint."""

    def __init__(self, name: str):
        crystal = THEME["crystal"]
        self.name = name
        self.parts: list[tuple[QPainterPath, QBrush, QPen | None]] = []
        for path_id, d, gradient, stroke_width in FACETS[name]:
            path = _path(d)
            spec = crystal.get(path_id, {})
            if gradient:
                (x1, y1, x2, y2), offsets = GRADIENTS[gradient]
                fill = QLinearGradient(x1, y1, x2, y2)
                fill.setCoordinateMode(QGradient.CoordinateMode.ObjectMode)
                for offset, color in zip(offsets, crystal[gradient]):
                    fill.setColorAt(offset, css(color))
                brush = QBrush(fill)
            else:
                brush = QBrush(css(spec["fill"])) if "fill" in spec else QBrush(Qt.BrushStyle.NoBrush)
            pen = None
            if "stroke" in spec:
                pen = QPen(css(spec["stroke"]), stroke_width)
                pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)  # SVG's defaults: miter (limit 4), butt ends
                pen.setMiterLimit(4)
                pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            self.parts.append((path, brush, pen))
        box = QRectF()
        for path, _, _ in self.parts:
            box = box.united(path.boundingRect())
        self.box = box
        self.centre = box.center()  # it turns and moves about its own centre (transform-box: fill-box)

    def moved(self, dx: float = 0, dy: float = 0, angle: float = 0) -> QTransform:
        """CSS translate(dx, dy) rotate(angle) about the facet's centre, in the box's units."""
        c = self.centre
        return QTransform().translate(c.x(), c.y()).translate(dx, dy).rotate(angle).translate(-c.x(), -c.y())

    def paint(self, painter: QPainter) -> None:
        painter.setPen(Qt.PenStyle.NoPen)
        for path, brush, pen in self.parts:
            painter.setBrush(brush)
            painter.setPen(pen if pen else Qt.PenStyle.NoPen)
            painter.drawPath(path)


_facets: dict[str, Facet] = {}


def facets() -> dict[str, Facet]:
    if not _facets:
        _facets.update((name, Facet(name)) for name in FACETS)
    return _facets


def paint_crystal(painter: QPainter, moves: dict[str, QTransform] | None = None, bridge_opacity: float = 1.0) -> None:
    """The A in its 200 × 200 box (the painter already scaled to it), each facet moved by
    `moves`. The bridge fades in as a group (its paths overlap), so a faded bridge is
    painted on its own layer first."""
    moves = moves or {}
    base = painter.transform()
    for name, facet in facets().items():
        if bridge_opacity <= 0 and name == "bridge":
            continue
        painter.setTransform(moves.get(name, QTransform()) * base)
        if name == "bridge" and bridge_opacity < 1:
            layer_paint(painter, facet.paint, bridge_opacity)
        else:
            facet.paint(painter)
    painter.setTransform(base)


def layer_paint(painter: QPainter, paint: Callable[[QPainter], None], opacity: float) -> None:
    """Paint on a layer of the painter's size, then lay it down at `opacity` (CSS group opacity)."""
    device = painter.device()
    ratio = device.devicePixelRatioF()
    layer = QImage(device.width(), device.height(), QImage.Format.Format_ARGB32_Premultiplied)
    layer.setDevicePixelRatio(ratio)
    layer.fill(Qt.GlobalColor.transparent)
    p = QPainter(layer)
    p.setRenderHints(painter.renderHints())
    p.setTransform(painter.transform())
    paint(p)
    p.end()
    transform = painter.transform()
    painter.resetTransform()
    painter.setOpacity(painter.opacity() * opacity)
    painter.drawImage(QPointF(0, 0), layer)
    painter.setOpacity(painter.opacity() / opacity)
    painter.setTransform(transform)


def new_image(width: float, height: float, ratio: float) -> QImage:
    """A transparent image of `width` × `height` px (logical) at the screen's pixel ratio."""
    image = QImage(max(1, round(width * ratio)), max(1, round(height * ratio)), QImage.Format.Format_ARGB32_Premultiplied)
    image.setDevicePixelRatio(ratio)
    image.fill(Qt.GlobalColor.transparent)
    return image


# ------------------------------------------------------------------ blur

# How far the blur spreads, in the small image's pixels: its own pass (quality 2), and
# what shrinking it and scaling it back up adds. Measured against CSS blur() on a sharp
# edge: within about 10% at every size (tests/test_intro.py checks it).
_SPREAD = {2: 1.18, 1: 0.62}


def blur(image: QImage, sigma: float, quality: int = 2) -> QImage:
    """`image` blurred like CSS blur(sigma) (sigma in the image's logical px). The result
    is small; draw it over the original's rectangle and it is scaled back up (smooth).

    Quality 2 shrinks it and blurs the small one a little more (smooth); quality 1 only
    shrinks it (quicker, a little blocky); quality 0 does not blur at all, for a PC too
    slow to keep the intro smooth."""
    sigma *= image.devicePixelRatio()
    if quality <= 0 or sigma < 0.3:
        return image
    spread = _SPREAD[min(quality, 2)]
    factor = sigma / spread
    if factor < 1:
        # Too little to shrink: mix the sharp image with a slightly soft one (half size and back).
        soft = image.scaled(
            image.width() // 2 or 1, image.height() // 2 or 1, Qt.AspectRatioMode.IgnoreAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        ).scaled(image.size(), Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)
        return _mix(image, soft, factor)
    small = image.scaled(
        max(1, round(image.width() / factor)), max(1, round(image.height() / factor)),
        Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation,
    )
    # Its own pixels from here on (scaled() kept the screen's ratio): the pass below moves
    # copies by one of them, and draw_blurred() stretches it over the original's rectangle.
    small.setDevicePixelRatio(1)
    if quality >= 2:
        small = _binomial(small)
    return small


def _scaled_by(image: QImage, amount: float) -> QImage:
    """`image` × amount, exactly (Source mode; Plus with an opacity would clip first)."""
    out = QImage(image.size(), QImage.Format.Format_ARGB32_Premultiplied)
    out.setDevicePixelRatio(image.devicePixelRatio())  # drawn pixel for pixel, at any screen scale
    out.fill(Qt.GlobalColor.transparent)
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Source)
    p.setOpacity(amount)
    p.drawImage(0, 0, image)
    p.end()
    return out


def _sum(first: QImage, second: QImage, shift: QPointF = QPointF(0, 0)) -> QImage:
    """first + second (moved by `shift`); each half or less, so nothing clips."""
    out = QImage(first)
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    p.drawImage(shift, second)
    p.end()
    return out


def _binomial(image: QImage) -> QImage:
    """A Gaussian of sigma 1 px: the weights 1 4 6 4 1 (out of 16), across then down, made
    of four averages of neighbours each way (moving one way, then back, so it stays put)."""
    ratio = image.devicePixelRatio()
    for step in (QPointF(1, 0), QPointF(-1, 0), QPointF(1, 0), QPointF(-1, 0),
                 QPointF(0, 1), QPointF(0, -1), QPointF(0, 1), QPointF(0, -1)):
        half = _scaled_by(image, .5)
        image = _sum(half, half, step)
    image.setDevicePixelRatio(ratio)
    return image


def _mix(sharp: QImage, soft: QImage, amount: float) -> QImage:
    out = _sum(_scaled_by(sharp, 1 - amount), _scaled_by(soft, amount))
    out.setDevicePixelRatio(sharp.devicePixelRatio())
    return out


def draw_blurred(painter: QPainter, target: QRectF, small: QImage) -> None:
    """Draw what blur() made over `target` (the original image's rectangle), scaled up smoothly."""
    painter.drawImage(target, small, QRectF(small.rect()))


def tinted(image: QImage, color: QColor) -> QImage:
    """`image`'s shape (its alpha) in `color`: the start of a shadow or a glow."""
    out = QImage(image)
    p = QPainter(out)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    p.fillRect(out.rect(), color)
    p.end()
    return out


# ------------------------------------------------------------------ the A on its own

def crystal_image(size: float, ratio: float, shadow: bool = True) -> QImage:
    """The finished A, `size` px wide (178 in the intro), with its drop shadow, on a
    transparent image with room for the shadow. Returns the image; the A's own box
    starts at margin() px from its left and top."""
    k = size / SIZE
    margin = crystal_margin(size)
    image = new_image(size + 2 * margin, size + 2 * margin + SHADOW_Y * k, ratio)
    content = new_image(size + 2 * margin, size + 2 * margin + SHADOW_Y * k, ratio)
    p = QPainter(content)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.translate(margin, margin)
    p.scale(size / VIEWBOX, size / VIEWBOX)
    paint_crystal(p)
    p.end()
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    if shadow:
        drop = tinted(blur(content, shadow_sigma(k)), css(ROOT["shadow"]))
        draw_blurred(p, QRectF(0, SHADOW_Y * k, content.width() / ratio, content.height() / ratio), drop)
    p.drawImage(QPointF(0, 0), content)
    p.end()
    return image


def shadow_sigma(k: float = 1.0) -> float:
    """The drop shadow's blur as a standard deviation (CSS drop-shadow's third length)."""
    return SHADOW_BLUR * k


def crystal_margin(size: float) -> float:
    return 3 * shadow_sigma(size / SIZE) + 2
