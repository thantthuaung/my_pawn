# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""11 Dec 2026 (part C): a note on a payment: saved with it (also through Money to count and on
paper), shown wherever the payment shows, never on the Customer screen, corrected only in Admin
with the change log; database version 21."""

FILES = ["tests/test_payment_note.py"]
BREAKS = [
    ("The Counter's note not saved", "pawnshop/ui/counter.py",
     "                result = self.store.redeem(loan.id, expected_total=total, past_year_ok=self._boss_ok(), note=note)",
     "                result = self.store.redeem(loan.id, expected_total=total, past_year_ok=self._boss_ok())",
     ["test_each_action_saves_its_note_with_the_payment"]),
    ("The note lost at Counted ✓", "pawnshop/repo.py", "            self._set_note(tx_id, job.note)\n", "",
     ["test_sent_to_count_the_note_waits_with_it"]),
    ("A note not cleared for the next customer", "pawnshop/ui/counter.py",
     "        self.amount_input.setText(\"\")\n        self.note_input.clear()\n", "        self.amount_input.setText(\"\")\n",
     ["test_each_action_saves_its_note_with_the_payment"]),
    ("A note of any length", "pawnshop/repo.py", "    if len(text) > NOTE_LONGEST:", "    if False:",
     ["test_without_a_note_none_is_saved"]),
    ("No note in History's Diary", "pawnshop/ui/history.py", "        lines = [*lines, s.NOTE_LINE.format(note=t.note)]", "        pass",
     ["test_the_note_shows_wherever_the_payment_shows"]),
    ("No note on the receipt for the boss", "pawnshop/ui/counter.py",
     "        self.note = OneLine(s.NOTE_LINE.format(note=note), \"jobNote\") if note else None",
     "        self.note = None", ["test_the_note_shows_wherever_the_payment_shows"]),
    ("No note on the Boss screen", "pawnshop/ui/boss_screen.py",
     "            layout.addWidget(label(s.NOTE_LINE.format(note=note), \"bossNote\", wrap=True))", "            pass",
     ["test_the_note_shows_wherever_the_payment_shows"]),
    ("No note in Reports' Excel", "pawnshop/export.py", "            t.new_amount, t.new_start_date, t.note,", "            t.new_amount, t.new_start_date,",
     ["test_the_note_shows_wherever_the_payment_shows"]),
    ("A note changed without the change log", "pawnshop/repo.py",
     "            self._audit(t.loan_id, PAYMENT_NOTE, t.note, note, reason)\n", "",
     ["test_staff_cannot_change_it_admin_corrects_it"]),
    ("A paper payment's note not saved", "pawnshop/ui/paper_payments.py", "                past_year_ok=self.year_ok, note=self.note_input.text(),",
     "                past_year_ok=self.year_ok,", ["test_a_paper_payment_has_its_note_too"]),
    ("No version 21", "pawnshop/db.py", "    _v21_payment_notes,\n", "", ["test_an_older_database_gets_the_note"]),
]
