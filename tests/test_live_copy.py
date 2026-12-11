# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Boss OK 0.3.0, stage 1: the PC's side of the boss's phones' live copy (spec 6.12).

Every row written gets a running change number, whatever wrote it; a phone gets the changed
rows by their ids (the same change twice changes nothing), a fresh full copy when it must,
and a fingerprint to check it against. Secrets never leave the PC. `live_copy.Mirror` stands
in for the phone's copy."""
import gzip
import json
from pathlib import Path
import threading
import time
from datetime import date, timedelta
from urllib.parse import quote

import pytest
from helpers import PASSWORD, TODAY, add_app

from pawnshop import backup, db, live_copy, security
from pawnshop.live_copy import CopyError, Mirror
from pawnshop.repo import COPY_LOG, PHONE_KEYS, REMEMBERED_SETTINGS, ItemType, NewLoan, TxType
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells


def loan(shop, code, amount=455_000, pawned=date(2026, 9, 10)):
    [made] = shop.repo.add_loans([NewLoan(pawned, code, "ဦးအောင်ကျော်", "No. 12, Bogyoke Road", amount, "Gold ring",
                                          ItemType.NORMAL)])
    return made


def redeem(shop, made, day=TODAY):
    repo = shop.repo
    return repo.redeem(made.id, today=day, expected_total=repo.quote_redeem(repo.get_loan(made.id), day).total)


def renew(shop, made, day=TODAY):
    repo = shop.repo
    quote = repo.quote_renew(repo.get_loan(made.id), day, 1)
    return repo.renew(made.id, today=day, months_paid=1, expected_total=quote.total)


def catch_up(conn, mirror, limit=live_copy.BATCH):
    """What a phone does: ask for the changes after its number until it has the newest."""
    for _ in range(1000):
        answer = live_copy.changes(conn, mirror.change, mirror.generation, limit)
        assert mirror.apply(answer), answer
        if answer["to"] == answer["latest"]:
            assert answer["check"] == mirror.counts()  # the quick check
            return answer
    raise AssertionError("never caught up")


def same(conn, mirror):
    assert mirror.change == live_copy.latest_change(conn)
    assert mirror.fingerprint() == live_copy.fingerprint(conn)


def busy_day(shop):
    """A bit of everything: Night entry, the Counter's redeem, renew and partial, a count sent and
    counted, the boss's receipt given back, an Admin correction, a forfeit, a closing time."""
    repo = shop.repo
    loans = [loan(shop, f"W-{n}", 155_000 * n + 5_000) for n in range(1, 8)]
    redeem(shop, loans[0])
    renew(shop, loans[1])
    quote = repo.quote_partial(repo.get_loan(loans[2].id), TODAY, 100_000)
    repo.partial_payment(loans[2].id, today=TODAY, principal_paid=100_000, expected_total=quote.total)
    job = repo.send_to_count(loans[3].id, TxType.REDEEM, today=TODAY,
                             expected_total=repo.quote_redeem(repo.get_loan(loans[3].id), TODAY).total)
    repo.count_job_counted(job.id)
    for write_job in repo.open_write_jobs():
        repo.give_back(write_job.id)
    repo.update_loan(loans[4].id, {"customer_name": "ဒေါ်ခင်မာ", "address": "No. 5, Pyay Road"}, "Typo")
    old = loan(shop, "Z-9", 300_000, date(2025, 9, 1))
    repo.forfeit_loans([old.id], today=TODAY)
    from datetime import time as clock

    repo.set_closing_time(clock(18, 30), "Set in Admin")
    return loans


# ============================================================== every row is numbered, secrets never leave


def test_every_table_is_numbered_and_none_is_left_out(shop):
    conn = shop.repo.conn
    tables = db.copy_tables(conn)
    assert "loans" in tables and "audit_log" in tables and "settings" in tables
    assert not set(db.COPY_INTERNAL) & set(tables)
    triggers = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'")}
    for table in tables:
        assert {f"copy_{table}_insert", f"copy_{table}_update", f"copy_{table}_delete"} <= triggers, table
    # A table a later version adds is numbered too, once the records are upgraded
    conn.execute("CREATE TABLE future_things (id INTEGER PRIMARY KEY, what TEXT)")
    db.refresh_live_copy(conn)
    before = live_copy.latest_change(conn)
    conn.execute("INSERT INTO future_things (what) VALUES ('x')")
    assert live_copy.latest_change(conn) == before + 1


def test_secrets_and_this_computers_own_settings_never_leave_the_pc(shop):
    assert set(PHONE_KEYS) | {"password_hash", "password_salt", "backup_folder"} | REMEMBERED_SETTINGS <= set(
        db.COPY_LEFT_OUT)
    app = add_app(shop, kind="backup")  # the laptop's key, the phone's token
    repo = shop.repo
    repo.set_password(*security.hash_password("another-1234"), "Test")
    repo.remember("export_folder", "/Users/boss/Desktop")
    start = live_copy.latest_change(repo.conn)
    repo.set_shop_name("Shwe Tha Min", "Set in Admin")
    secrets = [repo.get_setting(key) for key in ("password_hash", "password_salt", "phones", "phone_laptop_key")]
    assert all(secrets)
    body = gzip.decompress(live_copy.full_copy(repo.conn).body).decode()
    for secret in secrets:
        assert secret not in body
    assert "/Users/boss/Desktop" not in body and "copy_generation" not in body
    assert json.dumps("Shwe Tha Min") in body
    keys = {row[0] for row in repo.conn.execute(
        "SELECT s.key FROM copy_changes c JOIN settings s ON s.rowid = c.row_id WHERE c.tbl = 'settings' AND c.seq > ?",
        (start,))}
    assert keys == {"shop_name"}  # the password and the folder were never numbered
    status, data = app.call("GET", "/app/copy/changes?after=0&generation=" + live_copy.generation(repo.conn))
    assert status == 200 and PASSWORD not in json.dumps(data)


def test_a_database_made_before_words_leaves_it_out_once_opened(tmp_path):
    """Admin → Screens → Words (11 Dec 2026) is this computer's own: never in the phones' copy,
    also in a database whose copy triggers were made before it (they are made again as it opens,
    with no fresh copy for the phones: they have nothing of it)."""
    path = tmp_path / "pawnshop.db"
    conn = db.connect(path)
    left_out = ", ".join(f"'{key}'" for key in db.COPY_LEFT_OUT)
    older = left_out.replace(", 'words'", "")
    for (name, sql) in conn.execute("SELECT name, sql FROM sqlite_master WHERE type = 'trigger' AND name LIKE 'copy_settings_%'").fetchall():
        conn.execute(f'DROP TRIGGER "{name}"')
        conn.execute(sql.replace(left_out, older))  # as the version of 10 Dec 2026 made them
    generation = live_copy.generation(conn)
    assert not db.copy_triggers_current(conn)
    conn.close()
    conn = db.connect(path)
    assert db.copy_triggers_current(conn) and live_copy.generation(conn) == generation
    start = live_copy.latest_change(conn)
    from pawnshop.repo import WORDS, Repo

    Repo(conn).remember(WORDS, "english")
    assert live_copy.latest_change(conn) == start  # not numbered: never copied
    assert '"english"' not in gzip.decompress(live_copy.full_copy(conn).body).decode()
    conn.close()


# ============================================================== a full copy, and the changes after it


def test_a_full_copy_is_every_record_with_its_fingerprint(shop):
    busy_day(shop)
    conn = shop.repo.conn
    full = live_copy.full_copy(conn)
    mirror = Mirror.from_full(full.body)
    same(conn, mirror)
    assert (full.change, full.fingerprint, full.rows) == (mirror.change, *live_copy.fingerprint(conn))
    assert mirror.counts() == live_copy.counts(conn)
    assert len(full.body) < 100_000  # compressed


def test_changes_bring_a_copy_up_to_date_whatever_made_them(shop):
    """The Counter, Night entry, the boss's receipt, an Admin correction, a forfeit, a
    setting: each reaches the copy as any other change."""
    conn = shop.repo.conn
    mirror = Mirror.from_full(live_copy.full_copy(conn).body)
    loans = busy_day(shop)
    catch_up(conn, mirror, limit=7)  # small batches, as after a long time away
    same(conn, mirror)
    corrected = mirror.conn.execute("SELECT customer_name, address FROM loans WHERE rowid = ?",
                                    (loans[4].id,)).fetchone()
    assert corrected == ("ဒေါ်ခင်မာ", "No. 5, Pyay Road")  # the Admin correction
    assert mirror.conn.execute("SELECT status FROM loans WHERE item_code = 'Z-9'").fetchone() == ("forfeited",)


def test_an_update_replaces_the_record_by_its_id_never_a_second_one(shop):
    conn = shop.repo.conn
    made = loan(shop, "W-1")
    mirror = Mirror.from_full(live_copy.full_copy(conn).body)
    for name in ("U Mya", "U Hla", "U Tun"):
        shop.repo.update_loan(made.id, {"customer_name": name}, "Typo")
    catch_up(conn, mirror)
    rows = mirror.conn.execute("SELECT rowid, customer_name FROM loans").fetchall()
    assert rows == [(made.id, "U Tun")]
    same(conn, mirror)


def test_the_same_changes_arriving_twice_are_ignored(shop):
    conn = shop.repo.conn
    mirror = Mirror.from_full(live_copy.full_copy(conn).body)
    redeem(shop, loan(shop, "W-1"))
    answer = live_copy.changes(conn, mirror.change, mirror.generation)
    assert mirror.apply(answer) and mirror.apply(answer)  # twice
    mark, change = mirror.fingerprint(), mirror.change
    renew(shop, loan(shop, "W-2"))
    later = live_copy.changes(conn, mirror.change, mirror.generation)
    assert mirror.apply(later)
    assert mirror.apply(answer)  # an old answer arriving late: nothing changes
    assert mirror.change == later["to"] != change and mirror.fingerprint() != mark
    same(conn, mirror)


def test_a_missing_number_is_asked_for_again_and_nothing_is_half_done(shop):
    conn = shop.repo.conn
    mirror = Mirror.from_full(live_copy.full_copy(conn).body)
    redeem(shop, loan(shop, "W-1"))
    answer = live_copy.changes(conn, mirror.change, mirror.generation)
    gapped = dict(answer, changes=answer["changes"][1:])  # the first change lost on the way
    before = mirror.fingerprint()
    assert not mirror.apply(gapped)  # refused, nothing applied
    assert mirror.fingerprint() == before and mirror.change == answer["after"]
    holed = dict(answer, changes=answer["changes"][:1] + answer["changes"][2:])  # one lost in the middle
    assert not mirror.apply(holed) and mirror.fingerprint() == before
    catch_up(conn, mirror)  # it asks again from the number it has
    same(conn, mirror)


def test_a_full_copy_cut_short_or_wrong_is_refused(shop):
    busy_day(shop)
    full = live_copy.full_copy(shop.repo.conn).body
    with pytest.raises((CopyError, EOFError, OSError)):
        Mirror.from_full(full[: len(full) // 2])  # the Wi-Fi dropped halfway
    lines = gzip.decompress(full).split(b"\n")
    with pytest.raises(CopyError, match="no end"):
        Mirror.from_full(gzip.compress(b"\n".join(lines[:-2]) + b"\n"))  # every row but no end line
    row = json.loads(lines[3])
    row[-1] = "changed on the way" if isinstance(row[-1], str) else 999
    lines[3] = json.dumps(row, ensure_ascii=False).encode()
    with pytest.raises(CopyError, match="fingerprint"):
        Mirror.from_full(gzip.compress(b"\n".join(lines)))


def test_too_far_behind_another_generation_or_ahead_takes_a_fresh_full_copy(shop):
    conn = shop.repo.conn
    mirror = Mirror.from_full(live_copy.full_copy(conn).body)
    for n in range(1, 4):
        redeem(shop, loan(shop, f"W-{n}"))
    assert not live_copy.changes(conn, mirror.change, mirror.generation)["full"]
    assert live_copy.changes(conn, mirror.change, "another generation")["full"]
    assert live_copy.changes(conn, live_copy.latest_change(conn) + 5, mirror.generation)["full"]
    conn.execute("UPDATE copy_changes SET at = '2026-01-01 09:00:00' WHERE seq <= ?", (mirror.change + 5,))
    live_copy.prune(conn)
    assert live_copy.oldest_change(conn) == mirror.change + 6  # the old numbers went
    answer = live_copy.changes(conn, mirror.change, mirror.generation)
    assert answer["full"] and not mirror.apply(answer)  # behind what is kept: a fresh full copy
    fresh = Mirror.from_full(live_copy.full_copy(conn).body)
    same(conn, fresh)


def test_an_upgrade_or_a_restore_starts_a_new_generation(shop, tmp_path):
    repo = shop.repo
    first = live_copy.generation(repo.conn)
    assert len(first) == 16
    copy = backup.back_up_to(repo.conn, tmp_path, shop.db_path, repo.now())
    redeem(shop, loan(shop, "W-1"))
    repo.copy_phone_at("p1", "Boss's Samsung", 3, 3)
    shop.store.restore(copy, "Testing")
    assert live_copy.generation(repo.conn) not in ("", first)
    assert repo.phone_copies() == {}  # what Admin knew of the phones' copies is forgotten
    # an older database, upgraded: numbered from then on, with a generation of its own
    path = tmp_path / "old.db"
    conn = db.connect(path)
    db.drop_copy_triggers(conn)
    conn.execute("DROP TABLE copy_changes")
    conn.execute("DROP TABLE copy_phones")
    conn.execute("DELETE FROM settings WHERE key = 'copy_generation'")
    conn.execute("ALTER TABLE transactions DROP COLUMN paper_entered_at")  # before migration 20
    conn.execute("ALTER TABLE transactions DROP COLUMN paper_ok")
    conn.execute("ALTER TABLE transactions DROP COLUMN paper_ok_by")
    conn.execute("ALTER TABLE transactions DROP COLUMN cancelled_at")  # and before migration 19
    conn.execute("ALTER TABLE transactions DROP COLUMN cancel_reason")
    conn.execute("UPDATE settings SET value = '17' WHERE key = 'schema_version'")
    conn.close()
    conn = db.connect(path)
    try:
        assert db.schema_version(conn) == db.SCHEMA_VERSION == 20 and live_copy.generation(conn)
        conn.execute("UPDATE settings SET value = 'x' WHERE key = 'shop_name'")
        conn.execute("INSERT INTO settings (key, value) VALUES ('shop_name', 'Shwe Tha Min')")
        assert live_copy.latest_change(conn) == 1
    finally:
        conn.close()


def test_the_fingerprint_reads_every_value_the_same_way():
    """The bytes the phone's fingerprint must make too (stage 3 runs the same rows there)."""
    assert live_copy.row_bytes("loans", [7, "W-1", None, 455000, "ဦး"]) == (
        b"t\x00\x00\x00\x05loans" b"i7;" b"s\x00\x00\x00\x03W-1" b"n" b"i455000;"
        b"s\x00\x00\x00\x06\xe1\x80\xa6\xe1\x80\xb8" b".")
    assert live_copy.row_bytes("t", [1.5, b"\x01"]) == b"t\x00\x00\x00\x01t" b"r?\xf8\x00\x00\x00\x00\x00\x00" b"b\x00\x00\x00\x01\x01."


# ============================================================== over the phone link


def test_the_phone_link_gives_the_copy_its_changes_and_the_check(shop):
    app = add_app(shop, kind="backup")
    assert app.call("GET", "/app/hello")[1]["api"] == 5
    status, body = app.call("GET", "/app/copy/full?reason=first", raw=True)
    assert status == 200
    mirror = Mirror.from_full(body)
    conn = shop.repo.conn
    redeem(shop, loan(shop, "W-1"))
    status, answer = app.call("GET", f"/app/copy/changes?after={mirror.change}&generation={mirror.generation}")
    assert status == 200 and mirror.apply(answer) and answer["to"] == answer["latest"]
    same(conn, mirror)
    mark, rows = mirror.fingerprint()
    status, check = app.call("GET", f"/app/copy/fingerprint?change={mirror.change}&mine={mark}")
    assert status == 200 and check["agree"] is True and (check["fingerprint"], check["rows"]) == (mark, rows)
    status, check = app.call("GET", f"/app/copy/fingerprint?change={mirror.change}&mine={'0' * 64}")
    assert check["agree"] is False  # a difference: in History, then a fresh full copy
    status, check = app.call("GET", f"/app/copy/fingerprint?change={mirror.change - 1}&mine={mark}")
    assert check["agree"] is None  # at another number: it catches up first
    rows = [e for e in shop.repo.audit_entries() if e.what == COPY_LOG]  # newest first
    assert log_cells(rows[0])[3].text == (
        f"Boss's Samsung's copy differed from the PC's at change {mirror.change:,}: it takes a fresh full copy")
    assert log_cells(rows[1])[3].text.startswith("A fresh full copy to Boss's Samsung at change ")
    assert log_cells(rows[1])[3].text.endswith(" (its first copy)")
    assert [log_cells(e)[2].text for e in rows] == ["Phone's copy"] * 2
    for path in ("/app/copy/full", "/app/copy/changes?after=0", "/app/copy/fingerprint"):
        assert app.call("GET", path, token=None)[0] == 403
    assert app.call("GET", "/app/copy/changes?after=-1")[0] == 400


def test_the_buzz_wakes_the_moment_the_records_change(shop):
    app = add_app(shop, kind="backup")
    conn = shop.repo.conn
    latest = live_copy.latest_change(conn)
    status, data = app.call("GET", f"/app/wait?copy={latest}&timeout=0")
    assert data["copy"] == {"generation": live_copy.generation(conn), "latest": latest, "pc": live_copy.pc_build(),
                            "rules": live_copy.RULES, "now": "2026-10-21 10:00:00"}
    made = loan(shop, "W-1")
    answer, has = {}, live_copy.latest_change(conn)
    thread = threading.Thread(target=lambda: answer.update(
        reply=app.call("GET", f"/app/wait?copy={has}&timeout=5"), at=time.monotonic()))
    started = time.monotonic()
    thread.start()
    time.sleep(0.3)
    redeem(shop, made)
    thread.join(10)
    status, data = answer["reply"]
    assert status == 200 and answer["at"] - started < 2.5
    assert data["copy"]["latest"] == live_copy.latest_change(conn)
    started = time.monotonic()
    app.call("GET", f"/app/wait?copy={live_copy.latest_change(conn)}&timeout=0.6")  # up to date: it waits
    assert time.monotonic() - started >= 0.5
    status, data = app.call("GET", "/app/wait?timeout=0")  # an older Boss OK: nothing about the copy
    assert "copy" not in data


def test_admin_shows_how_far_each_phones_copy_is(shop):
    from test_phones_app import phones_section

    section = phones_section(shop)
    app, other = add_app(shop, kind="backup"), add_app(shop, "Boss's Redmi", kind="backup")
    section.refresh()
    assert [row.copy_line.text() for row in section.phone_rows] == ["Copy: none yet"] * 2
    conn = shop.repo.conn
    status, body = app.call("GET", "/app/copy/full?reason=first", raw=True)
    mirror = Mirror.from_full(body)
    app.call("GET", f"/app/wait?copy={mirror.change}&timeout=0")
    redeem(shop, loan(shop, "W-1"))
    latest = live_copy.latest_change(conn)
    other.call("GET", f"/app/wait?copy={mirror.change}&timeout=0")  # behind
    status, answer = app.call("GET", f"/app/copy/changes?after={mirror.change}&generation={mirror.generation}")
    mirror.apply(answer)
    app.call("GET", f"/app/wait?copy={mirror.change}&timeout=0")
    mark, _ = mirror.fingerprint()
    app.call("GET", f"/app/copy/fingerprint?change={mirror.change}&mine={mark}")
    section.refresh()
    first, second = (row.copy_line.text() for row in section.phone_rows)
    assert first == (f"Copy: change {latest:,} of {latest:,} · caught up 21 Oct 2026 · 10:00 AM"
                     " · check agreed 21 Oct 2026 · 10:00 AM")
    assert second == f"Copy: change {mirror.change - len(answer['changes']):,} of {latest:,} · not caught up yet"
    shop.phones.remove_phone(shop.phones.signin.phones[1].id)  # removed in Admin: what the PC knew of its copy goes
    assert [c.phone for c in shop.repo.phone_copies().values()] == ["Boss's Samsung"]


def test_nothing_a_phone_asks_changes_the_shops_records(shop):
    """Getting the copy, its changes and the check only reads (History notes a full copy and a
    difference, as it notes a closing summary)."""
    app = add_app(shop, kind="backup")
    busy_day(shop)
    conn = shop.repo.conn
    tables = [t for t in db.copy_tables(conn) if t != "audit_log"]
    before = live_copy.fingerprint(conn, tables)
    status, body = app.call("GET", "/app/copy/full?reason=first", raw=True)
    mirror = Mirror.from_full(body)
    app.call("GET", f"/app/copy/changes?after=0&generation={mirror.generation}")
    app.call("GET", f"/app/copy/fingerprint?change={mirror.change}&mine={mirror.fingerprint()[0]}")
    assert live_copy.fingerprint(conn, tables) == before
    assert s.copy_detail(None, 5) == "Copy: none yet"


# ============================================================== stage 3: newer records on a phone, its deletion


def mirror_of(app):
    status, body = app.call("GET", "/app/copy/full?reason=first", raw=True)
    assert status == 200
    return Mirror.from_full(body)


def catch_up_app(app, mirror):
    while True:
        status, answer = app.call("GET", f"/app/copy/changes?after={mirror.change}&generation={mirror.generation}")
        assert status == 200 and mirror.apply(answer)
        if answer["to"] == answer["latest"]:
            return


def test_the_records_newest_time_travels_with_the_copy(shop):
    app = add_app(shop, kind="backup")
    redeem(shop, loan(shop, "W-1"))
    conn = shop.repo.conn
    stamps = [conn.execute(f'SELECT MAX("{c}") FROM "{t}"').fetchone()[0] for t, c in live_copy.STAMPS]
    assert live_copy.newest(conn) == max(s for s in stamps if s) == "2026-10-21 10:00:00"
    mirror = mirror_of(app)
    header = json.loads(gzip.decompress(live_copy.full_copy(conn).body).split(b"\n")[0])
    assert header["newest"] == live_copy.newest(mirror.conn) and header["note"] == ""
    status, data = app.call("GET", f"/app/wait?copy={mirror.change}&timeout=0")
    assert data["copy"]["pc"] == live_copy.pc_build() and len(live_copy.pc_build()) == 16


def test_a_phone_with_newer_records_than_a_restored_pc_is_told_and_its_copy_kept(shop, tmp_path):
    """The PC restored from an older USB backup: a phone that has more than it is noted in History
    and in Admin, and its fresh copy's header says so (it keeps its old copy on the phone)."""
    from test_phones_app import phones_section

    app = add_app(shop, kind="backup")
    redeem(shop, loan(shop, "W-1"))
    older = backup.back_up_to(shop.repo.conn, tmp_path, shop.db_path, shop.repo.now())  # the USB backup
    backup_change = live_copy.latest_change(shop.repo.conn)
    for n in range(2, 5):
        redeem(shop, loan(shop, f"W-{n}"))  # money taken after the backup
    mirror = mirror_of(app)
    catch_up_app(app, mirror)
    phone_change = mirror.change
    assert phone_change > backup_change
    shop.store.restore(older, "The laptop's disk was replaced")
    app.port = shop.phones.server.port  # the phone link started again (the tests' free port)
    assert live_copy.restored_from(shop.repo.conn) == {"generation": mirror.generation, "change": backup_change}
    status, answer = app.call("GET", f"/app/copy/changes?after={phone_change}&generation={mirror.generation}")
    assert answer["full"]  # another generation: a fresh copy
    newest = live_copy.newest(mirror.conn)
    pc_change = live_copy.latest_change(shop.repo.conn)  # this PC's, as the phone asks (the History row then takes one)
    status, body = app.call(
        "GET", f"/app/copy/full?reason=generation&had={phone_change}&generation={mirror.generation}"
               f"&newest={quote(newest)}", raw=True)
    header = json.loads(gzip.decompress(body).split(b"\n")[0])
    note = (f"Boss's Samsung had newer records than this PC (change {phone_change:,}; this PC {pc_change:,})."
            " Its copy was kept on the phone.")
    assert header["note"] == note
    [newer] = [e for e in shop.repo.audit_entries() if e.what == COPY_LOG and e.old_value == "newer"]
    assert log_cells(newer)[3].text == note  # in History
    section = phones_section(shop)
    assert section.phone_rows[0].copy_line.text().endswith("\n" + note)
    fresh = Mirror.from_full(body)  # the fresh copy is this PC's records, its History note included
    assert fresh.change == pc_change + 1 and fresh.generation == live_copy.generation(shop.repo.conn)
    assert fresh.conn.execute("SELECT COUNT(*) FROM audit_log WHERE what = 'copy' AND old_value = 'newer'").fetchone()[0] == 1


def test_newer_by_time_when_the_change_numbers_cant_be_compared(shop):
    app = add_app(shop, kind="backup")
    redeem(shop, loan(shop, "W-1"))
    later = "2026-10-21 14:30:00"
    status, body = app.call("GET", f"/app/copy/full?reason=generation&had=900&generation=from-before&newest={quote(later)}",
                            raw=True)
    header = json.loads(gzip.decompress(body).split(b"\n")[0])
    assert header["note"] == ("Boss's Samsung had newer records than this PC (its newest from 21 Oct 2026 · 2:30 PM;"
                              " this PC's from 21 Oct 2026 · 10:00 AM). Its copy was kept on the phone.")


def test_a_phone_that_isnt_newer_gets_no_note(shop):
    app = add_app(shop, kind="backup")
    redeem(shop, loan(shop, "W-1"))
    mirror = mirror_of(app)
    newest = live_copy.newest(mirror.conn)
    for had, gen, when in ((mirror.change, mirror.generation, newest), (mirror.change - 2, mirror.generation, newest),
                           (5, "from-before", "2026-10-20 09:00:00"), (5, "from-before", newest)):
        status, body = app.call("GET", f"/app/copy/full?reason=behind&had={had}&generation={gen}&newest={quote(when)}",
                                raw=True)
        assert json.loads(gzip.decompress(body).split(b"\n")[0])["note"] == ""
    assert not [e for e in shop.repo.audit_entries() if e.what == COPY_LOG and e.old_value == "newer"]


def test_a_phone_that_deleted_its_copy_after_90_days_is_in_history(shop):
    app = add_app(shop, kind="backup")
    status, data = app.call("POST", "/app/copy/deleted", {"on": "2027-01-19", "reason": "90 days"})
    assert status == 200 and data == {"logged": True}
    [row] = [e for e in shop.repo.audit_entries() if e.what == COPY_LOG]
    assert log_cells(row)[3].text == "Boss's Samsung deleted its copy on 19 Jan 2027 (90 days without reaching the laptop)"
    assert app.call("POST", "/app/copy/deleted", {"on": "2027-01-19"}, token=None)[0] == 403


# ============================================================== stage 4: the rules' version, the opening time


def test_the_rules_version_travels_with_the_copy_and_the_wait(shop):
    """Boss OK shows its own totals offline only if its rules are not older than the copy's: the
    copy and the buzz's wait say which rules the PC has (and its clock, for the phone's date)."""
    app = add_app(shop, kind="backup")
    header = json.loads(gzip.decompress(mirror_of(app) and app.call("GET", "/app/copy/full", raw=True)[1]).split(b"\n")[0])
    assert header["rules"] == live_copy.RULES == 2  # 2 (24 Nov 2026): a cancelled payment is in no total
    status, data = app.call("GET", "/app/wait?copy=0&timeout=0")
    assert data["copy"]["rules"] == live_copy.RULES and data["copy"]["now"] == "2026-10-21 10:00:00"
    kotlin = (Path(__file__).parent.parent / "android/app/src/main/kotlin/com/thantthuaung/pawnshop/boss/Calc.kt").read_text()
    assert f"const val RULES_VERSION = {live_copy.RULES}" in kotlin  # bumped together, at the same commit


def test_the_opening_time_is_set_in_admin_beside_the_closing_time_and_copied(shop):
    from test_phones_app import phones_section

    from pawnshop.repo import OPENING_TIME

    section = phones_section(shop)
    assert (section.opening_input.text(), section.closing_input.text()) == ("9:00 AM", "6:00 PM")
    start = live_copy.latest_change(shop.repo.conn)
    section.opening_input.setText("8:30 am")
    section.closing_button.click()
    assert section.closing_saved.text() == "Saved. The shop opens at 8:30 AM and closes at 6:00 PM."
    [row] = [e for e in shop.repo.audit_entries() if e.what == OPENING_TIME]
    assert [c.text for c in log_cells(row)[2:5]] == ["Opening time", "9:00 AM → 8:30 AM", "Set in Admin"]
    section.opening_input.setText("7:00 pm")
    section.closing_button.click()
    assert section.closing_error.text() == "The opening time must be before the closing time."
    assert shop.repo.opening_time().strftime("%H:%M") == "08:30"
    copied = shop.repo.conn.execute(
        "SELECT s.value FROM copy_changes c JOIN settings s ON s.rowid = c.row_id WHERE c.tbl = 'settings' AND c.seq > ?"
        " AND s.key = 'opening_time'", (start,)).fetchone()
    assert copied[0] == "08:30"  # the phones get it with the copy
