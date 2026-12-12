# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""12 Dec 2026: the shop laptop's updater (scripts/windows/update_laptop.bat, go_back.bat), what
tests/test_windows_scripts.py checks without Windows. The scripts' own behaviour is checked on
the Mac by scripts/windows/check_on_mac.sh (PowerShell 7 on a pretend D:\\PawnShop)."""

FILES = ["tests/test_windows_scripts.py"]
U = "scripts/windows/update_laptop.bat"
G = "scripts/windows/go_back.bat"
BREAKS = [
    ("The tests' exit code called $code again (it replaced the code folder, $Code)", U,
     "try { $exitCode = Run-Long 'tests'", "try { $code = Run-Long 'tests'", ["test_no_two_variables_differ_only_in_case"]),
    ("A letter that isn't plain English in a message", U, "Say \"DONE in", "Say \"DONE \u2713 in",
     ["test_plain_english_letters_only_and_the_batch_part_first"]),
    ("The first line not the batch part cmd reads as a label", G, "<# : batch part\n", "<# : go_back.bat (the batch part)\n",
     ["test_plain_english_letters_only_and_the_batch_part_first"]),
    ("The zip check asks for a file the project doesn't have", U, "'tests/conftest.py', ", "'tests/conftest.py', 'tests/gone.py', ",
     ["test_the_files_the_updater_needs_in_a_zip_are_all_in_the_project"]),
    ("No Windows line endings for .bat files", ".gitattributes", "*.bat text eol=crlf\n", "",
     ["test_bat_files_get_windows_line_endings_in_the_zip"]),
]
