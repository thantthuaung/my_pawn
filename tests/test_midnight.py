# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The app left open past midnight: the header, the Counter, Reports and History all
move to the new day by themselves (the store looks at the PC clock every 30 seconds)."""
from datetime import date, datetime

from helpers import texts
from pawnshop.history import EventKind

REPORTS, HISTORY = 2, 4
TOMORROW = date(2026, 10, 22)


def test_every_screen_moves_to_the_new_day_at_midnight(shop):
    shop.repo.now = lambda: datetime(2026, 10, 21, 23, 50)
    waiting = shop.add_loan(date(2026, 9, 10), 455_000, code="B-14", name="U Aung Kyaw")
    shop.store.renew(waiting.id, months_paid=1, expected_total=13_500)  # its receipt waits for the boss
    paying = shop.add_loan(date(2026, 9, 20), 455_000, code="C-07", name="Daw Hnin Wai")
    reports, history = shop.open_tab(REPORTS), shop.open_tab(HISTORY)
    assert reports.date_text.text() == "Wednesday, 21 October 2026" and len(reports.report.payments) == 1
    assert EventKind.RENEW in [event.kind for event in history.events]
    shop.window.tab_bar.setCurrentIndex(0)
    c = shop.find(paying)
    assert (c.r_today.value.text(), c.r_owed.value.text(), c.total_value.text()) == ("21 Oct 2026", "1 month", "468,500")
    c.main_button.click()  # 23:59, the question is on screen
    assert c.confirm.question.text() == "Collect 468,500 Ks from Daw Hnin Wai?"
    [card] = c.strip.cards
    assert "from 21 Oct 2026" not in texts(card)

    shop.today = TOMORROW  # the PC clock passes midnight...
    shop.repo.now = lambda: datetime(2026, 10, 22, 0, 0, 30)
    assert shop.window.today_label.text() == "Wed 21 Oct 2026"
    assert shop.store.day_timer.isActive() and shop.store.day_timer.interval() == 30_000
    shop.store.day_timer.timeout.emit()  # ...and within 30 seconds the app sees it
    shop.settle()

    assert shop.window.today_label.text() == "Thu 22 Oct 2026"
    assert shop.boss.today_label.text() == "Thu 22 Oct 2026"
    # The Counter counts the open loan again; the old question is gone.
    assert (c.r_today.value.text(), c.r_owed.value.text(), c.total_value.text()) == ("22 Oct 2026", "1½ months", "475,500")
    assert c.confirm.isHidden() and c.main_button.isVisible()
    [card] = c.strip.cards
    assert "from 21 Oct 2026" in texts(card)  # last night's receipt, still with the boss
    # Reports and History show the new day, with nothing on it yet.
    assert reports.day == TOMORROW and reports.date_text.text() == "Thursday, 22 October 2026"
    assert reports.payments_title.text() == "Payments today" and reports.report.payments == []
    assert history.day == TOMORROW and history.date_text.text() == "Thursday, 22 October 2026"
    assert history.day_title.text() == "Everything today" and history.events == []

    c.main_button.click()
    assert c.confirm.question.text() == "Collect 475,500 Ks from Daw Hnin Wai?"
    c.confirm.yes_button.click()
    shop.settle()
    [payment] = shop.open_tab(REPORTS).report.payments
    assert (payment.transaction.business_date, payment.transaction.total_paid) == (TOMORROW, 475_500)
    assert [event.kind for event in shop.open_tab(HISTORY).events] == [EventKind.REDEEM]
