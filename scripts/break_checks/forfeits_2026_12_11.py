# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""11 Dec 2026 (part B): Reports' two forfeit lists are hidden until the boss shows them, with an
eye, and hide again with the rest (Reports left, Lock, 5 minutes)."""

FILES = ["tests/test_reports.py"]
K = "pawnshop/ui/reports.py"
BREAKS = [
    ("The forfeit lists shown to everyone again", K, "            self._show_loans(items, batches, [] if hidden else loans, \"\" if hidden else empty)",
     "            self._show_loans(items, batches, loans, empty)",
     ["test_reports_hides_some_figures_until_the_boss_shows_them", "test_the_forfeit_lists_show_only_after_the_boss"]),
    ("No eye on the forfeit lists", K, "[self.payments_eye, self.soon_card.eye, self.past_card.eye]", "[self.payments_eye]",
     ["test_the_forfeit_lists_show_only_after_the_boss", "test_a_loan_due_today_can_be_forfeited_tomorrow"]),
    ("No hidden line on the lists", K, "            card.hidden_row.setVisible(hidden)\n", "",
     ["test_the_forfeit_lists_show_only_after_the_boss"]),  # it checks the line goes once shown
]
