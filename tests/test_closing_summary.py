# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Boss OK 0.2.4's closing summary (spec 6.12): at closing time the boss's phone buzzes with
today's summary. Total collected is the Reports screen's own figure; the summary goes at the
closing time set in Admin, or as the PC app closes before it; a phone that isn't connected
gets it when it connects again that day; each one sent is in History."""
import threading
import time as clock
from datetime import date, datetime, time, timedelta

import pytest
from helpers import PASSWORD, TODAY, SoftApp, add_app

from pawnshop import closing, db
from pawnshop.history import EventKind, day_events
from pawnshop.repo import (
    SUMMARY_APP_CLOSING, SUMMARY_AT_CLOSING_TIME, SUMMARY_LOG, ClosingFigures, ClosingSummary, ItemType, NewLoan, TxType,
)
from pawnshop.reports import day_report
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells
from pawnshop.ui.reports import ReportsScreen

YESTERDAY = TODAY - timedelta(days=1)


def at(shop, hour, minute=0, day=TODAY):
    """The PC clock: this day, at this time (the phone link's too)."""
    shop.repo.now = lambda: datetime.combine(day, time(hour, minute))
    shop.today = day


def loan(shop, code, amount=455_000, pawned=date(2026, 9, 10), item_type=ItemType.NORMAL):
    [made] = shop.repo.add_loans([NewLoan(pawned, code, "ဦးအောင်ကျော်", "No. 12, Bogyoke Road", amount, "Gold ring",
                                          item_type)])
    return made


def redeem(shop, made, day=TODAY):
    repo = shop.repo
    return repo.redeem(made.id, today=day, expected_total=repo.quote_redeem(repo.get_loan(made.id), day).total)


def renew(shop, made, day=TODAY):
    repo = shop.repo
    quote = repo.quote_renew(repo.get_loan(made.id), day, 1)
    return repo.renew(made.id, today=day, months_paid=1, expected_total=quote.total)


def partial(shop, made, paid, day=TODAY):
    repo = shop.repo
    quote = repo.quote_partial(repo.get_loan(made.id), day, paid)
    return repo.partial_payment(made.id, today=day, principal_paid=paid, expected_total=quote.total)


def wait(app, had=0, timeout=0):
    """The buzz's wait, as Boss OK 0.2.4 asks it: with the newest summary it has."""
    status, data = app.call("GET", f"/app/wait?summary={had}&timeout={timeout}")
    assert status == 200, data
    return data


def today_page(app):
    status, data = app.call("GET", "/app/today")
    assert status == 200, data
    return data


def reports_total(shop) -> str:
    """Reports → Counter report → Total collected, as the screen shows it (for today)."""
    screen = ReportsScreen(shop.store)
    screen.refresh()
    return screen.total_tile.text().split(" · ")[0]


def summary_rows(shop, expected=None):
    """The change log's closing summaries sent, newest first. Logged once the answer has gone
    out, just after the phone has it: `expected`, how many to wait for (up to 3 seconds)."""
    deadline = clock.monotonic() + 3
    while True:
        rows = [e for e in shop.repo.audit_entries() if e.what == SUMMARY_LOG]
        if expected is None or len(rows) >= expected or clock.monotonic() > deadline:
            return rows
        clock.sleep(0.02)


# ============================================================== what it says


def test_collected_is_always_the_reports_figure(shop):
    """Every kind of payment, today and other days: the summary's Total collected is the
    Reports screen's own, worked out by its code, never a second calculation."""
    app = add_app(shop)
    repo = shop.repo
    loans = [loan(shop, f"W-{n}", 155_000 * n + 5_000) for n in range(1, 9)]
    redeem(shop, loans[0], YESTERDAY)  # another day: not today's
    renew(shop, loans[1], YESTERDAY)
    checks = []

    def check():
        figures = closing.figures(repo, TODAY)
        assert figures.collected == day_report(repo, TODAY, TODAY).totals.total
        assert f"{today_page(app)['collected']} Ks" == reports_total(shop) == f"{figures.collected:,} Ks"
        checks.append(figures.collected)

    check()  # nothing yet today
    redeem(shop, loans[2])
    check()
    renew(shop, loans[3])
    partial(shop, loans[4], 100_000)
    check()
    added = repo.get_loan(loans[5].id)
    quote = repo.quote_add_money(added, TODAY, 50_000, True)
    repo.add_money(added.id, today=TODAY, added=50_000, pay_now=True, expected_total=quote.total)
    check()
    job = repo.send_to_count(loans[6].id, TxType.REDEEM, today=TODAY,
                             expected_total=repo.quote_redeem(repo.get_loan(loans[6].id), TODAY).total)
    check()  # sent to count: not collected until it is counted
    repo.count_job_counted(job.id)
    check()
    from test_lost_receipts import new_case

    case = repo.open_lost_case(new_case(loan=loans[7].id), today=TODAY)
    repo.redeem_without_receipt(case.id, today=TODAY, expected_total=repo.quote_redeem(repo.get_loan(loans[7].id),
                                                                                         TODAY).total, proof_checked=True)
    check()
    assert checks[0] == 0 and len(set(checks)) == len(checks) - 1  # each payment changed it (not the count sent)
    assert closing.figures(repo, TODAY).items_out == 3  # every kind of Redeem: at once, counted, without the receipt


def test_a_day_with_no_payments_says_nothing_collected_yet(shop):
    app = add_app(shop)
    at(shop, 18, 0)
    summary = shop.store.check_closing()
    assert summary.figures == ClosingFigures(0, 0, 0, 0, 0) and summary.why == SUMMARY_AT_CLOSING_TIME
    told = wait(app)["summary"]
    assert told["line"] == "Today: nothing collected yet · no receipts with you" and told["warning"] == ""
    page = today_page(app)
    assert page["nothing"] is True and page["collected"] == "0" and page["line"] == told["line"]
    assert page["summary"] == "Closing summary sent at 6:00 PM." and page["changed"] == ""


def test_the_summary_tells_the_phone_it_ends_at_the_next_opening_time(shop):
    """27 Nov 2026: the boss keeps the summary (its notification, and Today away from the laptop) until
    the next opening time, then it goes."""
    app = add_app(shop)
    at(shop, 18, 0)
    shop.store.check_closing()
    assert wait(app)["summary"]["expires"] == f"{TODAY + timedelta(days=1)} 09:00:00"  # tomorrow, at opening time
    shop.repo.set_opening_time(time(8, 30), "Opens earlier")
    early = TODAY + timedelta(days=1)
    at(shop, 1, 0, early)  # the app closed at 1 AM, before opening time: that same morning's opening time
    made = closing.make_if_due(shop.repo, shop.repo.now(), early, app_closing=True)
    assert made is not None
    assert shop.phones.storage.latest_summary()["expires"] == f"{early} 08:30:00"


def test_the_line_and_the_warning_only_when_there_is_something(shop):
    figures = ClosingFigures(4_250_000, 12, 2, 3, 1)
    assert s.closing_line(figures) == "Today: collected 4,250,000 Ks · 12 items out · 2 receipts still with you"
    assert s.closing_warning(figures) == "3 items to fetch not marked Done · 1 count still open"
    one = ClosingFigures(482_500, 1, 1, 1, 0)
    assert s.closing_line(one) == "Today: collected 482,500 Ks · 1 item out · 1 receipt still with you"
    assert s.closing_warning(one) == "1 item to fetch not marked Done"
    assert s.closing_warning(ClosingFigures(6_000, 0, 0, 0, 2)) == "2 counts still open"
    assert s.closing_line(ClosingFigures(6_000, 0, 0, 0, 0)) == (
        "Today: collected 6,000 Ks · no items out · no receipts with you")


def test_the_summary_counts_only_today_never_yesterday(shop):
    app = add_app(shop)
    for n in range(1, 4):
        redeem(shop, loan(shop, f"W-{n}"), YESTERDAY)  # items out yesterday, collected yesterday
    at(shop, 18, 0, YESTERDAY)
    yesterdays = shop.store.check_closing()
    assert yesterdays.figures.items_out == 3 and yesterdays.figures.collected > 0
    at(shop, 9, 0)  # the next morning
    today = closing.figures(shop.repo, TODAY)
    assert (today.collected, today.items_out) == (0, 0)
    assert wait(app)["summary"] is None  # yesterday's is never sent today
    assert not summary_rows(shop)
    redeem(shop, loan(shop, "W-4"))
    at(shop, 18, 0)
    shop.store.check_closing()
    told = wait(app)["summary"]
    assert told["line"] == "Today: collected 482,500 Ks · 1 item out · no receipts with you"
    # Items to fetch not Done: the list's (yesterday's three are still on it), as the phone shows them
    assert told["warning"] == "4 items to fetch not marked Done"


def test_the_warning_counts_items_not_done_and_counts_still_open(shop):
    app = add_app(shop)
    repo = shop.repo
    first, second, counted = loan(shop, "W-1"), loan(shop, "W-2"), loan(shop, "W-3")
    redeem(shop, first)
    redeem(shop, second)
    done = next(line for line in app.call("GET", "/app/items")[1]["items"] if line["code"] == "W-1")
    app.call("POST", "/app/items/done", {"id": done["id"], "done": True})
    repo.send_to_count(counted.id, TxType.REDEEM, today=TODAY,
                       expected_total=repo.quote_redeem(repo.get_loan(counted.id), TODAY).total)
    figures = closing.figures(repo, TODAY)
    assert (figures.items_out, figures.not_done, figures.open_counts) == (2, 2, 1)  # W-2, and W-3 counting
    assert s.closing_warning(figures) == "2 items to fetch not marked Done · 1 count still open"


# ============================================================== when it goes


def latest(made_at, figures=ClosingFigures(1, 1, 0, 0, 0), why=SUMMARY_AT_CLOSING_TIME):
    return ClosingSummary(1, TODAY, f"{TODAY} {made_at}", why, figures)


@pytest.mark.parametrize("now, last, figures, app_closing, expected", [
    ("17:59", None, None, False, None),  # before closing time: nothing
    ("18:00", None, None, False, SUMMARY_AT_CLOSING_TIME),
    ("21:30", None, None, False, SUMMARY_AT_CLOSING_TIME),  # opened after closing time, none yet today
    ("18:00", "18:00:10", ClosingFigures(2, 2, 0, 0, 0), False, None),  # sent: changes show on the Today page
    ("15:00", None, None, True, SUMMARY_APP_CLOSING),  # the app closed early
    ("15:30", "15:00:00", ClosingFigures(1, 1, 0, 0, 0), True, None),  # closed again, nothing new
    ("15:30", "15:00:00", ClosingFigures(2, 2, 0, 0, 0), True, SUMMARY_APP_CLOSING),
    ("18:00", "15:00:00", ClosingFigures(1, 1, 0, 0, 0), False, None),  # opened again: nothing new since
    ("18:00", "15:00:00", ClosingFigures(2, 2, 0, 0, 0), False, SUMMARY_AT_CLOSING_TIME),  # out of date
    ("19:00", "18:00:00", ClosingFigures(2, 2, 0, 0, 0), True, None),  # closed after closing time
], ids=["before", "at closing time", "opened late", "once", "closed early", "closed again", "closed again changed",
        "reopened same", "reopened changed", "closed after"])
def test_when_the_summary_is_due(now, last, figures, app_closing, expected):
    moment = datetime.combine(TODAY, time.fromisoformat(now))
    made = None if last is None else latest(last)
    assert closing.due(moment, time(18, 0), made, lambda: figures, app_closing=app_closing) == expected


def test_no_phone_no_summary(shop):
    at(shop, 18, 0)
    assert shop.store.check_closing() is None
    assert shop.repo.latest_closing_summary(TODAY) is None


def test_it_goes_at_closing_time_once_and_money_after_it_shows_on_the_today_page(shop):
    app = add_app(shop)
    first = loan(shop, "W-1")
    redeem(shop, first)
    at(shop, 17, 59)
    shop.store.check_day()  # the 30-second look at the clock
    assert shop.repo.latest_closing_summary(TODAY) is None
    page = today_page(app)
    assert page["sent"] is False and page["summary"] == "The closing summary goes at 6:00 PM."
    at(shop, 18, 0)
    shop.store.check_day()
    summary = shop.repo.latest_closing_summary(TODAY)
    assert summary.made_at == "2026-10-21 18:00:00" and summary.figures.collected == 482_500
    at(shop, 18, 30)
    second = redeem(shop, loan(shop, "W-2", 300_000)).transaction.total_paid  # money after the summary
    shop.store.check_day()
    assert shop.repo.latest_closing_summary(TODAY).id == summary.id  # once a day: no second summary
    page = today_page(app)
    assert page["collected"] == f"{482_500 + second:,}" and page["items_out"] == 2
    assert page["changed"] == "Changed after the summary at 6:00 PM"
    assert page["said"] == "The summary said: collected 482,500 Ks · 1 item out"
    assert page["summary"] == "Closing summary sent at 6:00 PM."
    assert f"{page['collected']} Ks" == reports_total(shop)


def test_the_closing_time_is_set_in_admin_and_logged(shop):
    from test_phones_app import phones_section

    assert shop.repo.closing_time() == time(18, 0)  # 6:00 PM until it is set
    section = phones_section(shop)
    assert section.closing_input.text() == "6:00 PM"
    assert section.closing_today.text() == "No phone is added yet: no summary is made."
    app = add_app(shop)
    section.refresh()
    assert section.closing_today.text() == "Today: not made yet. It goes at 6:00 PM."
    for typed in ("6:00", "25:00", "soon"):
        section.closing_input.setText(typed)
        section.closing_button.click()
        assert section.closing_error.text() == "Type a time with AM or PM, e.g. 6:00 PM (or 18:00)."
    assert shop.repo.closing_time() == time(18, 0)
    section.closing_input.setText("6:30 pm")
    section.closing_button.click()
    assert shop.repo.closing_time() == time(18, 30) and section.closing_input.text() == "6:30 PM"
    assert section.closing_saved.text() == "Saved. Today's summary goes at 6:30 PM."
    [row] = [e for e in shop.repo.audit_entries() if e.what == "closing_time"]
    assert [cell.text for cell in log_cells(row)[1:5]] == ["–", "Closing time", "6:00 PM → 6:30 PM", "Set in Admin"]
    section.closing_button.click()
    assert section.closing_saved.text() == s.NOTHING_CHANGED
    # A time already past today: the summary is made at once (10:00 AM now)
    section.closing_input.setText("9:45 am")
    section.closing_button.click()
    summary = shop.repo.latest_closing_summary(TODAY)
    assert summary.why == SUMMARY_AT_CLOSING_TIME
    assert section.closing_today.text() == (
        "Today: made at 10:00 AM. No phone has it yet: each gets it when it next connects today.")
    told = wait(app)["summary"]
    wait(app, told["id"])  # the phone's next wait says it has it
    section.refresh()
    assert section.closing_today.text() == "Today: made at 10:00 AM. Sent to Boss's Samsung (10:00 AM)."


# ============================================================== how it reaches the phone


def test_the_phone_waiting_gets_it_at_once(shop):
    app = add_app(shop)
    redeem(shop, loan(shop, "W-1"))
    at(shop, 17, 59)
    answer = {}
    thread = threading.Thread(target=lambda: answer.update(reply=wait(app, 0, timeout=10), at=clock.monotonic()))
    started = clock.monotonic()
    thread.start()
    clock.sleep(0.3)
    at(shop, 18, 0)
    shop.store.check_day()
    thread.join(10)
    told = answer["reply"]["summary"]
    assert answer["at"] - started < 2.5
    assert told["line"] == "Today: collected 482,500 Ks · 1 item out · no receipts with you"
    assert told["time"] == "6:00 PM" and set(told) == {"id", "line", "warning", "time", "notes", "expires"}
    assert told["expires"] == f"{TODAY + timedelta(days=1)} 09:00:00"  # 27 Nov 2026: kept until the next opening time
    # 24 Nov 2026: the last USB backup (none here: a warning), and no shop backup phone added: no line for it
    assert told["notes"] == [{"text": "No USB backup yet: take one tonight", "warn": True}]
    started = clock.monotonic()
    assert wait(app, told["id"], timeout=0.6)["summary"] is None  # it has it: nothing more, it waits its time
    assert clock.monotonic() - started >= 0.5


def test_a_phone_offline_at_closing_time_gets_it_when_it_connects_that_day(shop):
    app = add_app(shop)
    redeem(shop, loan(shop, "W-1"))
    at(shop, 18, 0)
    summary = shop.store.check_closing()  # no phone connected now
    assert not summary_rows(shop)
    at(shop, 19, 40)  # the phone is back on the shop Wi-Fi
    told = wait(app)["summary"]
    assert told["id"] == summary.id and told["time"] == "6:00 PM"
    assert not summary_rows(shop)  # sent, but not logged until the phone says it has it
    assert wait(app, told["id"])["summary"] is None  # its next wait says so
    [row] = summary_rows(shop)
    assert row.at == "2026-10-21 19:40:00"  # when it got it
    assert log_cells(row)[3].text == (
        "Sent to Boss's Samsung: Today: collected 482,500 Ks · 1 item out · no receipts with you"
        " · 1 item to fetch not marked Done (made at 6:00 PM)")
    assert wait(app, 0)["summary"]["id"] == told["id"]  # it asks again (it lost what it had): sent again,
    wait(app, told["id"])
    assert len(summary_rows(shop)) == 1  # ... but logged once
    at(shop, 8, 0, TODAY + timedelta(days=1))  # the next morning: never yesterday's
    assert wait(app, 0)["summary"] is None
    redmi = add_app(shop, "Boss's Redmi")
    wait(redmi, told["id"])  # yesterday's, said the next day: not logged as got today
    assert len(summary_rows(shop)) == 1


def test_each_phone_gets_it_once_and_history_says_which_and_when(shop):
    app, other = add_app(shop), add_app(shop, "Boss's Redmi")
    redeem(shop, loan(shop, "W-1"))
    at(shop, 18, 0)
    shop.store.check_closing()
    at(shop, 18, 1)
    told = wait(app)["summary"]
    wait(app, told["id"])
    at(shop, 18, 5)
    assert wait(other)["summary"] == told
    wait(other, told["id"])
    wait(app, told["id"])
    rows = summary_rows(shop)
    assert [(e.at, e.old_value, e.loan_id) for e in rows] == [
        ("2026-10-21 18:05:00", "sent", None), ("2026-10-21 18:01:00", "sent", None)]
    assert [log_cells(e)[2].text for e in rows] == ["Closing summary"] * 2
    events = [e for e in day_events(shop.repo, TODAY)
              if e.kind is EventKind.ADMIN and e.changes[0].what == SUMMARY_LOG]
    lines = [s.change_text(c.what, c.old_value, c.new_value) for e in events for c in e.changes]
    assert lines == [
        "Closing summary: Sent to Boss's Samsung: Today: collected 482,500 Ks · 1 item out · no receipts with you"
        " · 1 item to fetch not marked Done (made at 6:00 PM)",
        "Closing summary: Sent to Boss's Redmi: Today: collected 482,500 Ks · 1 item out · no receipts with you"
        " · 1 item to fetch not marked Done (made at 6:00 PM)",
    ]
    assert [e.at.strftime("%H:%M") for e in events] == ["18:01", "18:05"]
    assert not shop.repo.audit_entries(boss_oks_only=True)  # not a boss's OK


def test_a_phone_that_never_says_it_has_it_is_not_logged(shop):
    """It went out of reach as the answer went (the boss left the shop): not in History."""
    app = add_app(shop)
    at(shop, 18, 0)
    shop.store.check_closing()
    told = wait(app)["summary"]
    assert told is not None and not summary_rows(shop)
    at(shop, 18, 30)
    wait(app, 0)  # back that evening, it hadn't got it: sent again; then it has it
    wait(app, told["id"])
    assert [e.at for e in summary_rows(shop)] == ["2026-10-21 18:30:00"]
    other = add_app(shop, "Boss's Redmi")
    assert wait(other)["summary"] == told  # sent to the Redmi at 6:30 PM, which then goes out of reach
    wait(other, told["id"] + 5)  # an id it can't have: nothing logged
    at(shop, 18, 40)
    shop.window.close()  # the app closes: the Redmi's went earlier and was never confirmed: not logged
    assert [e.at for e in summary_rows(shop)] == ["2026-10-21 18:30:00"]


def test_an_older_boss_ok_gets_no_summary(shop):
    app = add_app(shop)
    at(shop, 18, 0)
    shop.store.check_closing()
    status, data = app.call("GET", "/app/wait?timeout=0")  # Boss OK 0.2.3 doesn't ask for it
    assert status == 200 and "summary" not in data
    assert not summary_rows(shop)
    assert app.call("GET", "/app/hello")[1]["api"] == 5
    assert app.call("GET", "/app/today", token=None)[0] == 403  # only an added phone
    assert app.call("GET", "/app/wait?summary=0&timeout=0", token=None)[0] == 403


def test_the_pc_app_closed_early_sends_it_as_it_closes(tmp_path, qapp):
    from helpers import Shop

    shop = Shop(tmp_path, qapp)
    try:
        app = add_app(shop)
        redeem(shop, loan(shop, "W-1"))
        at(shop, 15, 0)  # before closing time
        answer = {}
        thread = threading.Thread(target=lambda: answer.update(reply=wait(app, 0, timeout=20), at=clock.monotonic()))
        thread.start()
        clock.sleep(0.3)
        started = clock.monotonic()
        shop.window.close()  # staff close the PC app at 3:00 PM
        thread.join(10)
        assert answer["at"] - started < 3
        told = answer["reply"]["summary"]
        assert told["line"] == "Today: collected 482,500 Ks · 1 item out · no receipts with you"
        summary = shop.repo.latest_closing_summary(TODAY)
        assert summary.why == SUMMARY_APP_CLOSING and summary.made_at == "2026-10-21 15:00:00"
        [row] = summary_rows(shop, 1)
        assert s.closing_log_text(row.old_value, row.new_value).endswith("(made at 3:00 PM, as the PC app closed)")
    finally:
        shop.close()


def test_opened_again_the_same_day_it_arrives_then_and_at_closing_time_only_if_out_of_date(tmp_path, qapp):
    from helpers import Shop

    shop = Shop(tmp_path, qapp)
    app = add_app(shop)
    redeem(shop, loan(shop, "W-1"))
    at(shop, 15, 0)
    shop.close()  # closed early with no phone connected: made, not sent yet
    shop = Shop(tmp_path, qapp)  # opened again the same day
    try:
        at(shop, 15, 30)
        shop.phones.start_if_phones()
        app.port = shop.phones.server.port
        told = wait(app)["summary"]
        assert told["time"] == "3:00 PM"  # the phone connects again that day: it arrives
        page = today_page(app)
        assert page["summary"] == "Closing summary sent at 3:00 PM, as the PC app closed."
        at(shop, 18, 0)
        assert shop.store.check_closing() is None  # nothing changed since: not again
        at(shop, 18, 10)
        second = redeem(shop, loan(shop, "W-2", 300_000)).transaction.total_paid
        at(shop, 18, 15)
        later = shop.store.check_closing()  # the early one is out of date: a new one at closing time
        assert later.why == SUMMARY_AT_CLOSING_TIME and later.figures.items_out == 2
        assert wait(app, told["id"])["summary"]["line"] == (
            f"Today: collected {482_500 + second:,} Ks · 2 items out · no receipts with you")
    finally:
        shop.close()


def test_migration_17_adds_the_summaries_to_an_older_database(tmp_path):
    path = tmp_path / "shop.db"
    conn = db.connect(path)
    db.drop_copy_triggers(conn)  # and before 0.3.0 (migration 18)
    conn.execute("DROP TABLE copy_changes")
    conn.execute("DROP TABLE copy_phones")
    conn.execute("DROP TABLE closing_summary_phones")
    conn.execute("DROP TABLE closing_summaries")
    conn.execute("ALTER TABLE transactions DROP COLUMN paper_entered_at")  # before migration 20
    conn.execute("ALTER TABLE transactions DROP COLUMN paper_ok")
    conn.execute("ALTER TABLE transactions DROP COLUMN paper_ok_by")
    conn.execute("ALTER TABLE transactions DROP COLUMN cancelled_at")  # before migration 19
    conn.execute("ALTER TABLE transactions DROP COLUMN cancel_reason")
    conn.execute("UPDATE settings SET value = '16' WHERE key = 'schema_version'")
    conn.close()
    conn = db.connect(path)
    try:
        assert db.schema_version(conn) == db.SCHEMA_VERSION == 21
        assert conn.execute("SELECT COUNT(*) FROM closing_summaries").fetchone()[0] == 0
    finally:
        conn.close()


def test_a_typed_closing_time_is_read_carefully():
    read = closing.parse_time
    assert [read(t) for t in ("6:00 PM", "6 pm", "6:30pm", "18:00", "6.30 p.m.", "12 pm", "12 am", "0:30")] == [
        time(18), time(18), time(18, 30), time(18), time(18, 30), time(12), time(0), time(0, 30)]
    assert [read(t) for t in ("6:00", "6", "24:00", "6:75 pm", "13 pm", "", "six")] == [None] * 7  # morning or evening?


def test_the_phones_summary_is_never_a_password_or_more_than_its_line(shop):
    """What the buzz gets: the line, the warning, the time and an id. No names."""
    app = add_app(shop)
    redeem(shop, loan(shop, "W-1"))
    at(shop, 18, 0)
    shop.store.check_closing()
    told = wait(app)["summary"]
    assert "ဦးအောင်ကျော်" not in str(told) and PASSWORD not in str(told)
    page = today_page(app)
    assert "ဦးအောင်ကျော်" not in str(page)
    assert set(page) == {"today", "collected", "nothing", "items_out", "with_boss", "not_done", "open_counts", "line",
                         "warning", "closing_time", "sent", "summary", "changed", "said", "notes"}
    assert SoftApp  # the pretend app is the one helpers.add_app made
