# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Boss OK's closing summary (spec 6.12, Boss OK 0.2.4): at closing time the boss's phone
buzzes with the day's summary, so he can check the staff's sticky note against it.

- What it says (`figures`): Total collected, worked out by the Reports screen's own code
  (`reports.day_report`), never a second calculation; the items given back (every Redeem);
  the receipts still with the boss; and, only if there are any, Items to fetch not marked
  Done and counts still open.
- When (`due`): once a day at the closing time set in Admin (6:00 pm until set); as the app
  closes, if that is before closing time; and at closing time again only if an earlier one
  (the app closed early, then opened again) is out of date. After closing time nothing more
  is sent that day: Boss OK's Today page shows what changed since.
- Only while a phone is added. The phone link sends it to each phone (once each), now or
  when the phone connects again that day; each one sent is in the change log.

No Qt here.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from datetime import date, datetime, time

from pawnshop.reports import day_report
from pawnshop.repo import (
    SUMMARY_APP_CLOSING, SUMMARY_AT_CLOSING_TIME, ClosingFigures, ClosingSummary, Repo, TxType,
)


def figures(repo: Repo, day: date) -> ClosingFigures:
    """The day's figures as the summary says them. Total collected and the items out are the
    Reports screen's own (its Counter report for `day`: Total collected, and its Redeems)."""
    report = day_report(repo, day, day)
    return ClosingFigures(
        collected=report.totals.total,
        items_out=report.count(TxType.REDEEM),
        with_boss=len(repo.open_write_jobs()),
        not_done=sum(1 for item in repo.fetch_items(day) if not item.done),
        open_counts=len(repo.waiting_count_jobs()),
    )


def due(now: datetime, closing_at: time, latest: ClosingSummary | None, current: Callable[[], ClosingFigures],
        *, app_closing: bool = False) -> str | None:
    """Why a summary is to be made now (SUMMARY_AT_CLOSING_TIME, SUMMARY_APP_CLOSING), or None.

    `latest`: the day's newest summary so far; `current`: the figures now (asked only when
    needed). Before closing time, only the app closing makes one; from closing time, one if
    there is none yet today, or if the newest was made before closing time (the app closed
    early, then opened again) and the figures have changed since. Never twice the same."""
    after = now.time() >= closing_at
    if not after and not app_closing:
        return None
    why = SUMMARY_AT_CLOSING_TIME if after else SUMMARY_APP_CLOSING
    if latest is None:
        return why
    if after and datetime.fromisoformat(latest.made_at).time() >= closing_at:
        return None  # sent at closing time already: what changes after shows on the Today page
    return why if current() != latest.figures else None


def make_if_due(repo: Repo, now: datetime, day: date, *, app_closing: bool = False) -> ClosingSummary | None:
    """Makes the day's summary if it is due (only with a phone added); gives it, or None."""
    if not repo.has_phones():
        return None
    latest = repo.latest_closing_summary(day)
    known: list[ClosingFigures] = []

    def current() -> ClosingFigures:
        if not known:
            known.append(figures(repo, day))
        return known[0]

    why = due(now, repo.closing_time(), latest, current, app_closing=app_closing)
    if why is None:
        return None
    return repo.add_closing_summary(day, why, current())


_TYPED_TIME = re.compile(r"^(\d{1,2})(?:[:.](\d{2}))?\s*([ap])?\.?\s*m?\.?$")


def parse_time(typed: str) -> time | None:
    """Admin's closing time as typed: 6:00 PM, 6 pm, 6:30pm, 18:00. None if it can't be read,
    or if it could be morning or evening (6:00 with no AM or PM)."""
    found = _TYPED_TIME.match(typed.strip().lower())
    if found is None:
        return None
    hour, minute, half = int(found.group(1)), int(found.group(2) or 0), found.group(3)
    if minute > 59:
        return None
    if half is not None:
        if not 1 <= hour <= 12:
            return None
        hour = hour % 12 + (12 if half == "p" else 0)
    elif 1 <= hour <= 11 or hour > 23:
        return None  # morning or evening? (and 24 or more is no hour)
    return time(hour, minute)


def changed(latest: ClosingSummary, now: ClosingFigures) -> bool:
    """Money came in (or an item went out) after the summary: the Today page says so."""
    return (now.collected, now.items_out) != (latest.figures.collected, latest.figures.items_out)
