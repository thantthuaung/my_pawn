# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""11 Dec 2026 (part D): a tab's name is never cut short ("ကောင်…" on the Mac): each tab is as wide
as its name in either weight theme.qss draws it in, names are never shortened, and the check
measures every tab's name in both weights."""

FILES = ["tests/test_cut_off_check.py", "tests/test_app_size.py::test_nothing_is_cut_off_on_any_tab"]
BREAKS = [
    ("Tabs measured with the plain font, as Qt does", "pawnshop/ui/main_window.py",
     "        return QSize(size.width() + max(0, math.ceil(widest - plain)) + 1, size.height())", "        return size",
     ["test_a_tab_name_too_wide_in_its_bolder_weight", "test_nothing_is_cut_off_on_any_tab"]),
    ("Tab names shortened with … again", "pawnshop/ui/main_window.py",
     "        self.setElideMode(Qt.TextElideMode.ElideNone)", "        self.setElideMode(Qt.TextElideMode.ElideRight)",
     ["test_a_tab_name_too_wide_in_its_bolder_weight"]),
    ("The check doesn't measure tab names' width", "tests/helpers.py",
     "                if need > room + 0.5:", "                if False:",
     ["test_a_tab_name_too_wide_in_its_bolder_weight"]),
]
