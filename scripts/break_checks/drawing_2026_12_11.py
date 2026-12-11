# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""11 Dec 2026, History's Table and Add money (commit 4e5191b): every table keyed by one of the
app's lists has every member, the screens draw every kind of payment and loan, and an error while
drawing shows its message once, leaves its cell empty and lets the rest be drawn."""

FILES = ["tests/test_choice_tables.py", "tests/test_drawing.py"]
K = "pawnshop/ui/"
BREAKS = [
    ("History's chips without Add money (the shop laptop)", K + "records.py",
     'TxType.ADD_MONEY: "add", TxType.FORFEIT: "danger",  # Add money', 'TxType.FORFEIT: "danger",  # Add money',
     ["test_every_table_keyed_by_a_list_has_every_member_of_it", "test_history_table_draws_a_payment_of_every_type"]),
    ("Reports' chips without Pawn", K + "reports.py", 'TxType.PAWN: "info", TxType.REDEEM', 'TxType.REDEEM',
     ["test_every_table_keyed_by_a_list_has_every_member_of_it"]),
    ("Reports' filter names without Add money", K + "strings.py", ', TxType.ADD_MONEY: "Add money",\n}', ',\n}',
     ["test_every_table_keyed_by_a_list_has_every_member_of_it"]),
    ("A new payment type in the list", "pawnshop/repo.py", '    ADD_MONEY = "add_money"',
     '    ADD_MONEY = "add_money"\n    REFUND = "refund"', ["test_every_table_keyed_by_a_list_has_every_member_of_it"]),
    ("A new loan status in the list", "pawnshop/repo.py", '    FORFEITED = "forfeited"', '    FORFEITED = "forfeited"\n    SOLD = "sold"',
     ["test_every_table_keyed_by_a_list_has_every_member_of_it", "test_boss_ok_has_every_item_type_status_and_state"]),
    ("Boss OK's item types without Package", "android/app/src/main/kotlin/com/thantthuaung/pawnshop/boss/Words.kt",
     ', "package" to "Package")', ')', ["test_boss_ok_has_every_item_type_status_and_state"]),
    ("A phone-kind table without the backup phone", K + "strings.py",
     'MAKE_KIND = {"approval": "Make it the shop\'s backup phone", "backup": "Make it an approval phone"}',
     'MAKE_KIND = {"approval": "Make it the shop\'s backup phone"}', ["test_tables_keyed_by_words_have_every_word"]),
    ("A chip kind with no colour", K + "records.py", 'TxType.ADD_MONEY: "add", TxType.FORFEIT',
     'TxType.ADD_MONEY: "teal", TxType.FORFEIT', ["test_every_chip_has_its_colour"]),
    ("History's cells drawn without the guard", K + "records.py", "        with drawing.guarded(painter):  # 11 Dec",
     "        if True:  # 11 Dec", ["test_an_error_while_drawing_shows_the_message_once"]),
    ("The message shown for every drawing error", K + "drawing.py", "    if count == 1:  # its traceback",
     "    if True:  # its traceback",
     ["test_an_error_while_drawing_shows_the_message_once", "test_a_cell_of_the_diary_or_reports_that_fails"]),
    ("The message shown inside the drawing", K + "drawing.py", "QTimer.singleShot(0, _show_once)", "_show_once()",
     ["test_an_error_while_drawing_shows_the_message_once", "test_a_cell_of_the_diary_or_reports_that_fails"]),
    ("The failed History cell drawn from data() (text, not empty)", K + "records.py",
     "            kind = model.cell(index, CHIP_ROLE)", "            kind = index.data(CHIP_ROLE)",
     ["test_an_error_while_drawing_shows_the_message_once"]),
    ("The fast table's cells drawn without the guard", K + "fast_table.py",
     "            with drawing.guarded(painter):  # 11 Dec", "            if True:  # 11 Dec",
     ["test_a_cell_of_the_diary_or_reports_that_fails"]),
    ("The painter not given back after a failed cell", K + "drawing.py", "    finally:\n        painter.restore()",
     "    finally:\n        pass", ["test_a_cell_of_the_diary_or_reports_that_fails"]),
    ("A money error without the message", "pawnshop/app.py", "        show_message()  # every time",
     "        pass  # every time", ["test_errors_while_collecting_money_still_show_the_message_each_time"]),
    ("Drawing errors not hooked to the app's message", "pawnshop/app.py",
     "    drawing.show_message = show_message  # an error", "    pass  # an error",
     ["test_errors_while_collecting_money_still_show_the_message_each_time"]),
]
