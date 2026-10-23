# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The authorship marks: About, the start-up screen, the .exe's file properties, the
source file headers, LICENSE, the Excel credit line and the database's record."""
import re
from datetime import datetime
from pathlib import Path

from openpyxl import load_workbook

from helpers import TODAY, visible_texts
from pawnshop import about, export
from pawnshop.history import day_events
from pawnshop.reports import day_report
from pawnshop.ui import strings as s
from pawnshop.ui.about import StartScreen

ROOT = Path(__file__).parent.parent
HEADER = (
    "Pawn Shop Counter, made by Thant Thu Aung (Teddy).",
    "Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.",
)
ADMIN = 3  # the tab


def test_the_facts():
    assert (about.APP_NAME, about.VERSION, about.AUTHOR) == ("Pawn Shop Counter", "1.0", "Thant Thu Aung (Teddy)")
    assert about.COPYRIGHT == "© 2026 Thant Thu Aung. All rights reserved."


def test_about_from_the_header_and_the_shop_name_from_admin(shop):
    window = shop.window
    assert window.about_button.toolTip() == "About" and window.about_button.text() == ""
    window.about_button.click()
    shop.settle()
    dialog = window.about
    assert dialog.isVisible()
    assert visible_texts(dialog)[1:] == [
        "Pawn Shop Counter", "Version 1.0", "Made by Thant Thu Aung (Teddy)",
        "© 2026 Thant Thu Aung. All rights reserved.", "Licensed to: not set yet (Admin → Shop name)",
    ]
    dialog.close_button.click()
    assert not dialog.isVisible()

    admin = shop.open_tab(ADMIN)
    admin.menu["shop"].click()
    section = admin.shop
    section.save_button.click()
    assert section.error.text() == "Type the shop's name."
    section.name_input.setText("  Shwe Tha Min  ")
    section.save_button.click()
    assert section.saved.text() == "Saved. It is in the change log." and section.name_input.text() == "Shwe Tha Min"
    [entry] = [e for e in shop.repo.audit_entries() if e.what == "shop_name"]
    assert (entry.old_value, entry.new_value, entry.reason) == (None, "Shwe Tha Min", "Set in Admin")
    window.about_button.click()
    assert "Licensed to: Shwe Tha Min" in visible_texts(window.about)


def test_the_start_up_screen_has_the_credit_line(qapp):
    start = StartScreen()
    texts = [label.text() for label in start.findChildren(type(start.credit))]
    assert "Pawn Shop Counter" in texts and "Version 1.0" in texts
    assert start.credit.text() == "Made by Thant Thu Aung (Teddy) · © 2026 Thant Thu Aung. All rights reserved."


def test_the_windows_file_properties_match():
    version = (ROOT / "version_info.txt").read_text(encoding="utf-8")
    strings = dict(re.findall(r"StringStruct\('(\w+)', '([^']*)'\)", version))
    assert strings["ProductName"] == strings["FileDescription"] == about.APP_NAME
    assert strings["CompanyName"] == about.AUTHOR
    assert strings["LegalCopyright"] == about.COPYRIGHT
    assert strings["FileVersion"] == strings["ProductVersion"] == about.VERSION
    major, minor = (int(part) for part in about.VERSION.split("."))
    assert f"filevers=({major}, {minor}, 0, 0)" in version and f"prodvers=({major}, {minor}, 0, 0)" in version
    spec = (ROOT / "pawnshop.spec").read_text(encoding="utf-8")
    assert 'version=str(ROOT / "version_info.txt")' in spec


def test_every_source_file_starts_with_the_copyright():
    sources = [*ROOT.joinpath("pawnshop").rglob("*.py"), *ROOT.joinpath("scripts").glob("*.py"),
               *ROOT.joinpath("tests").glob("*.py"), ROOT / "pawnshop.spec"]
    assert len(sources) > 40
    for path in sources:
        assert path.read_text(encoding="utf-8").splitlines()[:2] == [f"# {line}" for line in HEADER], path
    theme = (ROOT / "pawnshop" / "ui" / "theme.qss").read_text(encoding="utf-8")
    assert theme.startswith(f"/* {HEADER[0]}\n   {HEADER[1]} */")


def test_the_licence_is_proprietary():
    licence = (ROOT / "LICENSE").read_text(encoding="utf-8")
    assert "Copyright © 2026 Thant Thu Aung. All rights reserved." in licence
    assert "PROPRIETARY" in licence and "without written permission from Thant Thu Aung" in licence
    for word in ("copy", "change", "sell"):
        assert word in licence


def test_every_excel_file_ends_with_the_credit(shop, tmp_path):
    shop.add_loan(TODAY, 455_000)
    report, history = tmp_path / "report.xlsx", tmp_path / "history.xlsx"
    now = datetime(2026, 10, 21, 21, 0)
    export.write_report(report, day_report(shop.repo, TODAY, TODAY), shop.repo.all_loans(), sample=False, now=now)
    export.write_history(history, TODAY, day_events(shop.repo, TODAY), sample=False, now=now)
    sheets = [*load_workbook(report).worksheets, *load_workbook(history).worksheets]
    assert len(sheets) == 3
    for sheet in sheets:
        last = [row[0] for row in sheet.iter_rows(values_only=True)][-2:]
        assert last == [None, s.XL_CREDIT], sheet.title
    assert s.XL_CREDIT == (
        "Made with Pawn Shop Counter 1.0 by Thant Thu Aung (Teddy) · © 2026 Thant Thu Aung. All rights reserved."
    )


def test_the_database_keeps_who_made_the_app(shop):
    assert shop.repo.authorship() == {"author": "Thant Thu Aung (Teddy)", "created_year": "2026"}
