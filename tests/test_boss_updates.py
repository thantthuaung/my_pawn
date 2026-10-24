# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The Boss screen on the second monitor follows every receipt at once: a renewal or
partial payment (a new write job), Given back, a redeem that closes a receipt still
with the boss, and a redeem without the receipt; whatever the main window shows,
even minimised. It listens to the store's signal, not to the main window."""
import time
from datetime import date, timedelta

import pytest

from helpers import TODAY
from pawnshop.repo import NewLostCase, Proof, Told

SECOND = 1.0


def follows_within_a_second(shop, check):
    """How long until the Boss screen shows `check` (processing events, as the app does)."""
    start = time.perf_counter()
    while not check():
        shop.qapp.processEvents()
        assert time.perf_counter() - start < SECOND, "the Boss screen did not follow within a second"
    return time.perf_counter() - start


def waiting(shop):
    """The Boss screen's count and its cards' receipts (job numbers), newest marked."""
    boss = shop.boss
    return boss.pill.text(), [(card.job.job_number, bool(card.property("newest"))) for card in boss.cards]


@pytest.mark.parametrize("away", ["on another tab", "minimised"])
def test_the_boss_screen_follows_every_receipt_whatever_the_main_window_shows(shop, away):
    store, repo = shop.store, shop.repo
    kyaw = shop.add_loan(date(2026, 9, 10), 455_000, code="B-14", name="U Kyaw Min")
    thida = shop.add_loan(date(2026, 9, 12), 1_200_000, code="B-11", name="Ma Thida")
    mya = shop.add_loan(date(2026, 9, 15), 300_000, code="B-19", name="U Mya")
    shop.boss.show()
    if away == "minimised":
        shop.window.showMinimized()
        shop.settle()
        assert shop.window.isMinimized()
    else:
        shop.open_tab(3)  # Admin
    assert waiting(shop) == ("All done", [])

    # A renewal and a partial payment: two receipts for the boss, the newest marked.
    store.renew(kyaw.id, months_paid=1, expected_total=repo.quote_renew(kyaw, TODAY, 1).total)
    follows_within_a_second(shop, lambda: waiting(shop) == ("1 waiting", [(1, True)]))
    store.partial_payment(thida.id, principal_paid=200_000, expected_total=repo.quote_partial(thida, TODAY, 200_000).total)
    follows_within_a_second(shop, lambda: waiting(shop) == ("2 waiting", [(1, False), (2, True)]))

    # Given back (the Counter's strip): gone from the boss's screen.
    store.give_back(repo.open_write_jobs()[0].id)
    follows_within_a_second(shop, lambda: waiting(shop) == ("1 waiting", [(2, True)]))

    # A redeem while the receipt is still with the boss closes it.
    thida = repo.get_loan(thida.id)
    store.redeem(thida.id, expected_total=repo.quote_redeem(thida, TODAY).total)
    follows_within_a_second(shop, lambda: waiting(shop) == ("All done", []))

    # A redeem without the receipt (Lost receipts) closes a receipt with the boss too.
    store.renew(mya.id, months_paid=1, expected_total=repo.quote_renew(mya, TODAY, 1).total)
    follows_within_a_second(shop, lambda: waiting(shop) == ("1 waiting", [(3, True)]))
    case = store.open_lost_case(NewLostCase("U Mya", "Pyay Road", None, Told(), TODAY + timedelta(days=7), mya.id))
    store.record_lost_proof(case.id, Proof("U Mya", "12/KaMaYa(N)123456", "U Tin Maung", "Ward 5",
                                           date(2026, 10, 19), True, None))
    mya = repo.get_loan(mya.id)
    store.redeem_without_receipt(case.id, expected_total=repo.quote_redeem(mya, TODAY).total)
    follows_within_a_second(shop, lambda: waiting(shop) == ("All done", []))
    assert shop.boss.isVisible()
