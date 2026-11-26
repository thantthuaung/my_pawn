# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The Boss OK app, the laptop's side (PHONE_APP_PLAN.md, B1; spec 6.12), with a pretend app
(helpers.SoftApp) that does what the real one does: it reads Admin's QR code, trusts the
laptop only by its key's pin (no certificate authority, name or address), keeps its own
key and signs with it. And: the change log's "Boss's OKs only", and the phone link stops
with the last phone."""
import ssl
import threading
import time

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from helpers import LAPTOP_ADDRESS, PASSWORD, TODAY, Pinned, SoftApp, add_app, app_call, b64u, unb64u, visible_texts
from test_phones_app import phone_rows, phones_section

from pawnshop import calc
from pawnshop.phone.signin import HISTORY, REQUEST_SECONDS, SigninError, app_add_message, request_kind
from pawnshop.repo import ItemType, NewLoan
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells
from pawnshop.ui.widgets import Chip


def waiting(app: SoftApp) -> list[dict]:
    status, data = app.call("GET", "/app/requests")
    assert status == 200, data
    return data["requests"]


# ============================================================== adding


def test_the_app_is_added_with_admins_qr_code_and_its_own_key(shop):
    section = phones_section(shop)
    section.add_button.click()
    section.first_password.setText(PASSWORD)
    section.first_button.click()  # the first phone: the boss password once
    qr = section.add_qr_text
    service = shop.phones
    # The app reads the one-time code, the laptop key's pin, the laptop's addresses and the port.
    code = qr.split("#")[0].rsplit("/add/", 1)[1]
    assert qr.split("#")[0] == f"https://{LAPTOP_ADDRESS}:{service.server.port}/add/{code}"
    app = SoftApp()
    assert app.scan(qr) == code
    assert app.pin == service.certs().laptop_pin and LAPTOP_ADDRESS in app.addresses
    assert app.port == service.server.port
    assert app.call("GET", "/app/hello", token=None)[1]["app"] == "pawnshop"  # how B2 finds the laptop

    status, data = app.call("POST", "/app/add", app.add_body(code), token=None)
    assert status == 200 and data["phone"] == "Boss's Samsung" and data["token"]
    app.token = data["token"]
    section._watch_adding()
    assert section.result.text() == "Added: Boss's Samsung, in the Boss OK app." and not section.add_box.isVisible()
    [row] = section.phone_rows
    assert [chip.text() for chip in row.findChildren(Chip)] == ["Approval phone", "Fingerprint or PIN"]
    other = SoftApp("Another")  # a code works once
    other.scan(qr)
    assert other.call("POST", "/app/add", other.add_body(code), token=None)[0] == 400
    assert phone_rows(shop.repo)[-1] == ("added", {"phone": "Boss's Samsung", "way": "app", "kind": "approval"})
    assert log_cells(shop.repo.audit_entries()[0])[3].text == "Added Boss's Samsung (Boss OK app) as an approval phone"


def test_the_app_must_prove_its_key_and_a_code_runs_out(shop):
    signin = shop.phones.signin
    code = signin.new_add_code()
    app, stranger = SoftApp(), SoftApp()
    with pytest.raises(SigninError, match="did not sign the code"):  # another key's proof
        signin.add_app(code, "Boss's Samsung", app.public, stranger.sign(app_add_message(code)))
    rsa_key = rsa.generate_private_key(public_exponent=65537, key_size=2048).public_key()
    with pytest.raises(SigninError, match="EC P-256"):
        signin.add_app(code, "x", b64u(rsa_key.public_bytes(serialization.Encoding.DER,
                                                             serialization.PublicFormat.SubjectPublicKeyInfo)), "")
    with pytest.raises(SigninError, match="can't be read"):
        signin.add_app(code, "x", "not a key", "")
    phone, _ = signin.add_app(code, "Boss's Samsung", app.public, app.sign(app_add_message(code)))  # still good
    assert phone.app_key == app.public
    with pytest.raises(SigninError, match="run out or was used"):  # used: even with the QR still showing
        signin.add_app(code, "Twice", stranger.public, stranger.sign(app_add_message(code)))
    again = signin.new_add_code()
    with pytest.raises(SigninError, match="added already"):  # the same app twice
        signin.add_app(again, "Again", app.public, app.sign(app_add_message(again)))
    shop.phone_clock.t += 5 * 60 + 1
    with pytest.raises(SigninError, match="run out"):
        signin.add_app(again, "Late", stranger.public, stranger.sign(app_add_message(again)))
    assert [what for what, _ in phone_rows(shop.repo)] == ["add_failed", "added"]


def test_the_app_trusts_the_laptop_only_by_its_keys_pin(shop):
    app = add_app(shop)
    assert app.call("GET", "/app/hello")[0] == 200
    with pytest.raises(ssl.SSLError, match="another pin"):  # another laptop on the Wi-Fi, or a fake one
        app_call(app.port, b64u(bytes(32)), "GET", "/app/hello")


# ============================================================== approving


def test_the_app_approves_with_its_own_key_for_that_one_request(shop):
    app = add_app(shop)
    other = add_app(shop, "Boss's Redmi")
    window = shop.window
    window.tab_bar.setCurrentIndex(4)  # History asks the boss's phone
    shop.settle()
    panel = window.history_gate.lock_page.boss_ok.panel
    [request] = waiting(app)
    assert request["action"] == "Open History" and request["seconds"] == REQUEST_SECONDS
    assert unb64u(request["challenge"]) == panel.request.challenge

    wrong = dict(request, challenge=b64u(b"another request's challenge....."))
    assert app.call("POST", "/app/approve", app.approval(wrong))[0] == 400  # signed for something else
    stolen = other.approval(request)  # another phone's key, with this phone's token
    assert app.call("POST", "/app/approve", stolen)[0] == 400
    assert not window.history_gate.is_unlocked()

    status, data = app.call("POST", "/app/approve", app.approval(request))
    assert status == 200 and data["status"] == "approved"
    panel.poll()
    shop.settle()
    assert window.history_gate.is_unlocked()
    assert app.call("POST", "/app/approve", app.approval(request))[0] == 400  # once only
    rows = phone_rows(shop.repo)
    assert [what for what, _ in rows[-3:]] == ["check_failed", "check_failed", "approved"]
    assert rows[-1][1] == {"action": "Open History", "how": "the app", "phone": "Boss's Samsung"}
    texts = [log_cells(entry)[3].text for entry in shop.repo.audit_entries()[:3]]
    assert texts == [
        "Open History: approved in the Boss OK app on Boss's Samsung (fingerprint or the phone's PIN)",
        "Open History: the fingerprint check failed in the Boss OK app on Boss's Samsung",
        "Open History: the fingerprint check failed in the Boss OK app on Boss's Samsung",
    ]
    assert shop.phones.signin.phones[0].last_used is not None


def test_the_app_uses_the_password_refuses_and_changes_the_password(shop):
    app = add_app(shop)
    signin = shop.phones.signin
    request = signin.ask("Open Admin")
    for _ in range(4):
        status, data = app.call("POST", "/app/password", {"id": request.id, "password": "wrong"})
        assert status == 400 and data["error"] == "That is not the password. Try again."
    status, data = app.call("POST", "/app/password", {"id": request.id, "password": "wrong"})
    assert data["wait"] == 60  # 5 wrong in a row, counted with the PC
    shop.phone_clock.t += 61
    request = signin.ask("Open Admin")
    status, data = app.call("POST", "/app/password", {"id": request.id, "password": PASSWORD})
    assert status == 200 and data["status"] == "approved" and request.how == "password on the phone"
    request = signin.ask("Show the figures")
    assert app.call("POST", "/app/refuse", {"id": request.id}) == (200, {"status": "refused"})
    status, data = app.call("POST", "/app/change-password", {"current": PASSWORD, "new": "1", "repeat": "1"})
    assert status == 400  # the app's own rules
    status, data = app.call("POST", "/app/change-password", {"current": PASSWORD, "new": "5678", "repeat": "5678"})
    assert status == 200 and shop.phones.storage.check_password("5678")


def test_only_the_app_with_its_token_and_never_a_web_page(shop):
    app = add_app(shop)
    shop.phones.signin.ask("Open History")
    assert app.call("GET", "/app/requests", token=None)[1]["not_a_phone"] is True
    status, data = app.call("GET", "/app/requests", token="someone else's")
    assert status == 403 and "not added" in data["error"]
    origin = f"https://{LAPTOP_ADDRESS}:{app.port}"
    status, data = app.call("GET", "/app/requests", origin=origin)  # from a web page, even with the token
    assert status == 403 and data["error"] == "Only the Boss OK app"
    assert app.call("POST", "/app/refuse", {"id": "x"}, origin=origin)[0] == 403
    # The app's token as a cookie (as a web page would keep it): nothing.
    connection = Pinned(app.port, app.pin)
    connection.request("GET", "/app/requests", headers={"Cookie": f"boss_phone={app.token}"})
    assert connection.getresponse().status == 403
    connection.close()
    assert waiting(app)  # with its own token in the header: yes


def test_the_app_sees_the_boss_recent_oks(shop):
    app = add_app(shop)
    signin = shop.phones.signin
    approved = signin.ask("Open Admin")
    app.call("POST", "/app/approve", app.approval(waiting(app)[0]))
    refused = signin.ask("Show the figures")
    app.call("POST", "/app/refuse", {"id": refused.id})
    signin.ask("Open History")
    shop.phone_clock.t += REQUEST_SECONDS
    signin.asking()  # runs out
    signin.cancel(signin.ask("Change the date").id)
    status, data = app.call("GET", "/app/history")
    assert status == 200
    assert [(r["status"], r["action"], r["phone"], r["how"]) for r in data["requests"]] == [
        ("cancelled", "Change the date", "", ""),
        ("expired", "Open History", "", ""),
        ("refused", "Show the figures", "Boss's Samsung", ""),
        ("approved", "Open Admin", "Boss's Samsung", "the app"),
    ]
    assert data["requests"][0]["at"] and approved.status == "approved"
    for _ in range(HISTORY + 5):
        signin.cancel(signin.ask("Open Admin").id)
    assert len(app.call("GET", "/app/history")[1]["requests"]) == HISTORY  # the newest 20
    assert app.call("GET", "/app/history", token=None)[0] == 403


def test_the_phone_is_given_the_kind_of_request_with_no_name_or_amount(shop):
    """For the phone's lock screen and Android's own boxes (drawn in the phone's own font,
    maybe Zawgyi): only the kind of request. The full action shows inside the app."""
    app = add_app(shop)
    shop.phones.signin.ask("Turn on the special rate · W-21 · ဦးကျော်မင်း")
    [request] = waiting(app)
    assert request["action"] == "Turn on the special rate · W-21 · ဦးကျော်မင်း"
    assert request["kind"] == "Turn on the special rate"
    # Every request the PC can send: its kind never has a loan, a name or an amount in it.
    for name in dir(s):
        if name.startswith("ACTION_"):
            value = getattr(s, name)
            for text in value.values() if isinstance(value, dict) else [value]:  # one for each kind of payment
                kind = request_kind(text)
                assert not any(part in kind for part in ("{loan}", "{money}", "{total}", "{reason}", "Ks")), name


def test_the_buzz_is_told_as_soon_as_the_pc_asks(shop):
    """B3: the app waits on the laptop; it is answered the moment the PC asks for a request
    it has not seen yet, or after its time with nothing new."""
    app = add_app(shop)
    signin = shop.phones.signin
    started = time.monotonic()
    status, data = app.call("GET", "/app/wait?timeout=0.3")
    assert status == 200 and data["requests"] == [] and time.monotonic() - started >= 0.3
    request = signin.ask("Open History")
    status, data = app.call("GET", "/app/wait?timeout=5")  # waiting, not seen yet: at once
    assert [r["id"] for r in data["requests"]] == [request.id] and data["requests"][0]["challenge"]
    timer = threading.Timer(0.4, lambda: signin.ask("Open Admin"))  # the next one, while the app waits
    timer.start()
    started = time.monotonic()
    status, data = app.call("GET", f"/app/wait?seen={request.id}&timeout=5")
    timer.join()
    assert [r["action"] for r in data["requests"]] == ["Open Admin"] and 0.3 < time.monotonic() - started < 3
    assert app.call("GET", "/app/wait?timeout=0.1", token=None)[0] == 403
    assert signin.wait_for_request(app.token, timeout=999)[0] == waiting(app)  # never longer than 25 s: here at once


# ============================================================== Admin


def test_the_change_log_shows_only_the_boss_oks(shop):
    admin = shop.open_tab(3)  # an OK: Open Admin (no phone yet: not a phone row)
    app = add_app(shop)
    signin = shop.phones.signin
    request = signin.ask("Show the figures")
    app.call("POST", "/app/approve", app.approval(waiting(app)[0]))
    app.call("POST", "/app/password", {"id": signin.ask("Open History").id, "password": "wrong"})
    app.call("POST", "/app/refuse", {"id": signin.ask("Change the date").id})
    admin.show_section("log")
    section = admin.change_log
    assert not section.oks_switch.on and section.oks_switch.text() == "Boss's OKs only"
    every = len(shop.repo.audit_entries())
    assert len(section.table.rows) == every  # every change, as before
    section.oks_switch.click()
    shown = [row.data for row in section.table.rows]
    # Asking for the date cancelled Open History, still waiting after a wrong password.
    assert [(e.what, e.old_value) for e in shown] == [("phone", "refused"), ("phone", "cancelled"),
                                                      ("phone", "approved")]
    assert request.status == "approved" and every > len(shown)  # added, wrong password: not OKs
    section.oks_switch.click()
    assert len(section.table.rows) == every


def test_the_change_log_says_when_there_are_no_oks_yet(shop):
    admin = shop.open_tab(3)
    admin.show_section("log")
    admin.change_log.oks_switch.click()
    assert admin.change_log.empty.isVisible() and admin.change_log.empty.text() == "No boss's OKs yet."


def test_the_phone_link_stops_when_the_last_phone_is_removed(shop):
    service = shop.phones
    first = add_app(shop, "Boss's Samsung")
    add_app(shop, "Boss's Redmi")
    section = phones_section(shop)
    for name, running in (("Boss's Samsung", True), ("Boss's Redmi", False)):
        section.phone_rows[0].remove_button.click()
        check = section.boss_check
        assert check.what.text() == f"Remove the phone {name}"
        check.instead_button.click()
        check.password_input.setText(PASSWORD)
        check.ok_button.click()
        assert service.running is running
    with pytest.raises(OSError):  # nothing answers there now
        app_call(first.port, first.pin, "GET", "/app/hello")
    assert section.page_state.text() == s.PAGE_NOT_RUNNING
    section.add_button.click()  # Add a phone starts it again
    section.first_password.setText(PASSWORD)
    section.first_button.click()
    assert service.running and section.add_box.isVisible()


# ============================================================== Items to fetch, Look up (Boss OK 0.2.0)


def pawned(shop, day, amount, code, name="U Aung Kyaw", item_type=ItemType.NORMAL):
    [loan] = shop.repo.add_loans([NewLoan(day, code, name, "No. 12, Bogyoke Road", amount, "Gold necklace, 1 kyattha",
                                          item_type)])
    return loan


def redeem_at_counter(shop, loan):
    """Redeem at the Counter, as staff do: the Counter then says "Fetch the item"."""
    c = shop.find(loan)
    c.mode_control.buttons["redeem"].click()
    shop.collect()
    assert s.FETCH_ITEM in visible_texts(c)
    return c


def items(app):
    status, data = app.call("GET", "/app/items")
    assert status == 200, data
    return data


def test_items_to_fetch_come_from_every_redeem_once_a_phone_is_added(shop):
    from datetime import date

    from test_lost_receipts import new_case

    before = shop.add_loan(date(2026, 9, 10), 455_000, code="W-1", name="ဦးအောင်ကျော်")
    redeem_at_counter(shop, before)
    assert shop.repo.latest_fetch_buzz() == 0  # no phone yet: nothing is recorded, nothing changes
    app = add_app(shop)
    counter = shop.add_loan(date(2026, 9, 11), 300_000, code="W-2", name="ဒေါ်ခင်မာ")
    redeem_at_counter(shop, counter)
    renewed = shop.add_loan(date(2026, 9, 12), 400_000, code="W-3")
    c = shop.find(renewed)
    c.mode_control.buttons["renew"].click()
    shop.collect()  # a renewal: nothing to fetch
    counted = pawned(shop, date(2026, 9, 13), 1_500_000, "W-4", item_type=ItemType.SMALL_BOX)
    c = shop.find(counted)
    c.mode_control.buttons["redeem"].click()
    c.send_button.click()
    shop.settle()
    # 0.2.3: sent to count, it shows at once, counting
    assert [(line["code"], line["state"]) for line in items(app)["items"]] == [("W-4", "counting"), ("W-2", "paid")]
    [card] = [card for card in c.count_strip.cards if card.counted_button is not None]
    card.counted_button.click()
    shop.settle()
    lost = pawned(shop, date(2026, 9, 14), 455_000, "W-5", item_type=ItemType.PACKAGE)
    case = shop.repo.open_lost_case(new_case(loan=lost.id), today=TODAY)
    total = shop.repo.quote_redeem(shop.repo.get_loan(lost.id), TODAY).total
    shop.repo.redeem_without_receipt(case.id, today=TODAY, expected_total=total, proof_checked=True)
    data = items(app)
    assert [(line["code"], line["type"], line["done"], line["earlier"], line["state"]) for line in data["items"]] == [
        ("W-5", "Package", False, False, "paid"), ("W-4", "Small box", False, False, "paid"),
        ("W-2", "Normal", False, False, "paid"),
    ]  # newest first, and only the item number, its type and its state
    assert data["latest"] == shop.repo.latest_fetch_buzz() == 3 and data["today"] == "Wed 21 Oct 2026"
    assert set(data["items"][0]) == {"id", "code", "type", "type_key", "state", "done", "earlier", "day", "time"}  # no name, no amount
    assert [(line["type_key"], line["time"]) for line in data["items"]] == [
        ("package", "10:00 AM"), ("small_box", "10:00 AM"), ("normal", "10:00 AM")]  # the tag's colour; when it came out
    assert app.call("GET", "/app/items", token=None)[0] == 403


def test_an_item_shows_everything_and_done_shows_on_every_phone(shop):
    from datetime import date

    app, other = add_app(shop, "Boss's Samsung"), add_app(shop, "Boss's Redmi")
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="W-1", name="ဦးမြ")
    redeem_at_counter(shop, loan)
    [line] = items(app)["items"]
    status, item = app.call("GET", f"/app/items/{line['id']}")
    quote = shop.repo.quote_redeem(loan, TODAY)
    assert status == 200 and item == {
        "id": line["id"], "code": "W-1", "type": "Normal", "type_key": "normal", "description": loan.description, "name": "ဦးမြ",
        "address": loan.address, "paid": "482,500", "loan": "455,000", "interest": "27,500",
        "came_out": "21 Oct 2026 · 10:00 AM", "done": False, "done_by": "", "done_at": "",
        "state": "paid", "count": 0, "paid_at": "21 Oct 2026 · 10:00 AM", "cancelled_at": "",
    }
    assert quote.total == 482_500
    status, done = app.call("POST", "/app/items/done", {"id": line["id"], "done": True})
    assert status == 200 and done["done"] and done["done_by"] == "Boss's Samsung"
    assert items(other)["items"][0]["done"] is True  # the other phone sees it at once
    app.call("POST", "/app/items/done", {"id": line["id"], "done": True})  # again: nothing more
    status, undone = other.call("POST", "/app/items/done", {"id": line["id"], "done": False})
    assert status == 200 and not undone["done"] and items(app)["items"][0]["done"] is False
    rows = [e for e in shop.repo.audit_entries() if e.what == "fetch"]
    assert [(e.old_value, e.loan_id) for e in rows] == [("not_done", loan.id), ("done", loan.id)]
    assert [log_cells(e)[2].text for e in rows] == ["Item to fetch"] * 2
    assert [log_cells(e)[3].text for e in rows] == [
        "W-1 · Normal: not done after all (undone on Boss's Redmi)", "W-1 · Normal: done on Boss's Samsung",
    ]
    assert s.change_text("fetch", "done", rows[1].new_value) == "Item to fetch: W-1 · Normal: done on Boss's Samsung"
    assert app.call("GET", "/app/items/999")[0] == 400
    assert app.call("POST", "/app/items/done", {"id": line["id"]}, token=None)[0] == 403
    assert not shop.repo.audit_entries(boss_oks_only=True)  # not a boss's OK


def test_a_new_day_keeps_only_what_is_not_done(shop):
    from datetime import date, timedelta

    app = add_app(shop)
    yesterday = TODAY - timedelta(days=1)
    repo = shop.repo
    for code, day in (("W-1", yesterday), ("W-2", yesterday), ("W-3", TODAY), ("W-4", TODAY)):
        loan = shop.add_loan(date(2026, 9, 10), 300_000, code=code)
        repo.redeem(loan.id, today=day, expected_total=repo.quote_redeem(loan, day).total)
    data = items(app)
    first = next(line for line in data["items"] if line["code"] == "W-1")
    app.call("POST", "/app/items/done", {"id": first["id"], "done": True})
    lines = items(app)["items"]
    assert [(line["code"], line["earlier"], line["day"]) for line in lines] == [
        ("W-2", True, "20 Oct 2026"),  # not done from before: at the top until it is done
        ("W-4", False, "21 Oct 2026"), ("W-3", False, "21 Oct 2026"),
    ]


def test_the_buzz_is_told_as_soon_as_an_item_comes(shop):
    from datetime import date

    app = add_app(shop)
    status, data = app.call("GET", "/app/wait?timeout=0")
    assert data["items"] == {"latest": 0, "new": []}  # where the buzz starts: no buzz for old items
    loan = pawned(shop, date(2026, 9, 10), 455_000, "W-1", item_type=ItemType.SMALL_BOX)
    answer = {}
    thread = threading.Thread(target=lambda: answer.update(
        reply=app.call("GET", "/app/wait?items=0&timeout=5"), at=time.monotonic()))
    started = time.monotonic()
    thread.start()
    time.sleep(0.3)
    shop.repo.redeem(loan.id, today=TODAY, expected_total=shop.repo.quote_redeem(loan, TODAY).total)
    thread.join(10)
    status, data = answer["reply"]
    assert status == 200 and answer["at"] - started < 2.5
    assert data["items"]["latest"] == 1
    assert data["items"]["new"] == [{"id": 1, "code": "W-1", "type": "Small box", "type_key": "small_box", "state": "paid"}]
    started = time.monotonic()
    status, data = app.call("GET", "/app/wait?items=1&timeout=0.6")  # nothing new: it waits its time
    assert data["items"]["new"] == [] and time.monotonic() - started >= 0.6


def test_look_up_a_loan_by_its_item_number(shop):
    from datetime import date

    app = add_app(shop)
    loan = shop.add_loan(date(2026, 9, 10), 455_000, code="W-1", name="ဦးကျော်မင်း")
    rows = len(shop.repo.audit_entries())
    for typed in ("W-1", "w1", "w 1", "1"):
        status, data = app.call("GET", f"/app/lookup?code={typed.replace(' ', '%20')}")
        assert status == 200 and data["found"] and data["code"] == "W-1", typed
    quote = shop.repo.quote_redeem(loan, TODAY)  # worked out as the Counter does
    assert data == {
        "found": True, "id": loan.id, "code": "W-1", "type": "Normal", "type_key": "normal", "name": "ဦးကျော်မင်း",
        "address": loan.address, "description": loan.description, "pawn_date": "10 Sep 2026", "original": "455,000",
        "amount": "455,000", "rate": "3%", "status": "Active", "active": True, "notes": [], "tag": "Active",
        "tag_key": "active", "extra": [], "forfeit": calc.format_date(loan.forfeit_date), "closed": "",
        "total": "482,500", "interest": "27,500", "months": "2 months",
    }
    assert quote.total == 482_500
    assert app.call("GET", "/app/lookup?code=999")[1] == {"found": False, "code": "W-999"}
    c = shop.find(loan)  # the receipt with the boss, and the special rate: as the Counter says
    c.mode_control.buttons["renew"].click()
    shop.collect()
    shop.repo.set_special_rate(loan.id, True, "Test")
    assert len(shop.repo.audit_entries()) > rows
    rows = len(shop.repo.audit_entries())
    data = app.call("GET", "/app/lookup?code=W-1")[1]
    assert data["notes"] == ["Receipt with boss"] and data["rate"] == "Special 2.5%"
    assert (data["tag"], data["tag_key"], data["extra"]) == ("Receipt with boss", "with_boss", [])  # 0.2.3
    assert app.call("GET", "/app/lookup?code=W-1", token=None)[0] == 403
    assert len(shop.repo.audit_entries()) == rows  # looking up saves nothing
    assert shop.repo.latest_fetch_buzz() == 0


def sent_to_count(shop, loan):
    """The Counter: Redeem → Send to count, as staff do."""
    c = shop.find(loan)
    c.mode_control.buttons["redeem"].click()
    c.send_button.click()
    shop.settle()
    [card] = [card for card in c.count_strip.cards if card.job.loan_id == loan.id]
    return c, card


def test_an_item_shows_at_send_to_count_and_turns_paid_in_the_same_place(shop):
    """Boss OK 0.2.3: Send to count on a Redeem puts the item in the list at once, Counting;
    Counted ✓ turns the same line Paid, in the same place (the order never changes); a Redeem
    collected straight away is Paid. Done works in every state. The buzz: when an item shows,
    not when it turns paid."""
    from datetime import date

    app = add_app(shop)
    first = pawned(shop, date(2026, 9, 10), 1_500_000, "W-1", name="ကိုအောင်အောင်")
    second = pawned(shop, date(2026, 9, 11), 455_000, "W-2")
    start = app.call("GET", "/app/wait?timeout=0")[1]["items"]["latest"]
    c, card = sent_to_count(shop, first)
    status, data = app.call("GET", f"/app/wait?items={start}&timeout=2")  # the buzz, at once
    assert [(line["code"], line["state"]) for line in data["items"]["new"]] == [("W-1", "counting")]
    told = data["items"]["latest"]
    redeem_at_counter(shop, second)  # collected straight away: paid
    lines = items(app)["items"]
    assert [(line["code"], line["state"]) for line in lines] == [("W-2", "paid"), ("W-1", "counting")]
    counting = lines[1]
    status, item = app.call("GET", f"/app/items/{counting['id']}")
    quote = shop.repo.quote_redeem(first, TODAY)
    assert (item["state"], item["count"], item["paid"], item["loan"], item["interest"], item["paid_at"]) == (
        "counting", card.job.job_number, calc.format_ks(quote.total), "1,500,000",
        calc.format_ks(quote.interest.collected), "")
    assert item["came_out"] == "21 Oct 2026 · 10:00 AM"  # counting since
    assert app.call("POST", "/app/items/done", {"id": counting["id"], "done": True})[1]["done"]  # Done while counting

    told = app.call("GET", f"/app/wait?items={told}&timeout=0")[1]["items"]["latest"]
    card.counted_button.click()
    shop.settle()
    lines = items(app)["items"]
    assert [(line["id"], line["code"], line["state"], line["done"]) for line in lines] == [
        (lines[0]["id"], "W-2", "paid", False), (counting["id"], "W-1", "paid", True)]  # the same line, the same place
    started = time.monotonic()
    status, data = app.call("GET", f"/app/wait?items={told}&timeout=0.6")
    assert data["items"]["new"] == [] and time.monotonic() - started >= 0.6  # paid: no buzz
    item = app.call("GET", f"/app/items/{counting['id']}")[1]
    tx_id = shop.conn.execute("SELECT transaction_id FROM fetch_items WHERE id = ?", (counting["id"],)).fetchone()[0]
    tx = shop.repo.get_transaction(tx_id)
    assert (item["state"], item["paid"], item["paid_at"]) == ("paid", calc.format_ks(tx.total_paid), "21 Oct 2026 · 10:00 AM")
    assert tx.type.value == "redeem" and item["count"] == card.job.job_number
    assert shop.repo.latest_fetch_buzz() == 2  # two buzzes: W-1 and W-2, none for paid


def test_a_cancelled_count_turns_its_item_red_put_back(shop):
    """Boss OK 0.2.3: Cancel on a count: the line turns Cancelled (put it back), buzzed again,
    not done any more even if it was fetched; Put back (done) is in the change log."""
    from datetime import date

    from pawnshop.ui.admin import log_cells

    app = add_app(shop)
    loan = pawned(shop, date(2026, 9, 10), 455_000, "W-1")
    c, card = sent_to_count(shop, loan)
    [line] = items(app)["items"]
    app.call("POST", "/app/items/done", {"id": line["id"], "done": True})  # already fetched
    told = app.call("GET", "/app/wait?timeout=0")[1]["items"]["latest"]
    card.cancel_button.click()
    shop.settle()
    status, data = app.call("GET", f"/app/wait?items={told}&timeout=2")  # buzzed again, at once
    assert [(new["id"], new["state"]) for new in data["items"]["new"]] == [(line["id"], "cancelled")]
    [again] = items(app)["items"]
    assert (again["id"], again["state"], again["done"]) == (line["id"], "cancelled", False)  # Put back is left to do
    item = app.call("GET", f"/app/items/{line['id']}")[1]
    assert item["state"] == "cancelled" and item["cancelled_at"] == "21 Oct 2026 · 10:00 AM" and item["paid_at"] == ""
    assert shop.repo.get_loan(loan.id).status.value == "active"  # nothing was paid
    status, done = app.call("POST", "/app/items/done", {"id": line["id"], "done": True})  # Put back
    assert status == 200 and done["done"] and done["state"] == "cancelled"
    rows = [e for e in shop.repo.audit_entries() if e.what == "fetch"]
    assert [e.old_value for e in rows] == ["put_back", "done"]
    assert log_cells(rows[0])[3].text == "W-1 · Normal: put back on Boss's Samsung (its count was cancelled)"
    # A renewal sent to count is not an item to fetch
    from pawnshop.repo import TxType

    other = pawned(shop, date(2026, 9, 11), 300_000, "W-2")
    quote = shop.repo.quote_renew(other, TODAY, 1)
    shop.repo.send_to_count(other.id, TxType.RENEW, today=TODAY, expected_total=quote.total, months_paid=1)
    assert [line["code"] for line in items(app)["items"]] == ["W-1"]


def test_no_phone_no_item_at_send_to_count(shop):
    from datetime import date

    loan = pawned(shop, date(2026, 9, 10), 455_000, "W-1")
    c, card = sent_to_count(shop, loan)
    assert shop.repo.latest_fetch_buzz() == 0
    card.counted_button.click()
    shop.settle()
    assert shop.repo.latest_fetch_buzz() == 0  # nothing recorded, as before


def test_look_up_loans_by_the_receipts_first_line(shop):
    """Boss OK 0.2.3: as the Counter's search, the date and the amount, or the date alone for
    every loan from that day, in the order entered; each a short line with its status as a
    tag; then one of them by its id, as Look up shows it. Read-only."""
    from datetime import date

    from test_lost_receipts import new_case

    app = add_app(shop)
    day = date(2026, 9, 10)
    first = shop.add_loan(day, 455_000, code="W-1", name="ဦးအောင်ကျော်")
    second = shop.add_loan(day, 455_000, code="W-2", name="ဒေါ်ခင်မာ")
    done = pawned(shop, day, 300_000, "W-3", item_type=ItemType.SMALL_BOX)
    lost = pawned(shop, day, 600_000, "W-4", name="ဦးမြ", item_type=ItemType.PACKAGE)
    shop.add_loan(date(2026, 9, 11), 455_000, code="W-5")  # another day: never
    repo = shop.repo
    repo.redeem(done.id, today=TODAY, expected_total=repo.quote_redeem(done, TODAY).total)
    case = repo.open_lost_case(new_case(loan=lost.id), today=TODAY)
    c = shop.find(second)  # the receipt with the boss
    c.mode_control.buttons["renew"].click()
    shop.collect()
    rows = len(repo.audit_entries())

    status, data = app.call("GET", "/app/find?date=2026-09-10&amount=455,000")
    assert status == 200 and data["matches"] == "2 loans match 10 Sep 2026 · 455,000"
    assert data["loans"] == [
        {"id": first.id, "code": "W-1", "type": "Normal", "type_key": "normal", "name": "ဦးအောင်ကျော်",
         "amount": "455,000", "tag": "Active", "tag_key": "active"},
        {"id": second.id, "code": "W-2", "type": "Normal", "type_key": "normal", "name": "ဒေါ်ခင်မာ",
         "amount": "455,000", "tag": "Receipt with boss", "tag_key": "with_boss"},
    ]
    data = app.call("GET", "/app/find?date=2026-09-10")[1]  # the date alone: every loan from that day
    assert data["matches"] == "4 loans match 10 Sep 2026 · any amount"
    assert [(line["code"], line["amount"], line["tag"], line["tag_key"]) for line in data["loans"]] == [
        ("W-1", "455,000", "Active", "active"), ("W-2", "455,000", "Receipt with boss", "with_boss"),
        ("W-3", "300,000", "Done", "done"), ("W-4", "600,000", "Receipt reported lost", "lost"),
    ]
    assert app.call("GET", "/app/find?date=2026-09-10&amount=")[1]["loans"] == data["loans"]

    status, none = app.call("GET", "/app/find?date=2026-09-10&amount=999000")
    assert status == 200 and none["loans"] == [] and none["matches"] == ""
    assert (none["problem"], none["hint"]) == (
        "No loan found for 10 Sep 2026 and 999,000.", "Check the date and amount on the first line of the receipt.")
    none = app.call("GET", "/app/find?date=2026-09-12")[1]
    assert (none["problem"], none["hint"]) == (
        "No loan found for 12 Sep 2026.", "Check the date on the first line of the receipt.")
    for bad in ("/app/find?date=10%20Sep&amount=455000", "/app/find?date=2026-09-10&amount=abc",
                "/app/find?date=2026-09-10&amount=0"):
        assert app.call("GET", bad)[0] == 400, bad
    assert app.call("GET", "/app/find?date=2026-09-10", token=None)[0] == 403

    status, one = app.call("GET", f"/app/loans/{lost.id}")  # one of them: as Look up by its item number
    assert status == 200 and one == app.call("GET", "/app/lookup?code=W-4")[1]
    assert one["found"] and (one["code"], one["name"], one["type_key"]) == ("W-4", "ဦးမြ", "package")
    assert (one["tag"], one["tag_key"]) == ("Receipt reported lost", "lost")
    assert one["extra"] == [f"Lost-receipt case {case.number}"]  # what the tag leaves out
    gone = app.call("GET", f"/app/loans/{done.id}")[1]
    assert (gone["tag"], gone["tag_key"], gone["closed"]) == ("Done", "done", "21 Oct 2026") and "total" not in gone
    assert app.call("GET", "/app/loans/9999")[1] == {"found": False, "code": ""}
    assert app.call("GET", f"/app/loans/{first.id}", token=None)[0] == 403
    assert len(repo.audit_entries()) == rows  # looking up saves nothing


def test_look_up_says_when_a_first_line_is_from_before_the_app(shop):
    from datetime import date

    app = add_app(shop)
    shop.add_loan(date(2026, 9, 10), 455_000, code="W-1")
    shop.repo.set_go_live_date(date(2026, 9, 1), today=TODAY, reason="Test")
    data = app.call("GET", "/app/find?date=2026-08-20&amount=455000")[1]
    assert data["loans"] == [] and data["problem"] == (
        "This receipt is from before the app started on 1 Sep 2026. Use the paper book.") and data["hint"] == ""


def test_the_list_is_kept_by_the_laptop_through_a_restart(tmp_path, qapp):
    from datetime import date

    from helpers import Shop

    first = Shop(tmp_path, qapp)
    app = add_app(first)
    loan = first.add_loan(date(2026, 9, 10), 455_000, code="W-1")
    first.repo.redeem(loan.id, today=TODAY, expected_total=first.repo.quote_redeem(loan, TODAY).total)
    first.close()
    again = Shop(tmp_path, qapp)
    try:
        again.phones.start_if_phones()
        app.port = again.phones.server.port  # (a new free port in the tests)
        assert [line["code"] for line in items(app)["items"]] == ["W-1"]
    finally:
        again.close()


def test_migration_16_keeps_the_items_so_far_as_paid(tmp_path):
    """Boss OK 0.2.3's records (migration 16): the items already in a database stay, each a
    paid redeem, in their order, done or not as they were."""
    from datetime import date, datetime

    from pawnshop import db
    from pawnshop.repo import Repo

    path = tmp_path / "shop.db"
    conn = db.connect(path)
    repo = Repo(conn, now=lambda: datetime(2026, 10, 21, 10, 0))
    loans = repo.add_loans([NewLoan(date(2026, 9, 10), f"W-{n}", "U Aung Kyaw", "Bogyoke Road", 455_000, "Gold ring",
                                    ItemType.NORMAL) for n in (1, 2)])
    tx_ids = [repo.redeem(loan.id, today=TODAY, expected_total=repo.quote_redeem(loan, TODAY).total).transaction.id
              for loan in loans]
    db.drop_copy_triggers(conn)  # before 0.3.0 (migration 18)
    conn.execute("DROP TABLE copy_changes")
    conn.execute("DROP TABLE copy_phones")
    conn.execute("DROP TABLE closing_summary_phones")  # before 0.2.4 (migration 17)
    conn.execute("DROP TABLE closing_summaries")
    conn.execute("DROP TABLE fetch_items")  # back to version 15's table, with two items, one done
    conn.execute("""CREATE TABLE fetch_items (id INTEGER PRIMARY KEY, transaction_id INTEGER NOT NULL UNIQUE
                    REFERENCES transactions (id), business_date TEXT NOT NULL, came_out_at TEXT NOT NULL,
                    done_at TEXT, done_by TEXT)""")
    conn.execute("INSERT INTO fetch_items VALUES (1, ?, '2026-10-21', '2026-10-21 09:00:00', NULL, NULL)", (tx_ids[0],))
    conn.execute("INSERT INTO fetch_items VALUES (2, ?, '2026-10-21', '2026-10-21 09:30:00', '2026-10-21 09:40:00',"
                 " 'Boss''s Samsung')", (tx_ids[1],))
    conn.execute("ALTER TABLE transactions DROP COLUMN paper_entered_at")  # before migration 20
    conn.execute("ALTER TABLE transactions DROP COLUMN paper_ok")
    conn.execute("ALTER TABLE transactions DROP COLUMN paper_ok_by")
    conn.execute("ALTER TABLE transactions DROP COLUMN cancelled_at")  # before migration 19
    conn.execute("ALTER TABLE transactions DROP COLUMN cancel_reason")
    conn.execute("UPDATE settings SET value = '15' WHERE key = 'schema_version'")
    conn.close()

    conn = db.connect(path)  # upgraded as it opens
    try:
        assert db.schema_version(conn) == db.SCHEMA_VERSION == 20
        repo = Repo(conn, now=lambda: datetime(2026, 10, 21, 10, 0))
        kept = repo.fetch_items(TODAY)
        assert [(i.id, i.item_code, i.state, i.paid_at, i.done, i.done_by) for i in kept] == [
            (2, "W-2", "paid", "2026-10-21 09:30:00", True, "Boss's Samsung"),
            (1, "W-1", "paid", "2026-10-21 09:00:00", False, None),
        ]
        assert repo.latest_fetch_buzz() == 2 and [i.id for i in repo.fetch_items_after(1)] == [2]
    finally:
        conn.close()
