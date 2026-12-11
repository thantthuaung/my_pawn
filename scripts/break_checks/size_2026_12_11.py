# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""11 Dec 2026 (part A): App size at Windows 125% (80% comes to exactly 1, which Qt ignored), the
sizes 75% and 67%, what each looks like here, and the app starting again by itself: only once
nothing is open, after a Yes, with no closing summary, the same command and the same records."""

FILES = [
    "tests/test_app_restart.py", "tests/test_app_size.py::test_exactly_1_goes_the_whole_app_way_as_qt_ignores_a_screen_factor_of_1",
    "tests/test_app_size.py::test_every_size_at_125_and_150_percent_is_drawn_at_its_own_scale",
    "tests/test_app_size.py::test_admin_offers_six_sizes_and_says_what_each_looks_like_here",
    "tests/test_app_size.py::test_only_the_six_choices_are_kept",
]
K = "pawnshop/ui/"
BREAKS = [
    ("Exactly 1 told as the screen's own factor again", K + "app_size.py", "    if main_factor > 1.001:", "    if main_factor >= 1:",
     ["test_exactly_1_goes_the_whole_app_way", "test_every_size_at_125_and_150_percent_is_drawn_at_its_own_scale"]),
    ("No 67%", "pawnshop/repo.py", '"80", "75", "67")', '"80", "75")',
     ["test_only_the_six_choices_are_kept", "test_admin_offers_six_sizes"]),
    ("The size changed with the Counter's loan open", K + "counter.py",
     "        if self.loan is not None:\n            found.append(s.OPEN_COUNTER_LOAN", "        if False:\n            found.append(s.OPEN_COUNTER_LOAN",
     ["test_anything_open_waits_and_says_what_to_finish_first"]),
    ("The size changed with Night entry not saved", K + "night_entry.py",
     "        found = [s.open_night_unsaved(self.unsaved_count())] if self.unsaved_count() else []",
     "        found = []", ["test_anything_open_waits_and_says_what_to_finish_first"]),
    ("The size changed with money still to count", K + "main_window.py",
     "        if waiting:\n            found.append(s.open_money_to_count(waiting))", "        if False:\n            found.append(s.open_money_to_count(waiting))",
     ["test_anything_open_waits_and_says_what_to_finish_first"]),
    ("No Yes / No before starting again", K + "main_window.py",
     "        if answer != QMessageBox.StandardButton.Yes:\n            return False\n        self.store.set_app_size(choice)",
     "        self.store.set_app_size(choice)", ["test_no_means_nothing_changes"]),
    ("The closing summary sent as it starts again", K + "main_window.py",
     "        if self.restart_note is None:  # starting again", "        if True:  # starting again",
     ["test_with_nothing_open_it_asks_then_starts_again_without_the_closing_summary"]),
    ("Started again without --sample", "pawnshop/app.py",
     "    return executable, [*start, *own_arguments(argv), *extra]", "    return executable, [*start, *extra]",
     ["test_it_starts_again_with_the_same_command_and_nothing_else"]),
    ("Started again with other records, opened anyway", "pawnshop/app.py",
     "    if args.records and Path(args.records).resolve() != db_path.resolve():", "    if False:",
     ["test_started_again_with_other_records_it_opens_nothing"]),
    ("No note after starting again", "pawnshop/app.py", "            window.show_note(self.restarted)\n", "",
     ["test_started_again_it_shows_the_note"]),
    ("The Boss screen not opened again", "pawnshop/app.py",
     '        if screens.targets(repo).boss is not None or "boss" in self.reopen:', "        if screens.targets(repo).boss is not None:",
     ["test_started_again_it_shows_the_note_and_opens_the_boss_screen"]),
]
