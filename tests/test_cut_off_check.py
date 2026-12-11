# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The "nothing cut off" check itself (tests/helpers.cut_off, made stricter on 11 Dec 2026 for
the Burmese words): it must find Burmese letters cut at the top or the bottom exactly where Qt
really cuts them, and widgets drawn over one beside them. Each case is drawn and its pixels
compared, so the check can't drift from what Qt does."""
import pytest
from PySide6.QtWidgets import QLabel, QLineEdit, QPushButton, QTabBar, QWidget

from helpers import cut_off

WORDS = "ဦးကြို့ ငွေသိမ်း"  # marks far above (ဦ ိ) and below (ု ့ ွ)


@pytest.fixture
def window(qapp):
    host = QWidget()
    host.resize(500, 300)
    yield host
    host.close()
    host.deleteLater()


def ink_rows(widget, show, hide):
    """The rows where the widget's text is really drawn: drawn with it and without it, compared."""
    show()
    with_text = widget.grab().toImage()
    hide()
    without = widget.grab().toImage()
    show()
    rows = [y for y in range(with_text.height()) if any(with_text.pixel(x, y) != without.pixel(x, y) for x in range(with_text.width()))]
    return rows[0], rows[-1]


def whole_rows(qapp, font, words=WORDS):
    """How many rows the letters take when nothing cuts them."""
    label = QLabel(words)
    label.setFont(font)
    label.setFixedSize(400, 80)
    label.show()
    qapp.processEvents()
    first, last = ink_rows(label, lambda: label.setText(words), lambda: label.setText(""))
    label.close()
    return last - first + 1


@pytest.mark.parametrize("height", [52, 34, 28, 26, 24, 22, 18])
def test_burmese_cut_in_a_label_is_found_exactly_where_qt_cuts_it(qapp, window, height):
    label = QLabel(WORDS, window)
    label.setFixedSize(300, height)
    window.show()
    qapp.processEvents()
    first, last = ink_rows(label, lambda: label.setText(WORDS), lambda: label.setText(""))
    really_cut = last - first + 1 < whole_rows(qapp, label.font())
    found = [problem for problem in cut_off(window) if "letters cut" in problem]
    assert bool(found) == really_cut, (height, first, last, found)


@pytest.mark.parametrize("words", [WORDS, "ရွေး", "ကောင်တာ"])  # marks both ways; only below; only above
@pytest.mark.parametrize("height", [52, 30, 26, 24, 22, 20, 18])
def test_burmese_cut_in_the_apps_own_label_is_found_exactly_where_it_is_cut(qapp, window, height, words):
    """widgets.Label draws one line of Burmese itself, its letters centred: as tall as they are.
    (Qt centres its line instead, and a word with marks on one side only is then cut.)"""
    from pawnshop.ui.widgets import Label

    label = Label(words, window)
    label.setFixedSize(300, height)
    window.show()
    qapp.processEvents()
    first, last = ink_rows(label, lambda: label.setText(words), lambda: label.setText(""))
    really_cut = last - first + 1 < whole_rows(qapp, label.font(), words)
    found = [problem for problem in cut_off(window) if "letters cut" in problem]
    assert bool(found) == really_cut, (height, first, last, found)
    plain = QLabel(WORDS, window)  # as Qt sizes it: a whole Noto Sans Myanmar line
    plain.move(0, 100)
    plain.show()
    qapp.processEvents()
    assert label.sizeHint().height() <= plain.sizeHint().height() - 8


@pytest.mark.parametrize("height", [52, 30, 26, 22, 18])
def test_burmese_cut_in_a_button_is_found_exactly_where_qt_cuts_it(qapp, window, height):
    button = QPushButton(WORDS, window)
    button.setStyleSheet(f"min-height: 0; max-height: {height}px;")
    button.setFixedSize(300, height)
    window.show()
    qapp.processEvents()
    first, last = ink_rows(button, lambda: button.setText(WORDS), lambda: button.setText(""))
    really_cut = last - first + 1 < whole_rows(qapp, button.font())
    found = [problem for problem in cut_off(window) if "letters cut" in problem]
    assert bool(found) == really_cut, (height, first, last, found)


def test_a_box_with_burmese_needs_a_whole_burmese_line(qapp, window):
    tall, short = QLineEdit(window), QLineEdit(window)
    tall.setPlaceholderText(WORDS)
    short.setText(WORDS)
    tall.setGeometry(0, 0, 300, 52)
    short.setStyleSheet("min-height: 0; max-height: 30px;")
    short.setGeometry(0, 100, 300, 30)
    window.show()
    qapp.processEvents()
    found = cut_off(window)
    assert len(found) == 1 and "Burmese needs" in found[0] and repr(WORDS[:40]) in found[0]
    short.setText("Daw Nyi Nyi")  # English is measured by its width, as before
    assert cut_off(window) == []


def test_a_burmese_tab_cut_at_the_top_or_bottom_is_found(qapp, window):
    from pawnshop.ui.main_window import TabBar

    tabs = TabBar()  # the app's: wide enough for its names (a plain one is found too narrow, below)
    tabs.setParent(window)
    tabs.addTab("Counter")
    tabs.addTab(WORDS)
    tabs.move(0, 0)
    tabs.adjustSize()
    window.show()
    qapp.processEvents()
    assert cut_off(window) == []
    tabs.setStyleSheet("QTabBar::tab { padding: 0px 10px; max-height: 18px; }")
    tabs.adjustSize()
    qapp.processEvents()
    found = cut_off(window)
    assert len(found) == 1 and f"tab {WORDS!r}" in found[0]


def test_widgets_drawn_over_one_beside_them_are_found(qapp, window):
    one, two = QPushButton("Redeem", window), QPushButton("Renew", window)
    one.setGeometry(10, 10, 120, 46)
    two.setGeometry(140, 10, 120, 46)
    window.show()
    qapp.processEvents()
    assert cut_off(window) == []
    two.move(100, 10)  # 30 px over the first
    found = cut_off(window)
    assert found == ["QPushButton 'Redeem' drawn over QPushButton 'Renew'"]


def test_a_tab_name_too_wide_in_its_bolder_weight_is_found_and_the_apps_tabs_have_room(qapp, window):
    """11 Dec 2026: Qt measures a tab with the plain font, but theme.qss draws the names at 500,
    and the chosen one at 600: on the Mac "ကောင်တာ" came out "ကောင်…". A plain tab bar is found
    out; the app's (main_window.TabBar) is as wide as each name in either weight, and never cuts one."""
    from PySide6.QtCore import Qt

    from pawnshop.ui.main_window import TabBar

    names = ["ကောင်တာ", "Night entry", "Lost receipts", "Counter"]
    window.resize(900, 300)  # room for every tab: no scroll arrows
    plain = QTabBar(window)
    for name in names:
        plain.addTab(name)
    plain.setStyleSheet("QTabBar::tab { padding: 0px 2px; }")  # no padding to hide it in
    plain.adjustSize()
    window.show()
    qapp.processEvents()
    assert [problem for problem in cut_off(window) if "wide in weight" in problem]
    plain.hide()
    tabs = TabBar()
    tabs.setParent(window)
    for name in names:
        tabs.addTab(name)
    tabs.setStyleSheet("QTabBar::tab { padding: 0px 2px; }")
    tabs.adjustSize()
    tabs.show()
    qapp.processEvents()
    assert tabs.elideMode() == Qt.TextElideMode.ElideNone
    for index in range(tabs.count()):
        tabs.setCurrentIndex(index)  # chosen: drawn bolder
        tabs.adjustSize()  # as the header's layout does
        qapp.processEvents()
        assert cut_off(window) == [], tabs.tabText(index)
