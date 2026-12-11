# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Small building blocks shared by the screens: inputs, chips, cards, rows."""
from __future__ import annotations

import math
import re
from collections.abc import Callable, Sequence

from PySide6 import QtGui
from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QRegularExpression, QSize, Qt, QTimer, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QFontMetricsF,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPaintEvent,
    QPalette,
    QPen,
    QRegularExpressionValidator,
    QResizeEvent,
    QTextLayout,
)
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from pawnshop.ui import drawing, icons

# Colours that are drawn in code (icons); everything else is in theme.qss.
ACCENT = "#16233F"
TEXT = "#141821"
TEXT_2 = "#3B4453"
SECONDARY = "#566070"
WHITE = "#FFFFFF"
TONES = {  # notice and chip colours: kind -> text colour
    "info": "#1B4AA8",
    "warning": "#7A3A05",
    "success": "#145A3A",
    "danger": "#912018",
    "neutral": TEXT_2,
    "add": "#0B5F5A",  # Add money (spec 3.14)
}


def set_prop(widget: QWidget, name: str, value: object) -> None:
    """Change a property used by theme.qss and redraw the widget with it."""
    widget.setProperty(name, value)
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def tabular(widget: QWidget, spacing: float = 100) -> QWidget:
    """Digits all the same width, so amounts line up. `spacing` < 100 sets letters closer."""
    font = widget.font()
    font.setFeature(QFont.Tag("tnum"), 1)
    if spacing != 100:
        font.setLetterSpacing(QFont.SpacingType.PercentageSpacing, spacing)
    widget.setFont(font)
    return widget


BURMESE_LETTERS = re.compile("[\u1000-\u109f\ua9e0-\ua9ff\uaa60-\uaa7f]")
_letters: dict[tuple[str, str], tuple[float, float, float]] = {}


def letters(text: str, font: QFont) -> tuple[float, float, float]:
    """One line of `text` in `font`: (the line's height as Qt lays it out, and where its letters
    reach above and below the baseline: negative up). With Burmese Qt's line is Noto Sans
    Myanmar's, 35 px for 16 px letters, as its marks can reach far above and below; the letters
    of a text take about 24 of it, a little more than an English line (20)."""
    key = (text, font.key())
    if key not in _letters:
        layout = QTextLayout(text, font)
        layout.beginLayout()
        line = layout.createLine()
        layout.endLayout()
        path = QPainterPath()
        path.addText(QPointF(0, 0), font, text)
        ink = path.boundingRect()
        if len(_letters) > 2000:
            _letters.clear()
        _letters[key] = (line.height(), ink.top(), ink.bottom())
    return _letters[key]


class Label(QLabel):
    """A label as tall as its letters (11 Dec 2026). Qt gives a label with Burmese the height of
    a whole Noto Sans Myanmar line and centres that line in it, about 15 px more than an English
    label: with the shop's Burmese words every title, caption and chip grew, and the Counter and
    Night entry no longer fitted at 1366 × 690. One line of plain Burmese is drawn here instead,
    with its letters (not Qt's line) centred, at the top or at the bottom as the label is aligned,
    in a label as tall as they are and never shorter than an English one. Every mark shows
    (tests/helpers.cut_off checks it); anything else is drawn by Qt as before."""

    EDGE = 1  # px in all, above and below the letters, for their smoothed edges

    def draws_letters(self) -> bool:
        text = self.text()
        return bool(BURMESE_LETTERS.search(text)) and not (
            self.wordWrap() or "\n" in text or not self.pixmap().isNull()
            or self.textFormat() == Qt.TextFormat.RichText or QtGui.Qt.mightBeRichText(text)
            or self.textInteractionFlags() & ~Qt.TextInteractionFlag.LinksAccessibleByMouse
        )

    def letters_height(self) -> int:
        """What the letters need: their own height, all of the label's (its padding too, as a
        chip's: air around English letters, room for Burmese ones), never less than English."""
        _, top, bottom = letters(self.text(), self.font())
        around = self.rect().height() - self.contentsRect().height() + 2 * self.margin()
        return max(math.ceil(bottom - top + self.EDGE), self.fontMetrics().height() + around)

    def sizeHint(self) -> QSize:
        return self._for_letters(super().sizeHint())

    def minimumSizeHint(self) -> QSize:
        return self._for_letters(super().minimumSizeHint())

    def heightForWidth(self, width: int) -> int:
        return self.letters_height() if self.draws_letters() else super().heightForWidth(width)

    def _for_letters(self, size: QSize) -> QSize:
        return QSize(size.width(), self.letters_height()) if self.draws_letters() else size

    def paintEvent(self, event: QPaintEvent) -> None:
        if not self.draws_letters():
            super().paintEvent(event)
            return
        text, font = self.text(), self.font()
        _, top, bottom = letters(text, font)
        margin = self.margin()
        box = QRectF(self.contentsRect()).adjusted(margin, margin, -margin, -margin)
        align = self.alignment()
        if align & Qt.AlignmentFlag.AlignTop:
            baseline = box.top() + self.EDGE / 2 - top
        elif align & Qt.AlignmentFlag.AlignBottom:
            baseline = box.bottom() - self.EDGE / 2 - bottom
        else:
            baseline = box.center().y() - (top + bottom) / 2
        # Up and down they may use the padding too, rather than be cut (a chip's: air in English).
        whole = QRectF(self.rect())
        baseline = min(max(baseline, whole.top() + self.EDGE / 2 - top), whole.bottom() - self.EDGE / 2 - bottom)
        width = QFontMetricsF(font).horizontalAdvance(text)
        if align & Qt.AlignmentFlag.AlignRight:
            x = box.right() - width
        elif align & Qt.AlignmentFlag.AlignHCenter:
            x = box.center().x() - width / 2
        else:
            x = box.left()
        painter = QPainter(self)
        self.drawFrame(painter)
        painter.setFont(font)
        group = QPalette.ColorGroup.Active if self.isEnabled() else QPalette.ColorGroup.Disabled
        painter.setPen(self.palette().color(group, self.foregroundRole()))
        painter.drawText(QPointF(x, baseline), text)


class OneLine(Label):
    """One line of text, cut with "…" after a whole letter (a whole Burmese syllable) to fit its
    width, the whole of it on hover: a payment's note on a receipt card (11 Dec 2026)."""

    def __init__(self, text: str, role: str | None = None):
        super().__init__(text)
        self.full = text
        if role:
            self.setProperty("role", role)
        self.setToolTip(text)
        policy = self.sizePolicy()
        policy.setHorizontalPolicy(QSizePolicy.Policy.Ignored)  # as wide as it is given: never wider
        self.setSizePolicy(policy)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        from pawnshop.ui.fast_table import elided  # (fast_table is made from these widgets)

        self.setText(elided(self.full, self.fontMetrics(), max(0, self.contentsRect().width())))


def label(text: str = "", role: str | None = None, wrap: bool = False) -> QLabel:
    widget = Label(text)
    if role:
        widget.setProperty("role", role)
    widget.setWordWrap(wrap)
    return widget


def rich(text: str, role: str | None = None, wrap: bool = True) -> QLabel:
    """A label with <b>bold</b> parts."""
    widget = label(text, role, wrap)
    widget.setTextFormat(Qt.TextFormat.RichText)
    return widget


def message(text: str = "", kind: str = "info") -> QLabel:
    """A full-width coloured note: info, warning, success or danger."""
    widget = QLabel(text)
    widget.setProperty("message", kind)
    widget.setWordWrap(True)
    return widget


def set_message(widget: QLabel, text: str, kind: str) -> None:
    widget.setText(text)
    set_prop(widget, "message", kind)
    widget.setVisible(bool(text))


def button(text: str, kind: str | None = None, icon: str | None = None, icon_size: int = 18) -> QPushButton:
    # Qt puts the icon right against the text; the space gives the mockup's gap.
    widget = QPushButton(f" {text}" if icon else text)
    if kind:
        widget.setProperty("kind", kind)
    if icon:
        color = WHITE if kind == "primary" else TEXT
        widget.setIcon(icons.icon(icon, color, icon_size))
        widget.setIconSize(QSize(icon_size, icon_size))
    widget.setCursor(Qt.CursorShape.PointingHandCursor)
    return widget


def password_box() -> QLineEdit:
    """A box whose letters show as dots."""
    box = QLineEdit()
    box.setEchoMode(QLineEdit.EchoMode.Password)
    box.setProperty("variant", "password")
    return box


def tab_after(anchor: QWidget, widgets: Sequence[QWidget]) -> None:
    """Put `widgets` in the Tab order right after `anchor`. Widgets made later
    (search results, receipt cards) would otherwise come last, after everything."""
    previous = anchor
    for widget in widgets:
        QWidget.setTabOrder(previous, widget)
        previous = widget


def keyboard_links(widget: QLabel) -> None:
    """Links in a label can be reached with Tab and followed with Enter."""
    widget.setTextInteractionFlags(
        Qt.TextInteractionFlag.LinksAccessibleByMouse | Qt.TextInteractionFlag.LinksAccessibleByKeyboard
    )


def field(caption: str, widget: QWidget) -> QVBoxLayout:
    """A caption with its input right under it."""
    layout = QVBoxLayout()
    layout.setSpacing(6)
    layout.addWidget(label(caption, "fieldLabel"))
    layout.addWidget(widget)
    return layout


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())


def scroll_area(content: QWidget, horizontal: bool = False) -> QScrollArea:
    area = QScrollArea()
    area.setWidget(content)
    area.setWidgetResizable(True)
    area.setFrameShape(QFrame.Shape.NoFrame)
    area.setFocusPolicy(Qt.FocusPolicy.NoFocus)  # no empty Tab stop; it scrolls to whatever has focus
    content.setObjectName("scrollContent")
    if horizontal:
        area.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    else:
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    return area


class FitScrollArea(QScrollArea):
    """Gives its content all the height there is, and scrolls only when even the
    content's minimum height does not fit (a plain QScrollArea scrolls as soon
    as the preferred height does not fit).

    `squeeze=False` (whole pages): never less than the content's full height at
    this width. A plain QScrollArea can squash a page whose text wraps, because
    Qt works out its minimum height without the wrapping."""

    def __init__(self, content: QWidget, squeeze: bool = True):
        super().__init__()
        self.squeeze = squeeze
        self.setWidget(content)
        self.setWidgetResizable(False)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        content.setObjectName("scrollContent")
        content.installEventFilter(self)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.widget() and event.type() == QEvent.Type.LayoutRequest:
            self._fit()
        return super().eventFilter(watched, event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._fit()

    def _fit(self) -> None:
        content, width = self.widget(), self.viewport().width()
        layout = content.layout()
        wraps = layout is not None and layout.hasHeightForWidth()
        if self.squeeze:
            needed = content.minimumSizeHint().height()
            if wraps:
                needed = max(needed, layout.minimumHeightForWidth(width))  # text that wraps needs more
        else:
            needed = content.sizeHint().height()
            if wraps:
                needed = max(needed, layout.heightForWidth(width))
        content.resize(width, max(self.viewport().height(), needed))


def page_scroll(content: QWidget) -> FitScrollArea:
    """The scroll area for a whole screen (Night entry, Reports, Admin)."""
    return FitScrollArea(content, squeeze=False)


class Batches(QObject):
    """A long list of cards, made a batch at a time (the Counter's receipts and search
    results, the Boss screen, Lost receipts, Admin's Forfeit items, Reports' 1-year
    lists): the first BATCH at once, then the next whenever the cards made so far end
    less than a screen below what is in view, or Tab reaches the last one. A widget
    for each of 300 cards took seconds; a batch takes a few hundredths.

    `make(item)` makes an item's card and `place(card, index)` puts it in the layout."""

    BATCH = 30
    added = Signal()  # more cards were made (e.g. for the Tab order)

    def __init__(
        self,
        area: QScrollArea,
        make: Callable[[object], QWidget],
        place: Callable[[QWidget, int], None],
        horizontal: bool = False,
        batch: int = BATCH,
    ):
        super().__init__(area)
        self.area, self.make, self.place, self.horizontal, self.batch = area, make, place, horizontal, batch
        self.items: list[object] = []
        self.widgets: list[QWidget] = []
        self._checking = False
        bar = area.horizontalScrollBar() if horizontal else area.verticalScrollBar()
        bar.valueChanged.connect(self._check)
        bar.rangeChanged.connect(self._check)
        app = QApplication.instance()
        if app is not None:
            app.focusChanged.connect(self._focus_changed)

    def reset(self, items: Sequence[object]) -> None:
        """A new list: its first batch now (the old cards are already gone)."""
        self.items, self.widgets = list(items), []
        self.add_batch()

    def left(self) -> int:
        """Items without a card yet."""
        return len(self.items) - len(self.widgets)

    def add_batch(self) -> None:
        start = len(self.widgets)
        for index in range(start, min(start + self.batch, len(self.items))):
            widget = self.make(self.items[index])
            self.widgets.append(widget)
            self.place(widget, index)
        if len(self.widgets) > start:
            self.added.emit()

    def everything(self) -> None:
        while self.left():
            self.add_batch()

    def _check(self, *_: object) -> None:
        """Scrolled, or laid out again: look once the layout has settled."""
        if self.left() and not self._checking:
            self._checking = True
            QTimer.singleShot(0, self._check_now)

    def _check_now(self) -> None:
        self._checking = False
        if not self.left() or not self.widgets or not self.area.isVisible():
            return
        last, viewport = self.widgets[-1], self.area.viewport()
        if last.height() <= 1 or not last.isVisible():  # not laid out yet: another check follows
            return
        end = last.mapTo(viewport, QPoint(last.width(), last.height()))
        to_go = end.x() - viewport.width() if self.horizontal else end.y() - viewport.height()
        if to_go < (viewport.width() if self.horizontal else viewport.height()):
            self.add_batch()

    def _focus_changed(self, _old: QWidget | None, now: QWidget | None) -> None:
        if now is not None and self.widgets and self.left():
            last = self.widgets[-1]
            if now is last or last.isAncestorOf(now):
                self.add_batch()


class FlowLayout(QLayout):
    """Puts widgets in a row and wraps them onto the next row when they don't fit."""

    def __init__(self, spacing: int = 8):
        super().__init__()
        self._items: list[QLayoutItem] = []
        self.setContentsMargins(0, 0, 0, 0)
        self.setSpacing(spacing)

    def addItem(self, item: QLayoutItem) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._place(QRect(0, 0, width, 0), move=False)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._place(rect, move=True)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        return size

    def _place(self, rect: QRect, move: bool) -> int:
        x, y, row_height = rect.x(), rect.y(), 0
        for item in self._items:
            hint = item.sizeHint()
            if x + hint.width() > rect.right() + 1 and row_height:
                x, y, row_height = rect.x(), y + row_height + self.spacing(), 0
            if move:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + self.spacing()
            row_height = max(row_height, hint.height())
        return y + row_height - rect.y()


class Card(QFrame):
    """White card with a border, 16px corners and 24px padding."""

    def __init__(self, title: str | None = None, subtitle: str | None = None, object_name: str = "card"):
        super().__init__()
        self.setObjectName(object_name)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(24, 24, 24, 24)
        self.body.setSpacing(14)
        if title:
            heading = QVBoxLayout()
            heading.setSpacing(4)
            self.title = label(title, "h2")
            heading.addWidget(self.title)
            if subtitle:
                self.subtitle = label(subtitle, "secondary", wrap=True)
                heading.addWidget(self.subtitle)
            self.body.addLayout(heading)


class Chip(Label):
    """Small coloured status label, e.g. Active or Rounded up 200.

    theme.qss sets the text; the pill is drawn here, because Qt draws square
    corners when the stylesheet radius is more than half the height, and the
    height depends on the font."""

    BACKGROUNDS = {
        "active": "#E3ECFB", "info": "#E3ECFB", "done": "#ECEEF1", "neutral": "#ECEEF1",
        "warning": "#FDF1E3", "partial": "#FDF1E3", "sample": "#FDF1E3", "renew": "#EDE7F8",
        "success": "#EAF5EF", "danger": "#FEF3F2", "add": "#E1F3F1",
        "tabBadge": "#7A3A05", "tabBadgeOn": "#FFFFFF",  # Lost receipts' count, on its tab and on the chosen tab
    }
    BORDERS = {"sample": "#F0C99A"}

    def __init__(self, text: str = "", kind: str = "neutral", size: str | None = None):
        super().__init__(text)
        self.setProperty("chip", kind)
        if size:
            self.setProperty("variant", size)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    def set(self, text: str, kind: str) -> None:
        self.setText(text)
        set_prop(self, "chip", kind)
        self.setVisible(bool(text))

    @drawing.safely()
    def paintEvent(self, event: QPaintEvent) -> None:
        kind = self.property("chip")
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        border = self.BORDERS.get(kind)
        painter.setPen(QPen(QColor(border), 1) if border else Qt.PenStyle.NoPen)
        painter.setBrush(QColor(self.BACKGROUNDS.get(kind, self.BACKGROUNDS["neutral"])))
        box = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.drawRoundedRect(box, box.height() / 2, box.height() / 2)
        painter.end()
        super().paintEvent(event)


class Notice(QFrame):
    """A coloured box with an icon, a bold first line and an optional second line."""

    ICONS = {"info": "alert", "warning": "alert", "danger": "alert", "neutral": "alert", "success": "check"}

    def __init__(self, kind: str = "warning", icon: str | None = None, size: str = "normal"):
        super().__init__()
        self.setObjectName("notice")
        self.setProperty("variant", size)
        self._icon_name = icon
        self._icon_size = 24 if size == "large" else 22
        layout = QHBoxLayout(self)
        margin = {"large": (24, 24), "small": (14, 14)}.get(size, (16, 14))
        layout.setContentsMargins(margin[0], margin[1], margin[0], margin[1])
        layout.setSpacing(14 if size == "large" else 12)
        self.icon = QLabel()
        self.icon.setFixedSize(self._icon_size, self._icon_size + 2)
        self.icon.setAlignment(Qt.AlignmentFlag.AlignBottom)
        layout.addWidget(self.icon, 0, Qt.AlignmentFlag.AlignTop)
        texts = QVBoxLayout()
        texts.setSpacing(4 if size == "large" else 2)
        self.title = label("", "noticeTitle", wrap=True)
        self.body = label("", "noticeBody", wrap=True)
        texts.addWidget(self.title)
        texts.addWidget(self.body)
        layout.addLayout(texts, 1)
        for widget in (self.title, self.body):
            widget.setProperty("variant", size)
        self.set("", kind)

    def set(self, title: str, kind: str | None = None, body: str = "") -> None:
        kind = kind or self.property("kind")
        for widget in (self, self.title, self.body):
            set_prop(widget, "kind", kind)
        name = self._icon_name or self.ICONS[kind]
        color = TEXT_2 if kind == "neutral" else TONES[kind]
        self.icon.setPixmap(icons.pixmap(name, color, self._icon_size))
        self.title.setText(title)
        self.body.setText(body)
        self.body.setVisible(bool(body))
        self.setVisible(bool(title))

    def text(self) -> str:
        return " ".join(part for part in (self.title.text(), self.body.text()) if part)


class MoneyInput(QLineEdit):
    """Kyat amount input that adds the thousands commas while you type."""

    value_changed = Signal()

    MAX_DIGITS = 12

    def __init__(self):
        super().__init__()
        self.setValidator(QRegularExpressionValidator(QRegularExpression(r"[0-9,]*")))
        self.setPlaceholderText("0")
        tabular(self)
        self.textEdited.connect(self._reformat)

    def _reformat(self, text: str) -> None:
        digits_before = sum(c.isdigit() for c in text[: self.cursorPosition()])
        raw = "".join(c for c in text if c.isdigit())[: self.MAX_DIGITS]
        digits = raw.lstrip("0") or ("0" if raw else "")
        digits_before = max(0, digits_before - (len(raw) - len(digits)))
        formatted = f"{int(digits):,}" if digits else ""
        position = seen = 0
        while position < len(formatted) and seen < digits_before:
            if formatted[position].isdigit():
                seen += 1
            position += 1
        self.setText(formatted)
        self.setCursorPosition(position)
        self.value_changed.emit()

    def value(self) -> int | None:
        digits = "".join(c for c in self.text() if c.isdigit())
        return int(digits) if digits else None

    def set_value(self, value: int | None) -> None:
        self.setText("" if value is None else f"{value:,}")
        self.value_changed.emit()


class SuffixField(QWidget):
    """An input with a grey unit box on its right, e.g. [ 455,000 | Ks ].

    A plain widget, not a QFrame: a QFrame keeps the inside it worked out for its
    first border, so it would not follow the thicker focus border."""

    BORDER, CHANGED_BORDER, FOCUS_BORDER = 1, 2, 3

    def __init__(self, line_edit: QLineEdit, suffix: str | QWidget):
        """`suffix`: the unit text, or a widget such as the date box's calendar button."""
        super().__init__()
        self.setObjectName("suffixField")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)  # 52px, never stretched
        self.input = line_edit
        line_edit.setProperty("bare", True)
        self.layout_ = QHBoxLayout(self)
        self.layout_.setSpacing(0)
        self.layout_.addWidget(line_edit, 1)
        if isinstance(suffix, str):
            self.suffix = label(suffix, "suffix")
            self.suffix.setAlignment(Qt.AlignmentFlag.AlignCenter)
        else:
            self.suffix = suffix
            suffix.setProperty("role", "suffix")
        self.layout_.addWidget(self.suffix)
        line_edit.installEventFilter(self)
        self._changed = False
        self._focused(False)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if watched is self.input and event.type() in (QEvent.Type.FocusIn, QEvent.Type.FocusOut):
            self._focused(event.type() == QEvent.Type.FocusIn)
        return super().eventFilter(watched, event)

    def set_changed(self, changed: bool) -> None:
        """Admin: a 2px dark border on a box whose value was changed."""
        if changed != self._changed:
            self._changed = changed
            self._focused(self.input.hasFocus())

    def _focused(self, focused: bool) -> None:
        # The focus ring is a thicker border: the inside steps in by the same amount,
        # and theme.qss gives the input less padding, so the digits stay in place.
        changed = self._changed and not focused
        width = self.FOCUS_BORDER if focused else self.CHANGED_BORDER if changed else self.BORDER
        self.layout_.setContentsMargins(width, width, width, width)
        for widget in (self, self.input, self.suffix):
            set_prop(widget, "focused", focused)
            set_prop(widget, "changed", changed)


class RichButton(QPushButton):
    """A button with other widgets laid out inside it (e.g. two lines and a count),
    so it still works with Tab, Space and Enter like any button."""

    def __init__(self, kind: str):
        super().__init__()
        self.setProperty("kind", kind)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.inside = QHBoxLayout(self)

    def add(self, widget: QWidget, stretch: int = 0) -> QWidget:
        widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.inside.addWidget(widget, stretch)
        return widget

    def sizeHint(self) -> QSize:
        return self.inside.sizeHint()

    def minimumSizeHint(self) -> QSize:
        return self.inside.minimumSize()

    def hasHeightForWidth(self) -> bool:
        return self.inside.hasHeightForWidth()

    def heightForWidth(self, width: int) -> int:
        return self.inside.heightForWidth(width)


class ButtonRow(QFrame):
    """Buttons where exactly one is chosen.

    "segment": the Redeem | Renew | Partial payment control, on a grey track.
    "month": the Renew for buttons, separate and wrapping onto a new row if needed.

    Like a group of option buttons on Windows: Tab stops once, on the chosen
    button, and the arrow keys move to the next one and choose it.
    """

    changed = Signal(object)

    def __init__(self, kind: str = "segment"):
        super().__init__()
        self.kind = kind
        self.setObjectName(f"{kind}Row")
        self.group = QButtonGroup(self)
        self.group.setExclusive(True)
        if kind == "month":
            self.layout_ = FlowLayout(8)
            self.setLayout(self.layout_)
        else:
            self.layout_ = QHBoxLayout(self)
            self.layout_.setContentsMargins(4, 4, 4, 4)
            self.layout_.setSpacing(4)
            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.buttons: dict[object, QPushButton] = {}
        self.group.idClicked.connect(self._clicked)
        self.group.idToggled.connect(lambda *_: self._one_tab_stop())
        self._keys: list[object] = []

    def set_options(self, options: Sequence[tuple[object, str]], current: object) -> None:
        for widget in self.buttons.values():
            self.group.removeButton(widget)
            self.layout_.removeWidget(widget)
            widget.hide()
            widget.deleteLater()
        self.buttons, self._keys = {}, []
        for index, (key, text) in enumerate(options):
            widget = button(text, self.kind)
            widget.setCheckable(True)
            self.group.addButton(widget, index)
            self.layout_.addWidget(widget)
            self.buttons[key] = widget
            self._keys.append(key)
        self.set_current(current)

    def _clicked(self, index: int) -> None:
        self.changed.emit(self._keys[index])

    def current(self) -> object:
        checked = self.group.checkedId()
        return self._keys[checked] if checked >= 0 else None

    def set_current(self, key: object) -> None:
        if key in self.buttons:
            self.buttons[key].setChecked(True)
        self._one_tab_stop()

    def _one_tab_stop(self) -> None:
        checked = self.group.checkedButton()
        for widget in self.buttons.values():
            stop = widget is checked or (checked is None and widget is next(iter(self.buttons.values())))
            widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus if stop else Qt.FocusPolicy.ClickFocus)


class ConfirmPanel(QFrame):
    """Inline yes/no check instead of a pop-up dialog: a question, an optional
    line on what happens, then [No] [Yes]."""

    confirmed = Signal()
    cancelled = Signal()

    def __init__(self, yes_text: str, no_text: str, size: str = "normal"):
        super().__init__()
        self.setObjectName("confirmPanel")
        self.setProperty("variant", size)
        layout = QVBoxLayout(self)
        margin = 16 if size == "large" else 12
        layout.setContentsMargins(margin, margin, margin, margin)
        layout.setSpacing(10)
        self.question = label("", "confirmTitle", wrap=True)
        self.question.setProperty("variant", size)
        layout.addWidget(self.question)
        self.detail = label("", "confirmDetail", wrap=True)
        layout.addWidget(self.detail)
        buttons = QHBoxLayout()
        buttons.setSpacing(10 if size == "large" else 8)
        self.no_button = button(no_text)
        self.yes_button = button(yes_text, "primary")
        for widget in (self.no_button, self.yes_button):
            widget.setProperty("variant", size)
        buttons.addWidget(self.no_button, 1)
        buttons.addWidget(self.yes_button, 1)
        layout.addLayout(buttons)
        self.no_button.clicked.connect(self._no)
        self.yes_button.clicked.connect(self._yes)
        self.hide()

    def ask(self, question: str, detail: str = "") -> None:
        self.question.setText(question)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        self.show()
        self.yes_button.setFocus()
        QTimer.singleShot(0, self, self._scroll_into_view)  # once the page has made room for it

    def _scroll_into_view(self) -> None:
        """On a short screen the question can open below the edge: scroll to it."""
        area = self.parentWidget()
        while area is not None and not isinstance(area, QScrollArea):
            area = area.parentWidget()
        if area is not None and self.isVisible():
            area.ensureWidgetVisible(self, 0, 16)

    def _no(self) -> None:
        self.hide()
        self.cancelled.emit()

    def _yes(self) -> None:
        self.hide()
        self.confirmed.emit()


class Switch(QPushButton):
    """A sliding on/off switch with its name beside it. A button underneath, so it works
    with Tab, Space and Enter. Pressing it changes nothing by itself: the screen decides
    (the Counter asks for the password first) and calls set_on."""

    TRACK_WIDTH, TRACK_HEIGHT, GAP = 40, 22, 10

    def __init__(self, text: str):
        super().__init__(text)
        self.setProperty("kind", "switch")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.on = False

    def set_on(self, on: bool) -> None:
        self.on = on
        self.update()

    def sizeHint(self) -> QSize:
        self.ensurePolished()
        metrics = self.fontMetrics()
        return QSize(self.TRACK_WIDTH + self.GAP + metrics.horizontalAdvance(self.text()) + 4, 32)

    def minimumSizeHint(self) -> QSize:
        return self.sizeHint()

    @drawing.safely()
    def paintEvent(self, event: QPaintEvent) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        top = (self.height() - self.TRACK_HEIGHT) / 2
        track = QRectF(2, top, self.TRACK_WIDTH - 2, self.TRACK_HEIGHT)
        if self.hasFocus():
            painter.setPen(QPen(QColor("#9DB6F0"), 3))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRoundedRect(track.adjusted(-1, -1, 1, 1), self.TRACK_HEIGHT / 2 + 1, self.TRACK_HEIGHT / 2 + 1)
        on_color = ACCENT if self.isEnabled() else "#8A93A1"
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(on_color if self.on else "#C9D0DA"))
        painter.drawRoundedRect(track, self.TRACK_HEIGHT / 2, self.TRACK_HEIGHT / 2)
        painter.setBrush(QColor(WHITE))
        knob = self.TRACK_HEIGHT - 6
        left = track.right() - knob - 3 if self.on else track.left() + 3
        painter.drawEllipse(QRectF(left, top + 3, knob, knob))
        painter.setPen(QColor(TEXT if self.isEnabled() else SECONDARY))
        painter.setFont(self.font())
        text_box = self.rect().adjusted(self.TRACK_WIDTH + self.GAP, 0, 0, 0)
        painter.drawText(text_box, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self.text())
        painter.end()


class Tile(QFrame):
    """A small grey box with a caption, a value and an optional detail line."""

    def __init__(self, caption: str):
        super().__init__()
        self.setObjectName("tile")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(4)
        layout.addWidget(label(caption, "tileCaption"))
        self.value = tabular(label("", "tileValue", wrap=True))
        self.detail = label("", "tileDetail", wrap=True)
        layout.addWidget(self.value)
        layout.addWidget(self.detail)
        layout.addStretch()

    def set(self, value: str, detail: str = "") -> None:
        self.value.setText(value)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))


class Row(QFrame):
    """One breakdown line with a rule under it: caption on the left, value on the
    right, and a small line under both (a chip and/or a detail text).

    `field`: an input or buttons in place of the value, under the caption.
    `emphasis`: how heavy the value is: normal, bold, strong or big.
    """

    def __init__(self, caption: str, field: QWidget | None = None, emphasis: str = "normal", error: bool = False):
        super().__init__()
        self.setObjectName("row")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 12, 0, 12)
        layout.setSpacing(8 if field is not None else 2)
        self.caption = label(caption, "rowCaption")
        self.value = tabular(label("", "rowValue"))
        self.value.setProperty("emphasis", emphasis)
        self.value.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.field = field
        if field is None:
            top = QHBoxLayout()
            top.setSpacing(16)
            top.addWidget(self.caption, 0, Qt.AlignmentFlag.AlignVCenter)
            top.addStretch()
            top.addWidget(self.value, 0, Qt.AlignmentFlag.AlignVCenter)
            layout.addLayout(top)
        else:
            layout.addWidget(self.caption)
            layout.addWidget(field)
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.chip = Chip()
        self.chip.hide()
        bottom.addWidget(self.chip, 0, Qt.AlignmentFlag.AlignVCenter)
        self.detail = label("", "rowDetail", wrap=True)
        self.detail.setProperty("error", error)
        self.detail.hide()
        bottom.addWidget(self.detail, 1)
        layout.addLayout(bottom)
        if emphasis == "big":
            layout.setSpacing(6)

    def set(self, value: str = "", detail: str = "", chip: tuple[str, str] | None = None) -> None:
        self.value.setText(value)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        if chip:
            self.chip.set(*chip)
        else:
            self.chip.hide()


class ClickableCard(QFrame):
    """A card that works like a button: click it, or Tab to it and press Enter or Space."""

    clicked = Signal()

    def __init__(self, object_name: str):
        super().__init__()
        self.setObjectName(object_name)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.clicked.emit()
            return
        super().keyPressEvent(event)
