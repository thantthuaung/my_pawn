# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""A table drawn as one widget: History, Reports, Night entry and the change log.
History's Table view (records.py) draws its cells with the same fonts and helpers.

It looks like the mockups' grid (a grey heading row, a line between rows, text that
wraps in the wide columns), but no row or cell is a widget of its own. It works out
each row's height from the text, and draws only the rows on screen. One widget per
cell took seconds for a few hundred rows, as Qt laid the wrapped labels out again and
again; this takes a few hundredths.

Rows that open something are clicked, or chosen with the arrow keys and opened with
Enter. Links in a row (a Night entry save's loans) are clicked, or chosen with the
left and right arrows. A row's end button (Night entry's ×) is clicked, or the row is
chosen and Delete pressed; Enter never presses it.
"""
from __future__ import annotations

import math
import re
import sys
import unicodedata
from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, field

from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QAbstractTextDocumentLayout,
    QColor,
    QFocusEvent,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPaintEvent,
    QPalette,
    QResizeEvent,
    QPen,
    QTextDocument,
    QTextLayout,
)
from PySide6.QtWidgets import QScrollArea, QScrollBar, QSizePolicy, QToolTip, QWidget

from pawnshop.ui import drawing, icons
from pawnshop.ui.widgets import TEXT_2, TONES, Chip

CELL_GAP = 28  # 14px either side of a cell
# The keys for a row's end button: Delete (on a Mac keyboard, the key marked "delete" is Backspace).
DELETE_KEYS = (Qt.Key.Key_Delete, Qt.Key.Key_Backspace) if sys.platform == "darwin" else (Qt.Key.Key_Delete,)
PAD_X, PAD_Y = 14, 12
END_ROW_HEIGHT = 52  # a row with an end button
END_BUTTON = 40
LINE_SPACING = 2  # between the lines of a Lines cell
BORDER, LINE, HEAD, HOVER, FOCUS = "#EEF0F3", "#EEF0F3", "#F6F7F9", "#F6F7F9", "#EEF3FD"
HIGHLIGHT = "#EAF5EF"  # a row to notice (Night entry's newest line)
FOOT_LINE = "#DDE2E8"

# The text roles of the cells, as theme.qss styles the cell labels: (px, weight, colour).
ROLES = {
    "cell": (15, QFont.Weight.Normal, "#141821"),
    "cellMuted": (15, QFont.Weight.Normal, "#566070"),
    "cellCode": (15, QFont.Weight.Bold, "#141821"),
    "cellName": (15, QFont.Weight.DemiBold, "#141821"),
    "cellSoft": (15, QFont.Weight.Normal, "#3B4453"),
    "cellAmount": (15, QFont.Weight.DemiBold, "#141821"),
    "cellStrong": (15, QFont.Weight.Bold, "#141821"),
    "cellTotal": (15, QFont.Weight.Bold, "#141821"),
    "cellUp": (15, QFont.Weight.DemiBold, "#7A3A05"),
    "cellDown": (15, QFont.Weight.DemiBold, "#1B4AA8"),
    "cellNone": (15, QFont.Weight.DemiBold, "#566070"),
    "cellDots": (15, QFont.Weight.DemiBold, "#9AA3B2"),  # a figure hidden until the boss shows it (Reports)
    "cellStruck": (15, QFont.Weight.Normal, "#7A8495"),  # a cancelled payment, crossed out (spec 3.15)
    "small": (14, QFont.Weight.Normal, "#566070"),
    "colHead": (13, QFont.Weight.DemiBold, "#566070"),
    "chip": (13, QFont.Weight.Bold, "#3B4453"),
}
CHIP_PAD_X, CHIP_PAD_Y = 10, 3
ELLIPSIS = "…"
# Burmese (spec 6.8): what keeps a syllable together when text is cut short.
MYANMAR_CONSONANTS = range(0x1000, 0x1022)  # က to အ
STACKER = "္"  # ္ : the next consonant is drawn under this one
ASAT = "်"  # ် : this consonant ends the syllable before it
BURMESE_LETTERS = re.compile("[\u1000-\u109f\ua9e0-\ua9ff\uaa60-\uaa7f]")
BURMESE_SAMPLE = "ဦးကြို့"  # marks above and below
_burmese_lines: dict[str, int] = {}  # a font's line of Burmese (by QFont.key)
DOT_BELOW = "့"  # ့ : may come between a consonant and its ်
JOINERS = "‌‍"


def role_font(base: QFont, role: str, tabular: bool = False) -> QFont:
    """A text role's font (ROLES), made from `base`: the app's font, Inter with the Burmese
    fonts after it. `tabular`: digits the same width, so amounts line up."""
    size, weight, _ = ROLES[role]
    font = QFont(base)
    font.setPixelSize(size)
    font.setWeight(weight)
    font.setStrikeOut(role.endswith("Struck"))
    if tabular:
        font.setFeature(QFont.Tag("tnum"), 1)
    return font


def line_height(text: str, font: QFont) -> int:
    """One line of `text` in `font`: the font's own height; with Burmese letters, the line as Qt
    lays it out with the Burmese font (Noto Sans Myanmar: 33 px for 15 px letters, as its marks reach
    far above and below Latin letters), so none is cut off at the top or the bottom (28 Nov 2026)."""
    height = QFontMetrics(font).height()
    if not BURMESE_LETTERS.search(text):
        return height
    key = font.key()
    if key not in _burmese_lines:
        layout = QTextLayout(BURMESE_SAMPLE, font)
        layout.beginLayout()
        line = layout.createLine()
        layout.endLayout()
        _burmese_lines[key] = math.ceil(line.height())
    return max(height, _burmese_lines[key])


def cut_points(text: str) -> list[int]:
    """Where `text` can be cut and leave only whole letters: before a character that starts
    a letter of its own. A mark (a vowel sign, a tone, a medial) stays with the letter it
    is on. In Burmese a syllable stays whole: a consonant after ္ is drawn under the one
    before it, and a consonant with ် (or ့်) ends the syllable before it, so လမ်း is
    never cut to လ, nor ဗန္ဓု to ဗန."""
    points = []
    for i in range(1, len(text)):
        char, before = text[i], text[i - 1]
        if unicodedata.category(char).startswith("M") or char in JOINERS or before in JOINERS:
            continue
        if before == STACKER:
            continue
        if ord(char) in MYANMAR_CONSONANTS and text[i + 1:i + 3].lstrip(DOT_BELOW)[:1] in (ASAT, STACKER):
            continue
        points.append(i)
    return points


def elided(text: str, metrics: QFontMetrics, width: int) -> str:
    """`text` if it fits in `width`; otherwise as much of it as fits with "…" after it,
    cut only at a cut point, so no letter (and no Burmese syllable) is cut in two."""
    if metrics.horizontalAdvance(text) <= width:
        return text
    points, best = cut_points(text), ""
    low, high = 0, len(points) - 1
    while low <= high:  # the longest start that fits: a longer one is never narrower
        middle = (low + high) // 2
        head = text[:points[middle]].rstrip()
        if metrics.horizontalAdvance(head + ELLIPSIS) <= width:
            best, low = head, middle + 1
        else:
            high = middle - 1
    if best:
        return best + ELLIPSIS
    return ELLIPSIS if metrics.horizontalAdvance(ELLIPSIS) <= width else ""


def paint_chip(painter: QPainter, rect: QRect, text: str, kind: str, font: QFont, right: bool = False) -> None:
    """A status or type chip at the start (or `right`: the end) of `rect`, centred up and down."""
    metrics = QFontMetrics(font)
    width = metrics.horizontalAdvance(text) + CHIP_PAD_X * 2
    height = metrics.height() + CHIP_PAD_Y * 2
    left = rect.right() - width + 1 if right else rect.left()
    box = QRectF(left, rect.top() + (rect.height() - height) / 2, width, height)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(Chip.BACKGROUNDS.get(kind, Chip.BACKGROUNDS["neutral"])))
    painter.drawRoundedRect(box, height / 2, height / 2)
    painter.setFont(font)
    painter.setPen(QColor(TONES.get(kind, ROLES["chip"][2])))
    painter.drawText(box, Qt.AlignmentFlag.AlignCenter, text)


@dataclass(frozen=True)
class Text:
    text: str
    role: str = "cell"


@dataclass(frozen=True)
class ChipCell:
    """A chip: a cell of its own, or a line in a Lines cell (e.g. "Late" under a date)."""

    text: str
    kind: str = "neutral"


@dataclass(frozen=True)
class Lines:
    """Lines one under another, e.g. a name and its first line, or a date with a chip under it."""

    lines: tuple[Text | ChipCell, ...]


@dataclass(frozen=True)
class Rich:
    """Rich text: <b>, <br> and <a href> links (clicked: the table's `link` signal)."""

    html: str
    role: str = "cell"


Cell = Text | Lines | Rich | ChipCell


@dataclass
class Row:
    cells: Sequence[Cell]
    data: object = None  # what the row is about, e.g. a History event
    clickable: bool = False
    foot: bool = False  # the totals row at the bottom (Reports)
    end_tip: str = ""  # the end button's name (Night entry: "Remove W-14, U Mya")
    highlight: bool = False  # a row to notice; the keyboard's row and the mouse's show over it
    docs: dict[int, QTextDocument] = field(default_factory=dict, repr=False)  # its Rich cells, laid out


def cell_texts(cell: Cell) -> list[str]:
    """The text in a cell, for tests and tooltips."""
    if isinstance(cell, Lines):
        return [line.text for line in cell.lines]
    return [cell.html if isinstance(cell, Rich) else cell.text]


def _link_box(doc: QTextDocument, href: str) -> QRectF | None:
    """Where a link is in a laid-out document."""
    block = doc.begin()
    while block.isValid():
        fragments = block.begin()
        while not fragments.atEnd():
            fragment = fragments.fragment()
            if fragment.charFormat().anchorHref() == href:
                layout, at = block.layout(), fragment.position() - block.position()
                line = layout.lineForTextPosition(at)
                start, end = line.cursorToX(at)[0], line.cursorToX(at + fragment.length())[0]
                return QRectF(start, line.y(), end - start, line.height()).translated(layout.position())
            fragments += 1
        block = block.next()
    return None


class FastTable(QWidget):
    clicked = Signal(int)  # a clickable row, by index
    link = Signal(str)  # a link's href in a Rich cell
    end_clicked = Signal(int)  # a row's end button

    def __init__(self, columns: Sequence[tuple[str, int, int]], right: Sequence[int] = (), end_width: int = 0):
        """`columns`: (heading, width, stretch), as widgets.Table: a column with stretch gets
        at least `width` (without the cell padding) and a share of the spare room; the
        others exactly `width`. `right`: amount columns. `end_width`: room at the end of
        every row for its end button (Night entry's ×)."""
        super().__init__()
        self.columns, self.right, self.end_width = list(columns), set(right), end_width
        self.open_keys = (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)  # what opens the chosen row
        self.rows: list[Row] = []
        self._layout_width = -1
        self._xs: list[tuple[int, int]] = []  # each column's left and width
        self._tops: list[int] = []  # each row's top, then the bottom of the last
        self._head_height = 0
        self._laid_out: dict[int, tuple[list[tuple[int, int]], list[int]]] = {}  # by width: Qt asks again and again
        self._hover: tuple[int, str | None, bool] | None = None  # row, link, on the end button
        self._current: int | None = None  # the row chosen with the keyboard
        self._current_link = 0
        self._reveal: int | None = None  # a chosen row to scroll into view
        self._page_bar: QScrollBar | None = None  # the page's scroll bar, once watched
        self.end_icon = icons.icon("x", TEXT_2, 18)
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        policy.setHeightForWidth(True)
        self.setSizePolicy(policy)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self._fonts: dict[tuple[str, bool], QFont] = {}

    # ------------------------------------------------------------ rows

    def set_rows(self, rows: Sequence[Row]) -> None:
        self.rows = list(rows)
        self._layout_width = -1
        self._laid_out.clear()
        self._hover = None
        self._current = self._reveal = None
        actionable = any(row.clickable or row.end_tip or self._has_links(row) for row in self.rows)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus if actionable else Qt.FocusPolicy.NoFocus)
        self.updateGeometry()
        self.update()

    def clear(self) -> None:
        self.set_rows([])

    def texts(self, index: int) -> list[str]:
        """Row `index`'s text, cell by cell (a Lines cell gives one item for each line)."""
        return [text for cell in self.rows[index].cells for text in cell_texts(cell)]

    def row_rect(self, index: int) -> QRect:
        self._lay_out(self.width())
        return QRect(0, self._tops[index], self.width(), self._tops[index + 1] - self._tops[index])

    # ------------------------------------------------------------ measuring

    def font_for(self, role: str, tabular: bool = False) -> QFont:
        """A role's font; `tabular`: digits the same width, so amounts line up (one-line cells)."""
        key = (role, tabular)
        if key not in self._fonts:
            self._fonts[key] = role_font(self.font(), role, tabular)
        return self._fonts[key]

    def changeEvent(self, event: QEvent) -> None:
        if event.type() == QEvent.Type.FontChange:
            self._fonts.clear()
            self._layout_width = -1
            self._laid_out.clear()
        super().changeEvent(event)

    def _column_widths(self, width: int) -> list[tuple[int, int]]:
        """Each column's left and width, like a QHBoxLayout of the Table's cells."""
        right_pad = 8 if self.end_width else PAD_X
        inside = width - PAD_X - right_pad - self.end_width - CELL_GAP * (len(self.columns) - (0 if self.end_width else 1))
        fixed = sum(w for _, w, stretch in self.columns if not stretch)
        widths = [w for _, w, _ in self.columns]
        stretching = [i for i, (_, _, stretch) in enumerate(self.columns) if stretch]
        spare = inside - fixed
        while stretching:  # share the room by stretch, never under a column's own width
            total = sum(self.columns[i][2] for i in stretching)
            shares = {i: spare * self.columns[i][2] / total for i in stretching}
            small = [i for i in stretching if shares[i] < self.columns[i][1]]
            if not small:
                for i in stretching:
                    widths[i] = int(shares[i])
                break
            for i in small:
                widths[i] = self.columns[i][1]
                spare -= self.columns[i][1]
                stretching.remove(i)
        xs, x = [], PAD_X
        for w in widths:
            xs.append((x, w))
            x += w + CELL_GAP
        return xs

    def _lay_out(self, width: int) -> None:
        if width == self._layout_width:
            return
        self._layout_width = width
        self._head_height = PAD_Y * 2 + QFontMetrics(self.font_for("colHead")).height()
        if width in self._laid_out:
            self._xs, self._tops = self._laid_out[width]
            return
        self._xs = self._column_widths(width)
        tops, y = [], self._head_height
        for row in self.rows:
            tops.append(y)
            y += self._row_height(row)
        tops.append(y)
        self._tops = tops
        if len(self._laid_out) > 8:
            self._laid_out.clear()
        self._laid_out[width] = (self._xs, tops)

    def _row_height(self, row: Row) -> int:
        content = max((self._cell_height(row, i, cell) for i, cell in enumerate(row.cells)), default=0)
        if self.end_width:
            return max(END_ROW_HEIGHT, content)
        return content + PAD_Y * 2

    def _wraps(self, column: int) -> bool:
        return self.columns[column][2] > 0

    def _cell_height(self, row: Row, column: int, cell: Cell) -> int:
        width = self._xs[column][1]
        if isinstance(cell, Text):
            return self._text_height(cell, width, self._wraps(column), tabular=True)
        if isinstance(cell, Lines):
            heights = [self._line_height(line, width, self._wraps(column)) for line in cell.lines]
            return sum(heights) + LINE_SPACING * (len(heights) - 1)
        if isinstance(cell, Rich):
            return int(self._doc(row, column, cell).size().height() + 0.99)
        return QFontMetrics(self.font_for("chip")).height() + CHIP_PAD_Y * 2

    def _line_height(self, line: Text | ChipCell, width: int, wraps: bool) -> int:
        if isinstance(line, ChipCell):
            return QFontMetrics(self.font_for("chip")).height() + CHIP_PAD_Y * 2
        return self._text_height(line, width, wraps)

    def _text_height(self, text: Text, width: int, wraps: bool, tabular: bool = False) -> int:
        font = self.font_for(text.role, tabular)
        metrics = QFontMetrics(font)
        if not wraps or ("\n" not in text.text and metrics.horizontalAdvance(text.text) <= width):
            return line_height(text.text, font)  # one line
        return metrics.boundingRect(QRect(0, 0, max(width, 1), 1_000_000), Qt.TextFlag.TextWordWrap, text.text).height()

    def _doc(self, row: Row, column: int, cell: Rich) -> QTextDocument:
        doc = row.docs.get(column)
        if doc is None:
            doc = QTextDocument()
            doc.setDocumentMargin(0)
            doc.setDefaultFont(self.font_for(cell.role))
            doc.setHtml(cell.html)
            row.docs[column] = doc
        width = self._xs[column][1]
        if doc.textWidth() != width:
            doc.setTextWidth(width)
        return doc

    @staticmethod
    def _has_links(row: Row) -> bool:
        return any(isinstance(cell, Rich) and "<a " in cell.html for cell in row.cells)

    def _links(self, row: Row) -> list[str]:
        """The hrefs in a row, in order."""
        hrefs = []
        for cell in row.cells:
            if isinstance(cell, Rich):
                hrefs += [part.split('"', 1)[0] for part in cell.html.split('<a href="')[1:]]
        return hrefs

    # ------------------------------------------------------------ size

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        self._lay_out(width)
        return self._tops[-1] + 1 if self.rows else self._head_height + 2

    def sizeHint(self) -> QSize:
        width = max(self.width(), 600)
        return QSize(width, self.heightForWidth(width))

    def minimumSizeHint(self) -> QSize:
        return QSize(0, self.heightForWidth(max(self.width(), 600)))

    # ------------------------------------------------------------ drawing

    @drawing.safely()
    def paintEvent(self, event: QPaintEvent) -> None:
        self._lay_out(self.width())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = self.width()
        bottom = self._tops[-1] if self.rows else self._head_height
        frame = QRectF(0.5, 0.5, width - 1, bottom)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(HEAD))
        painter.save()
        painter.setClipRect(QRect(0, 0, width, self._head_height))  # only the top corners round
        painter.drawRoundedRect(QRectF(1, 1, width - 2, self._head_height + 11), 11, 11)
        painter.restore()
        self._paint_heading(painter)
        clip = event.rect()
        first = max(bisect_right(self._tops, clip.top()) - 1, 0)
        for index in range(first, len(self.rows)):
            top = self._tops[index]
            if top > clip.bottom():
                break
            self._paint_row(painter, index, QRect(0, top, width, self._tops[index + 1] - top))
        painter.setPen(QPen(QColor(BORDER), 1))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(frame, 12, 12)
        painter.end()

    def _paint_heading(self, painter: QPainter) -> None:
        painter.setFont(self.font_for("colHead"))
        painter.setPen(QColor(ROLES["colHead"][2]))
        for column, (heading, _, _) in enumerate(self.columns):
            x, w = self._xs[column]
            align = Qt.AlignmentFlag.AlignRight if column in self.right else Qt.AlignmentFlag.AlignLeft
            painter.drawText(QRect(x, 0, w, self._head_height), align | Qt.AlignmentFlag.AlignVCenter, heading)

    def _paint_row(self, painter: QPainter, index: int, rect: QRect) -> None:
        row = self.rows[index]
        last = index == len(self.rows) - 1
        background = None
        if row.foot:
            background = HEAD
        elif self.hasFocus() and index == self._current and (row.clickable or row.end_tip):
            background = FOCUS
        elif self._hover is not None and self._hover[0] == index and row.clickable:
            background = HOVER
        elif row.highlight:
            background = HIGHLIGHT
        if background:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(background))
            if last:  # the frame's round bottom corners
                painter.drawRoundedRect(QRectF(rect).adjusted(1, 0, -1, -1), 11, 11)
                painter.drawRect(QRectF(rect).adjusted(1, 0, -1, -12))
            else:
                painter.drawRect(QRectF(rect).adjusted(1, 0, -1, 0))
        line = QPen(QColor(FOOT_LINE if row.foot else LINE), 2 if row.foot else 1)
        painter.setPen(line)
        y = rect.top() + (1 if row.foot else 0.5)
        painter.drawLine(QPointF(1, y), QPointF(rect.width() - 1, y))
        inside = rect.adjusted(0, 0 if self.end_width else PAD_Y, 0, 0 if self.end_width else -PAD_Y)
        links = self._links(row) if self.hasFocus() and index == self._current else []
        focus_href = links[self._current_link % len(links)] if links else None
        for column, cell in enumerate(row.cells):
            x, w = self._xs[column]
            with drawing.guarded(painter):  # 11 Dec 2026: a cell that fails is left empty, the table goes on
                self._paint_cell(painter, row, column, cell, QRect(x, inside.top(), w, inside.height()), focus_href)
        if self.end_width and row.end_tip:
            self._paint_end(painter, index, rect)

    def _paint_cell(self, painter: QPainter, row: Row, column: int, cell: Cell, rect: QRect, focus_href: str | None) -> None:
        right = column in self.right
        align = (Qt.AlignmentFlag.AlignRight if right else Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter
        wraps = self._wraps(column)
        if isinstance(cell, Text):
            self._paint_text(painter, cell, rect, align, wraps, tabular=True)
        elif isinstance(cell, Lines):
            heights = [self._line_height(line, rect.width(), wraps) for line in cell.lines]
            y = rect.top() + (rect.height() - sum(heights) - LINE_SPACING * (len(heights) - 1)) // 2
            for line, height in zip(cell.lines, heights):
                box = QRect(rect.left(), y, rect.width(), height)
                if isinstance(line, ChipCell):
                    paint_chip(painter, box, line.text, line.kind, self.font_for("chip"), right)
                else:
                    self._paint_text(painter, line, box, align, wraps)
                y += height + LINE_SPACING
        elif isinstance(cell, Rich):
            doc = self._doc(row, column, cell)
            top = rect.top() + (rect.height() - doc.size().height()) / 2
            with drawing.kept(painter):  # given back even if it fails: the next cells draw as before
                painter.translate(rect.left(), top)
                context = QAbstractTextDocumentLayout.PaintContext()
                context.palette.setColor(QPalette.ColorRole.Text, QColor(ROLES[cell.role][2]))
                doc.documentLayout().draw(painter, context)
                if focus_href is not None:
                    self._outline_link(painter, doc, focus_href)
        else:
            paint_chip(painter, rect, cell.text, cell.kind, self.font_for("chip"), right)

    def _paint_text(
        self, painter: QPainter, text: Text, rect: QRect, align: Qt.AlignmentFlag, wraps: bool, tabular: bool = False
    ) -> None:
        font = self.font_for(text.role, tabular)
        painter.setFont(font)
        painter.setPen(QColor(ROLES[text.role][2]))
        # A word that is a little too long for a narrow column runs on into the gap, as a label's did.
        painter.drawText(rect, align | (Qt.TextFlag.TextWordWrap if wraps else 0), text.text)

    @staticmethod
    def _outline_link(painter: QPainter, doc: QTextDocument, href: str) -> None:
        """The link chosen with the keyboard: outlined, like a focused link in a label."""
        box = _link_box(doc, href)
        if box is not None:
            painter.setPen(QPen(QColor("#1B4AA8"), 1, Qt.PenStyle.DotLine))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(box.adjusted(-2, 0, 2, 0))

    def link_rect(self, index: int, href: str) -> QRect | None:
        """Where a link in row `index` is (e.g. for a test to click it)."""
        rect = self.row_rect(index)
        inside = rect.adjusted(0, 0 if self.end_width else PAD_Y, 0, 0 if self.end_width else -PAD_Y)
        row = self.rows[index]
        for column, cell in enumerate(row.cells):
            if isinstance(cell, Rich):
                doc = self._doc(row, column, cell)
                box = _link_box(doc, href)
                if box is not None:
                    top = inside.top() + (inside.height() - doc.size().height()) / 2
                    return box.translated(self._xs[column][0], top).toRect()
        return None

    def _end_rect(self, row_rect: QRect) -> QRect:
        x = self.width() - 8 - self.end_width + (self.end_width - END_BUTTON) // 2
        return QRect(x, row_rect.center().y() - END_BUTTON // 2 + 1, END_BUTTON, END_BUTTON)

    def _paint_end(self, painter: QPainter, index: int, row_rect: QRect) -> None:
        box = QRectF(self._end_rect(row_rect)).adjusted(0.5, 0.5, -0.5, -0.5)
        hovered = self._hover is not None and self._hover[0] == index and self._hover[2]
        focused = self.hasFocus() and index == self._current
        painter.setPen(QPen(QColor("#16233F" if focused else "#DDE2E8"), 2 if focused else 1))
        painter.setBrush(QColor(HOVER if hovered else "#FFFFFF"))
        painter.drawRoundedRect(box, 10, 10)
        self.end_icon.paint(painter, box.toRect().adjusted(11, 11, -11, -11))

    # ------------------------------------------------------------ the mouse

    def _hit(self, pos: QPoint) -> tuple[int, str | None, bool] | None:
        """The row under the mouse, the link there, and whether it is on the end button."""
        self._lay_out(self.width())
        if pos.y() < self._head_height or not self.rows or pos.y() >= self._tops[-1]:
            return None
        index = bisect_right(self._tops, pos.y()) - 1
        row = self.rows[index]
        rect = QRect(0, self._tops[index], self.width(), self._tops[index + 1] - self._tops[index])
        if self.end_width and row.end_tip and self._end_rect(rect).contains(pos):
            return index, None, True
        inside = rect.adjusted(0, 0 if self.end_width else PAD_Y, 0, 0 if self.end_width else -PAD_Y)
        for column, cell in enumerate(row.cells):
            x, w = self._xs[column]
            if isinstance(cell, Rich) and x <= pos.x() < x + w:
                doc = self._doc(row, column, cell)
                top = inside.top() + (inside.height() - doc.size().height()) / 2
                href = doc.documentLayout().anchorAt(QPointF(pos.x() - x, pos.y() - top))
                if href:
                    return index, href, False
        return index, None, False

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        hit = self._hit(event.position().toPoint())
        if hit != self._hover:
            self._hover = hit
            pointing = hit is not None and (hit[1] is not None or hit[2] or self.rows[hit[0]].clickable)
            self.setCursor(Qt.CursorShape.PointingHandCursor if pointing else Qt.CursorShape.ArrowCursor)
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event: QEvent) -> None:
        self._hover = None
        self.unsetCursor()
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            hit = self._hit(event.position().toPoint())
            if hit is not None:
                index, href, on_end = hit
                if on_end:
                    self.end_clicked.emit(index)
                elif href:
                    self.link.emit(href)
                elif self.rows[index].clickable:
                    self.clicked.emit(index)
        super().mouseReleaseEvent(event)

    def event(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ToolTip:
            hit = self._hit(event.pos())
            if hit is not None and hit[2]:
                QToolTip.showText(event.globalPos(), self.rows[hit[0]].end_tip, self)
            else:
                QToolTip.hideText()
            return True
        return super().event(event)

    # ------------------------------------------------------------ the keyboard

    def _actionable(self) -> list[int]:
        return [i for i, row in enumerate(self.rows) if row.clickable or row.end_tip or self._has_links(row)]

    def current(self) -> int | None:
        return self._current

    def row_of_link(self, href: str) -> int | None:
        """The first row with a link to `href`."""
        return next((i for i, row in enumerate(self.rows) if href in self._links(row)), None)

    def set_current(self, index: int | None, link: str | None = None) -> None:
        """Choose row `index` (and in it, the link to `link`), as the arrow keys do."""
        links = self._links(self.rows[index]) if index is not None and index < len(self.rows) else []
        self._current, self._current_link = index, links.index(link) if link in links else 0
        self._reveal = index
        if index is not None:
            self._show_row()
        self.update()

    def _show_row(self) -> None:
        """Scroll the page so the chosen row is in view. Until it is (the page may still be
        growing to fit new rows), it is tried again whenever the page's height changes."""
        index = self._reveal
        if index is None or index >= len(self.rows):
            return
        parent = self.parentWidget()
        while parent is not None and not isinstance(parent, QScrollArea):
            parent = parent.parentWidget()
        if parent is None or parent.widget() is None:
            return
        if self._page_bar is None:
            self._page_bar = parent.verticalScrollBar()
            self._page_bar.rangeChanged.connect(lambda *_: self._show_row())
        rect = self.row_rect(index)
        top = self.mapTo(parent.widget(), rect.topLeft())
        parent.ensureVisible(top.x(), top.y() + rect.height() // 2, 0, rect.height() // 2 + 24)
        if self.visibleRegion().boundingRect().contains(rect):
            self._reveal = None

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.updateGeometry()  # its height at the new width
        self._show_row()

    def focusInEvent(self, event: QFocusEvent) -> None:
        actionable = self._actionable()
        if self._current not in actionable:
            reason = event.reason()
            last = reason == Qt.FocusReason.BacktabFocusReason
            self.set_current((actionable[-1] if last else actionable[0]) if actionable else None)
        else:
            self._reveal = self._current
            self._show_row()
        super().focusInEvent(event)

    def focusOutEvent(self, event: QFocusEvent) -> None:
        self.update()
        super().focusOutEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        key = event.key()
        actionable = self._actionable()
        if not actionable or self._current is None:
            super().keyPressEvent(event)
            return
        position = actionable.index(self._current) if self._current in actionable else 0
        row = self.rows[self._current]
        links = self._links(row)
        if key in (Qt.Key.Key_Down, Qt.Key.Key_Up):
            step = 1 if key == Qt.Key.Key_Down else -1
            self.set_current(actionable[max(0, min(len(actionable) - 1, position + step))])
        elif key in (Qt.Key.Key_Home, Qt.Key.Key_End):
            self.set_current(actionable[0 if key == Qt.Key.Key_Home else -1])
        elif key in (Qt.Key.Key_Right, Qt.Key.Key_Left) and len(links) > 1:
            self._current_link = (self._current_link + (1 if key == Qt.Key.Key_Right else -1)) % len(links)
            self.update()
        elif key in self.open_keys:
            # Opens a row or a link; never the end button (Night entry's × removes an entry).
            if row.clickable:
                self.clicked.emit(self._current)
            elif links:
                self.link.emit(links[self._current_link % len(links)])
        elif key in DELETE_KEYS and row.end_tip:
            self.end_clicked.emit(self._current)
        else:
            super().keyPressEvent(event)
