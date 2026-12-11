# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""11 Dec 2026 (part E): the item number shows on the PC as soon as the customer's loan is picked,
in every action, on the Money to count card from Send to count, and in the boss's OK on the PC."""

FILES = ["tests/test_money_to_count.py", "tests/test_phones_places.py"]
K = "pawnshop/ui/counter.py"
BREAKS = [
    ("Only once the money is collected, as from 24 Nov", K, "        self.item_band.show()",
     "        self.item_band.setVisible(self.loan.status is not Status.ACTIVE)",
     ["test_the_item_number_shows_as_soon_as_the_loan_is_picked"]),
    ("No item number on the Money to count card", K, "            details.addWidget(self.code)\n", "",
     ["test_money_to_count_shows_the_item_number_from_send_to_count"]),
    ("The PC's boss's OK names the loan by its first line again", K,
     "        how = self.special_ok.check(action, loan.id)",
     "        how = self.special_ok.check(action, loan.id, template.format(loan=s.loan_label(calc.paper_line(loan.pawn_date, loan.original_amount), loan.customer_name)))",
     ["test_the_counters_special_rate_asks_the_phone_each_time"]),
]
