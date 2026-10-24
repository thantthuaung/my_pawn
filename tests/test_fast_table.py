# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The table drawn as one widget (fast_table.py): History, Reports, Night entry, the change log."""
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QVBoxLayout, QWidget

from pawnshop.ui.fast_table import ChipCell, FastTable, Lines, Rich, Row, Text

COLUMNS = [("When", 70, 0), ("Type", 140, 0), ("Customer", 200, 10), ("What happened", 300, 14)]


def table_on_screen(qapp, rows, width=900):
    page = QWidget()
    layout = QVBoxLayout(page)
    table = FastTable(COLUMNS)
    layout.addWidget(table)
    table.set_rows(rows)
    page.resize(width, 600)
    page.show()
    qapp.processEvents()
    return page, table


def test_text_wraps_in_the_wide_columns_and_the_table_is_as_tall_as_its_rows(qapp):
    short = Row([Text("10:00 AM"), ChipCell("Renew", "renew"), Lines((Text("U Mya", "cellName"), Text("B-14", "small"))),
                 Text("1 month")])
    long = Row([Text("10:05 AM"), ChipCell("Redeem", "active"), Text("Daw Khin Khin " * 12), Text("Line one\nLine two")])
    page, table = table_on_screen(qapp, [short, long])
    first, second = table.row_rect(0), table.row_rect(1)
    assert second.height() > first.height() * 2  # the long name wraps onto several lines
    assert table.height() == table.heightForWidth(table.width()) == second.bottom() + 2
    assert table.texts(1)[-1] == "Line one\nLine two" and table.texts(0)[2:4] == ["U Mya", "B-14"]
    page.close()


def test_rows_are_chosen_with_the_keyboard_and_opened_with_enter(qapp):
    clicked, links = [], []
    rows = [
        Row([Text("9:00 AM"), ChipCell("Admin change"), Text("Settings"), Text("Rates changed")]),  # opens nothing
        Row([Text("10:00 AM"), ChipCell("Renew"), Text("U Mya"), Text("1 month")], clickable=True),
        Row([Text("8:00 PM"), ChipCell("Night entry"), Text("2 loans"),
             Rich('Saved 2 loans<br><a href="7">Ma Phyu · B-16</a><br><a href="8">U Kyaw · B-17</a>')]),
    ]
    page, table = table_on_screen(qapp, rows)
    table.clicked.connect(clicked.append)
    table.link.connect(links.append)
    assert table.focusPolicy() == Qt.FocusPolicy.StrongFocus
    table.setFocus()
    qapp.processEvents()
    assert table.current() == 1  # the first row that opens something
    QTest.keyClick(table, Qt.Key.Key_Return)
    QTest.keyClick(table, Qt.Key.Key_End)
    QTest.keyClick(table, Qt.Key.Key_Right)  # the second link
    QTest.keyClick(table, Qt.Key.Key_Return)
    QTest.mouseClick(table, Qt.MouseButton.LeftButton, pos=table.link_rect(2, "7").center())
    QTest.mouseClick(table, Qt.MouseButton.LeftButton, pos=table.row_rect(0).center())  # opens nothing
    assert clicked == [1] and links == ["8", "7"]
    page.close()


def test_a_table_with_nothing_to_open_takes_no_tab_stop(qapp):
    page, table = table_on_screen(qapp, [Row([Text("21 Oct"), ChipCell("Redeem"), Text("U Mya"), Text("482,500")])])
    assert table.focusPolicy() == Qt.FocusPolicy.NoFocus
    page.close()
