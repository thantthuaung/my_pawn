# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Boss OK 0.3.0, stage 5: a PC restored from the boss's phone (spec 6.12).

A new or repaired PC shows a QR code (Admin → Backup → Restore from the boss's phone); the
phone sends its copy, signed by its key after the fingerprint; the PC builds it in a separate
file and checks it (every row, its fingerprint, the PC's own tables, no secrets, SQLite's own
checks); only Yes, restore replaces the records (a copy of them first), and the phone is added.
Also: before a backup file is restored, a phone with newer records is offered instead.
`live_copy.Mirror` stands in for the phone's copy, as Boss OK keeps and sends it."""
import gzip
import json
import sqlite3
import threading
import time
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

import pytest
from helpers import PASSWORD, Shop, add_app
from test_live_copy import busy_day, catch_up_app, loan, mirror_of, redeem

from pawnshop import backup, db, live_copy, security
from pawnshop.live_copy import CopyError
from pawnshop.phone import restore as phone_restore
from pawnshop.phone.restore import restore_message
from pawnshop.ui import strings as s
from pawnshop.ui.admin import log_cells

NEW_PASSWORD = "new-laptop-77"


@pytest.fixture
def new_pc(tmp_path, qapp):
    """A new laptop: the app installed and opened, its own password set, no records yet."""
    folder = tmp_path / "new"
    folder.mkdir()
    pc = Shop(folder, qapp, password=False)
    pc.repo.set_password(*security.hash_password(NEW_PASSWORD), "Set for the test")
    yield pc
    pc.close()


def phone_with_copy(shop):
    """The boss's phone: added, with a copy up to date with a busy day."""
    app = add_app(shop, kind="backup")
    busy_day(shop)
    mirror = mirror_of(app)
    catch_up_app(app, mirror)
    return app, mirror


def table_rows(conn, table):
    return [tuple(row) for row in live_copy.rows(conn, table)]


def wait_for(fn, seconds=10.0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = fn()
        if found:
            return found
        time.sleep(0.05)
    raise AssertionError("never happened")


def send(app, code, body, fingerprint=None, kind="newest", made="2026-10-21 10:00:00", ticket="the-phones-own",
         signer=None):
    mark = fingerprint or json.loads(gzip.decompress(body).rstrip(b"\n").rsplit(b"\n", 1)[1])["fingerprint"]
    proof = (signer or app).sign(restore_message(code, mark))
    query = urlencode({"code": code, "phone": app.name, "key": app.public, "proof": proof, "ticket": ticket,
                       "kind": kind, "made": made})
    return app.send_copy(query, body)


def state(app, code, ticket="the-phones-own"):
    return app.call("GET", f"/app/restore/state?{urlencode({'code': code, 'ticket': ticket})}", token=None)


# ============================================================== the copy, built and checked


def test_a_phones_copy_builds_back_into_the_same_records(shop, tmp_path):
    """Restore gives back the same records: the same fingerprint, every row, none twice."""
    app, mirror = phone_with_copy(shop)
    source = tmp_path / "from_phone.copy.gz"
    source.write_bytes(mirror.export())
    info = live_copy.build_restore(source, tmp_path / "built.db")
    conn = shop.repo.conn
    mark, rows = live_copy.fingerprint(conn)
    assert (info.fingerprint, info.rows, info.change, info.generation) == (mark, rows, mirror.change, mirror.generation)
    assert info.loans == conn.execute("SELECT COUNT(*) FROM loans").fetchone()[0] == 8
    assert info.newest == live_copy.newest(conn) and info.schema == db.SCHEMA_VERSION
    built = sqlite3.connect(tmp_path / "built.db")
    try:
        assert live_copy.fingerprint(built) == (mark, rows)
        for table in db.copy_tables(conn):
            assert table_rows(built, table) == table_rows(conn, table), table
        # the PC's own tables (their rules and indexes), not the phone's plain ones
        assert built.execute("SELECT sql FROM sqlite_master WHERE name = 'loans'").fetchone()[0] == \
            conn.execute("SELECT sql FROM sqlite_master WHERE name = 'loans'").fetchone()[0]
        assert built.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert not built.execute("PRAGMA foreign_key_check").fetchall()
        # no secret and nothing of the PC's own: those stay on the PC it is restored to
        keys = {k for (k,) in built.execute("SELECT key FROM settings")}
        assert not keys & (set(db.COPY_LEFT_OUT) - {db.COPY_GENERATION})
        # what was restored goes with it (the generation and change number it was a copy of)
        assert backup.live_copy_marks(built) == json.dumps({"generation": mirror.generation, "change": mirror.change})
        assert built.execute("SELECT COUNT(*) FROM copy_changes").fetchone()[0] == 0
    finally:
        built.close()


def rewrite(body, change):
    """The copy's lines, changed by `change(header, rows, end)`, gzip again (the end line as given)."""
    lines = gzip.decompress(body).rstrip(b"\n").split(b"\n")
    header, rows, end = json.loads(lines[0]), [json.loads(x) for x in lines[1:-1]], json.loads(lines[-1])
    header, rows, end = change(header, rows, end)
    text = b"".join(json.dumps(x, ensure_ascii=False).encode() + b"\n" for x in [header, *rows] + ([end] if end else []))
    return gzip.compress(text)


def honest_end(rows):
    """The end line a copy of these rows would have (as if the phone's own copy were like that)."""
    import hashlib

    digest = hashlib.sha256()
    for row in sorted(rows, key=lambda r: (r[0], r[1])):
        if not (row[0] == "settings" and row[2] in db.COPY_LEFT_OUT):
            digest.update(live_copy.row_bytes(row[0], row[1:]))
    count = sum(1 for r in rows if not (r[0] == "settings" and r[2] in db.COPY_LEFT_OUT))
    return {"end": True, "rows": count, "fingerprint": digest.hexdigest()}


def a_value_changed(header, rows, end):
    """For rewrite(): a loan's value changed on the way."""
    row = next(r for r in rows if r[0] == "loans")
    row[3] = row[3] + "x" if isinstance(row[3], str) else "changed"
    return header, rows, end


def test_a_copy_changed_cut_short_or_not_for_this_pc_is_refused_and_nothing_is_left(shop, tmp_path):
    app, mirror = phone_with_copy(shop)
    body = mirror.export()
    target = tmp_path / "built.db"

    def refused(data, words):
        source = tmp_path / "copy.gz"
        source.write_bytes(data)
        with pytest.raises(CopyError, match=words):
            live_copy.build_restore(source, target)
        assert not target.exists() and not target.with_name("built.db.part").exists()

    refused(rewrite(body, a_value_changed), "fingerprint")
    refused(body[: len(body) // 2], "can't be read")  # cut short on the way
    refused(rewrite(body, lambda h, r, e: (h, r, None)), "no end")
    refused(rewrite(body, lambda h, r, e: ({**h, "schema": db.SCHEMA_VERSION + 1}, r, e)), "newer PC app")
    refused(rewrite(body, lambda h, r, e: ({**h, "format": 9}, r, e)), "can read")
    refused(rewrite(body, lambda h, r, e: ({**h, "tables": [t for t in h["tables"] if t["name"] != "fetch_items"]},
                                           [x for x in r if x[0] != "fetch_items"], e)), "tables are not this PC")

    def twice(header, rows, end):
        row = next(r for r in rows if r[0] == "loans")
        rows = rows + [list(row)]  # the same record a second time
        return header, rows, honest_end(rows)

    refused(rewrite(body, twice), "doesn't fit")

    def a_secret_slipped_in(header, rows, end):
        return header, rows + [["settings", 9999, "password_hash", "aaaa"]], end  # the fingerprint leaves it out

    refused(rewrite(body, a_secret_slipped_in), "never leave a PC")

    def a_loan_gone(header, rows, end):
        paid = next(r for r in rows if r[0] == "transactions")
        loan_id = paid[2]  # transactions: id, loan_id, …
        assert header["tables"][[t["name"] for t in header["tables"]].index("transactions")]["columns"][1] == "loan_id"
        rows = [r for r in rows if not (r[0] == "loans" and r[1] == loan_id)]
        return header, rows, honest_end(rows)

    refused(rewrite(body, a_loan_gone), "points to one that isn't there")
    live_copy.build_restore(_write(tmp_path / "good.gz", body), target)  # and the copy itself is fine
    assert target.exists()


def _write(path: Path, data: bytes) -> Path:
    path.write_bytes(data)
    return path


def test_the_phones_copy_and_the_pcs_full_copy_are_the_same_form(shop, tmp_path):
    """Boss OK sends back what the PC sent it (CopyStore.export, as Mirror.export here): the PC's own full
    copy restores too, and both give the same records."""
    app, mirror = phone_with_copy(shop)
    full = live_copy.full_copy(shop.repo.conn)
    a = live_copy.build_restore(_write(tmp_path / "a.gz", full.body), tmp_path / "a.db")
    b = live_copy.build_restore(_write(tmp_path / "b.gz", mirror.export()), tmp_path / "b.db")
    assert (a.fingerprint, a.rows, a.change) == (b.fingerprint, b.rows, b.change) == (full.fingerprint, full.rows, full.change)


# ============================================================== over the phone link, to a new PC


def test_a_new_pc_is_restored_from_the_boss_phone_and_the_phone_is_added(shop, new_pc):
    app, mirror = phone_with_copy(shop)
    old = shop.repo.conn
    computer = new_pc.phones.signin.computer = "SHOP-LAPTOP-2"  # its name stays as the phone link starts again
    qr = new_pc.phones.start_restore()
    assert "/restore/" in qr and "#boss-ok&k=" in qr
    code = app.scan_restore(qr)
    assert app.pin == new_pc.phones.certs().laptop_pin  # the phone trusts only this PC (the pin in the QR code)
    status, data = send(app, code, mirror.export(), made="2026-10-21 09:58:00")
    assert (status, data) == (200, {"state": "checking"})
    assert wait_for(lambda: state(app, code)[1]["state"] == "ready")
    session = new_pc.phones.restore.session()
    assert (session.phone, session.kind, session.info.loans, session.info.change) == ("Boss's Samsung", "newest", 8, mirror.change)
    assert new_pc.repo.conn.execute("SELECT COUNT(*) FROM loans").fetchone()[0] == 0  # nothing replaced yet
    # Yes, restore (Admin does this: test_admin_… below)
    label = s.restore_phone_label(session.phone, session.kind, session.made)
    assert label == "Boss's Samsung's newest copy, 21 Oct 2026 · 9:58 AM"
    before = new_pc.store.restore(session.built, s.RESTORE_PHONE_REASON, label, "restore_phone")
    phone = new_pc.phones.finish_restore(session)
    assert before.exists() and not session.built.exists()  # the copy made first; the built file gone
    conn = new_pc.repo.conn
    for table in ("loans", "transactions", "write_jobs", "count_jobs", "fetch_items", "item_series", "lost_cases"):
        assert table_rows(conn, table) == table_rows(old, table), table
    assert security.check_password(NEW_PASSWORD, *new_pc.repo.password())  # this PC's own password stays
    assert live_copy.restored_from(conn) == {"generation": mirror.generation, "change": mirror.change}
    assert live_copy.generation(conn) not in ("", mirror.generation)  # the phones take a fresh full copy
    # the phone: added, and its next answer says so (its token only to it)
    assert [p.name for p in new_pc.phones.signin.phones] == [phone.name] == ["Boss's Samsung"]
    app.port = new_pc.phones.listening_port  # the phone link started again (the tests' free port)
    status, data = state(app, code, ticket="someone else")
    assert data["state"] == "restored" and "token" not in data
    status, data = state(app, code)
    assert data["state"] == "restored" and data["computer"] == new_pc.phones.signin.computer == computer
    app.token, app.port = data["token"], new_pc.phones.listening_port
    assert app.call("GET", "/app/requests")[0] == 200
    # its own copy is not newer than what it restored: no note when it takes its fresh copy
    assert live_copy.compare(conn, mirror.generation, mirror.change, live_copy.newest(mirror.conn)) is None
    # History: what it was restored from, and the phone added
    [row] = [e for e in new_pc.repo.audit_entries() if e.what == "restore_phone"]
    assert [c.text for c in log_cells(row)[2:]] == ["Restored from the boss's phone", f"– → {label}", s.RESTORE_PHONE_REASON]
    assert s.change_text(row.what, row.old_value, row.new_value) == f"Restored from the boss's phone: {label}"  # History


def test_the_code_works_once_only_with_the_phones_own_key_and_runs_out(shop, new_pc):
    app, mirror = phone_with_copy(shop)
    body = mirror.export()
    service = new_pc.phones
    code = app.scan_restore(service.start_restore())
    assert send(app, "not-the-code", body)[0] == 400
    assert send(app, code, body, kind="the best one")[0] == 400
    assert app.send_copy(urlencode({"code": code, "phone": app.name, "key": app.public, "proof": "x", "ticket": "t",
                                    "kind": "newest"}), b"")[0] == 400  # nothing in it
    # signed by another key than the one it sends: refused once checked, and its files go
    other = type(app)("Someone's phone")
    status, _ = send(app, code, body, signer=other)
    assert status == 200
    assert wait_for(lambda: state(app, code)[1]["state"] == "failed")
    assert state(app, code)[1]["problem"] == "the phone's key did not sign this copy"
    assert not list(backup.auto_folder(new_pc.db_path).glob("from_phone_*"))
    assert send(app, code, body)[0] == 400  # the code was used
    # a new code; 10 minutes without a phone: it runs out
    code = app.scan_restore(service.start_restore())
    new_pc.phone_clock.t += phone_restore.CODE_SECONDS + 1
    assert send(app, code, body)[0] == 400
    assert service.restore.session().state == phone_restore.CANCELLED
    # cancelled on the phone while the PC checks or asks: nothing restored, nothing left
    code = app.scan_restore(service.start_restore())
    assert send(app, code, body)[0] == 200
    assert app.call("POST", "/app/restore/cancel", {"code": code}, token=None)[0] == 200
    assert service.restore.session().state == phone_restore.CANCELLED and service.restore.session().by_phone
    assert wait_for(lambda: not list(backup.auto_folder(new_pc.db_path).glob("from_phone_*")))
    assert service.restore.session().state == phone_restore.CANCELLED  # not "ready" or "failed" once checked
    assert new_pc.repo.conn.execute("SELECT COUNT(*) FROM loans").fetchone()[0] == 0


@pytest.fixture
def like_windows(monkeypatch):
    """As Windows does: a file that is open can't be deleted (WinError 32). The set: the files
    held open now."""
    open_now: set[Path] = set()
    unlink = Path.unlink

    def windows_unlink(path, missing_ok=False):
        if path in open_now:
            raise PermissionError(13, "The process cannot access the file because it is being used by another process",
                                  str(path))
        unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", windows_unlink)
    return open_now


def test_cancelled_while_the_copy_is_checked_nothing_is_left_on_windows_either(shop, new_pc, like_windows):
    """The shop laptop (28 Nov 2026): Cancel while the PC checked the copy deleted it while the check
    still had it open: Windows refused (WinError 32), the phone's request got no answer, and the copy
    and the database built from it stayed in the backups folder. Now the check deletes them itself
    when it ends."""
    app, mirror = phone_with_copy(shop)
    service, folder = new_pc.phones, backup.auto_folder(new_pc.db_path)
    real_check, held, release = service.restore.check, threading.Event(), threading.Event()

    def check(received, built):  # as build_restore, with the copy open until the test lets go
        like_windows.update({received, built.with_name(built.name + ".part")})
        held.set()
        release.wait(10)
        try:
            return real_check(received, built)
        finally:
            like_windows.clear()

    service.restore.check = check
    for cancel in ("on the phone", "on the PC"):
        release.clear(), held.clear()
        code = app.scan_restore(service.start_restore())
        assert send(app, code, mirror.export())[0] == 200
        assert held.wait(10)
        if cancel == "on the phone":
            assert app.call("POST", "/app/restore/cancel", {"code": code}, token=None) == (200, {"state": "cancelled"})
            assert service.restore.session().state == phone_restore.CANCELLED
        else:
            service.stop_restore()  # Admin's Cancel, or Admin left the page
            assert service.restore.session() is None
        assert [p.suffix for p in folder.glob("from_phone_*")] == [".gz"]  # still open: kept for now
        release.set()
        assert wait_for(lambda: not list(folder.glob("from_phone_*"))), cancel  # gone once checked
    assert new_pc.repo.conn.execute("SELECT COUNT(*) FROM loans").fetchone()[0] == 0


def test_files_that_could_not_be_deleted_go_with_the_next_qr_code(shop, new_pc, like_windows):
    """Left by an app closed while it checked a copy, or still open somewhere: gone with the next QR
    code. Nothing else in the backups folder."""
    folder = backup.auto_folder(new_pc.db_path)
    folder.mkdir(parents=True, exist_ok=True)
    left = [folder / name for name in ("from_phone_2026-11-20_141400.copy.gz", "from_phone_2026-11-20_141400.db",
                                       "from_phone_2026-11-20_141400.db.part")]
    others = [folder / name for name in ("pawnshop_auto_2026-11-20_141400.db", "from_phone_notes.txt")]
    for path in left + others:
        path.write_bytes(b"x")
    like_windows.add(left[0])  # still open: stays, and nothing breaks
    new_pc.phones.start_restore()
    assert sorted(folder.iterdir()) == sorted([left[0], *others])
    like_windows.clear()
    new_pc.phones.start_restore()
    assert sorted(folder.iterdir()) == sorted(others)


def test_a_refused_copy_is_closed_before_it_is_deleted(shop, tmp_path, monkeypatch):
    """Windows can't delete an open file: when build_restore refuses a copy, the copy is closed
    already (its error used to keep it open until the error was gone)."""
    app, mirror = phone_with_copy(shop)
    source = _write(tmp_path / "copy.gz", rewrite(mirror.export(), a_value_changed))
    opened, real_open = [], gzip.open
    monkeypatch.setattr(live_copy.gzip, "open", lambda *args, **kwargs: opened.append(real_open(*args, **kwargs)) or opened[-1])
    with pytest.raises(CopyError, match="fingerprint") as refused:
        live_copy.build_restore(source, tmp_path / "built.db")
    assert opened and all(packed.closed for packed in opened)  # while the error is still kept (`refused`)
    assert refused.value.__traceback__ is not None


def test_a_sample_copy_never_replaces_the_shops_records(shop, new_pc):
    shop.repo.conn.execute("INSERT INTO settings (key, value) VALUES ('sample_data', '1')")
    app, mirror = phone_with_copy(shop)
    code = app.scan_restore(new_pc.phones.start_restore())
    assert send(app, code, mirror.export())[0] == 200
    assert wait_for(lambda: state(app, code)[1]["state"] == "failed")
    assert state(app, code)[1]["problem"] == s.BAD_BACKUP["sample"].rstrip(".")  # the phone adds its own full stop


def test_a_phone_already_added_to_this_pc_gets_a_new_token(shop):
    """The same PC restored from its phone (after an older USB backup, say): the phone stays added."""
    app, mirror = phone_with_copy(shop)
    before = list(shop.phones.signin.phones)
    phone, token = shop.phones.signin.add_restored_phone("Boss's Samsung", app.public)
    assert [p.id for p in shop.phones.signin.phones] == [p.id for p in before] and phone.id == before[0].id
    assert app.call("GET", "/app/requests")[0] == 403  # the old token opens nothing now
    app.token = token
    assert app.call("GET", "/app/requests")[0] == 200


# ============================================================== Admin → Backup


def backup_section(pc, password=PASSWORD):
    admin = pc.open_tab(3, password)
    admin.show_section("backup")
    pc.settle()
    return admin.backup


def test_admin_restores_a_new_pc_from_the_boss_phone(shop, new_pc):
    app, mirror = phone_with_copy(shop)
    section = backup_section(new_pc, NEW_PASSWORD)
    assert section.phone_box.isVisibleTo(section)
    section.phone_button.click()
    panel = section.phone_panel
    assert panel.isVisibleTo(section) and "/restore/" in panel.qr_text
    assert panel.status.text() == s.RESTORE_PHONE_WAITING and not panel.yes_button.isVisibleTo(panel)
    code = app.scan_restore(panel.qr_text)
    assert send(app, code, mirror.export(), made="2026-10-21 09:58:00")[0] == 200

    def asked():
        new_pc.settle()
        return panel.yes_button.isVisibleTo(panel)

    assert wait_for(asked)
    assert panel.title.text() == "Replace all records with Boss's Samsung's copy?"
    assert panel.detail.text().startswith(
        "8 loans · last change 21 Oct 2026 · 10:00 AM · from Boss's Samsung (its newest copy, 21 Oct 2026 · 9:58 AM).")
    panel.yes_button.click()
    new_pc.settle()
    assert not panel.isVisibleTo(section)
    assert section.result.text().startswith(
        "Restored from Boss's Samsung's newest copy, 21 Oct 2026 · 9:58 AM. The records from before are kept in ")
    assert "Boss's Samsung is added to this PC" in section.result.text()
    assert new_pc.repo.conn.execute("SELECT COUNT(*) FROM loans").fetchone()[0] == 8
    app.port = new_pc.phones.listening_port  # the phone link started again (the tests' free port)
    assert state(app, code)[1]["state"] == "restored"


def test_leaving_admins_restore_page_ends_the_code(shop, new_pc):
    app, mirror = phone_with_copy(shop)
    section = backup_section(new_pc, NEW_PASSWORD)
    section.phone_button.click()
    code = app.scan_restore(section.phone_panel.qr_text)
    section.hide()  # another section, tab, or Lock
    new_pc.settle()
    assert not new_pc.phones.running  # no phone on this PC: the link stops again
    assert new_pc.phones.restore.session() is None
    new_pc.phones.start()
    app.port = new_pc.phones.listening_port
    assert send(app, code, mirror.export())[0] == 400  # and the code opens nothing


# ============================================================== a backup file older than a phone's records


def test_before_a_file_restore_a_phone_with_newer_records_is_offered_instead(shop, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    app = add_app(shop, kind="backup")
    section = backup_section(shop)  # (opening Admin is a change too: the phone has it below)
    redeem(shop, loan(shop, "W-1"))
    older = backup.back_up_to(shop.repo.conn, tmp_path, shop.db_path, shop.repo.now())  # the USB backup
    for n in range(2, 4):
        redeem(shop, loan(shop, f"W-{n}"))  # money taken after it
    mirror = mirror_of(app)
    catch_up_app(app, mirror)
    app.call("GET", f"/app/wait?copy={mirror.change}&timeout=0")  # the phone says how far its copy is
    conn = shop.repo.conn
    backup_conn = sqlite3.connect(older)
    try:
        [ahead] = live_copy.phones_ahead(conn, backup_conn)
    finally:
        backup_conn.close()
    assert (ahead.phone, ahead.phone_change) == ("Boss's Samsung", mirror.change) and ahead.backup_change < mirror.change
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(older), ""))
    section.restore_button.click()
    shop.settle()
    assert section.newer.isVisibleTo(section) and not section.confirm.isVisibleTo(section)
    assert section.newer.question.text() == \
        "Boss's Samsung has newer records (10:00 AM today). Restore from the phone instead?"
    assert [b.text() for b in (section.newer.phone_button, section.newer.anyway_button, section.newer.back_button)] == \
        ["Restore from the phone", "Restore the file anyway", "Go back"]
    section.newer.back_button.click()  # Go back: nothing
    assert not section.newer.isVisibleTo(section) and not section.confirm.isVisibleTo(section)
    section.restore_button.click()
    section.newer.anyway_button.click()  # the file anyway: the usual question
    assert section.confirm.isVisibleTo(section) and section.confirm.question.text() == f"Replace all records with {older.name}?"
    section.confirm.no_button.click()
    section.restore_button.click()
    section.newer.phone_button.click()  # from the phone: its QR code
    assert section.phone_panel.isVisibleTo(section) and "/restore/" in section.phone_panel.qr_text
    section.phone_panel.cancel_button.click()
    assert not section.phone_panel.isVisibleTo(section) and shop.phones.running  # a phone is added: the link stays


def test_no_question_when_the_file_has_everything_the_phones_have(shop, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    app = add_app(shop, kind="backup")
    section = backup_section(shop)
    redeem(shop, loan(shop, "W-1"))
    mirror = mirror_of(app)
    catch_up_app(app, mirror)
    app.call("GET", f"/app/wait?copy={mirror.change}&timeout=0")
    newest = backup.back_up_to(shop.repo.conn, tmp_path, shop.db_path, shop.repo.now())  # made after it caught up
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(newest), ""))
    section.restore_button.click()
    assert not section.newer.isVisibleTo(section) and section.confirm.isVisibleTo(section)


def test_newer_by_time_when_the_file_is_of_another_generation(shop, tmp_path):
    """A backup from before the last restore or upgrade: its change numbers mean nothing here, its time does."""
    app = add_app(shop, kind="backup")
    redeem(shop, loan(shop, "W-1"))
    mirror = mirror_of(app)
    catch_up_app(app, mirror)
    app.call("GET", f"/app/wait?copy={mirror.change}&timeout=0")
    path = tmp_path / "other.db"
    other = sqlite3.connect(path)
    shop.repo.conn.backup(other)
    other.execute("UPDATE settings SET value = 'another' WHERE key = 'copy_generation'")
    other.execute("UPDATE sqlite_sequence SET seq = 99999 WHERE name = 'copy_changes'")  # a bigger number, older records
    for (name,) in other.execute("SELECT name FROM sqlite_master WHERE type = 'trigger'").fetchall():
        other.execute(f'DROP TRIGGER "{name}"')  # a scratch file: its change log may be made older here
    for table, column in live_copy.STAMPS:
        other.execute(f'UPDATE "{table}" SET "{column}" = MIN("{column}", \'2026-10-01 09:00:00\')')
    other.commit()
    try:
        [ahead] = live_copy.phones_ahead(shop.repo.conn, other)
        assert ahead.newest == "2026-10-21 10:00:00"
        other.execute("UPDATE loans SET updated_at = '2026-10-22 09:00:00'")  # newer than the phone's
        assert live_copy.phones_ahead(shop.repo.conn, other) == []
    finally:
        other.close()


def test_the_phones_words_before_a_file_restore():
    today = date(2026, 11, 20)
    assert s.newer_on_phones_text([("Boss's Samsung", "2026-11-20 14:14:00")], today) == \
        "Boss's Samsung has newer records (2:14 PM today). Restore from the phone instead?"
    assert s.newer_on_phones_text([("Boss's Samsung", "2026-11-19 18:00:00"), ("Boss's Pixel", "2026-11-20 09:05:00")],
                                  today) == ("Boss's Samsung (6:00 PM yesterday) and Boss's Pixel (9:05 AM today) have"
                                             " newer records. Restore from a phone instead?")
    assert s.when_text("2026-11-17 08:00:00", today) == "17 Nov 2026 · 8:00 AM"
    assert s.copy_kind_text("nightly", "2026-11-19 18:01:00") == "its nightly copy of 19 Nov 2026"
    assert s.copy_kind_text("before-refresh", "2026-11-19 18:01:00") == "its copy before the refresh on 19 Nov 2026 · 6:01 PM"


def test_the_phone_signs_what_the_pc_checks():
    """Boss OK's Protocol.restoreMessage must be the PC's restore_message, word for word."""
    kotlin = (Path(__file__).parent.parent / "android/app/src/main/kotlin/com/thantthuaung/pawnshop/boss/Protocol.kt"
              ).read_text(encoding="utf-8")
    assert 'fun restoreMessage(code: String, fingerprint: String): ByteArray = "boss-ok:restore:$code:$fingerprint".toByteArray()' in kotlin
    assert restore_message("abc", "f00") == b"boss-ok:restore:abc:f00"


def test_the_phone_asks_the_fingerprint_and_keeps_its_own_laptop_until_restored():
    """Boss OK's side (checked on the virtual phone; this guards the code): the copy goes only after the
    fingerprint, signed with the PC's code and its fingerprint; looking for the PC being restored never
    replaces this phone's own laptop; only the PC's answer "restored" (with its token) links the phone to it."""
    boss = Path(__file__).parent.parent / "android/app/src/main/kotlin/com/thantthuaung/pawnshop/boss"
    main = (boss / "MainActivity.kt").read_text(encoding="utf-8")
    send = main[main.index("private fun sendCopy("):main.index("private fun enc(")]
    assert "Keys.confirmAndSign(" in send and "Protocol.restoreMessage(link.code, mark)" in send
    assert "else sendTo(link, copy, body, key, proof)" in send  # nothing goes without the signature
    flow = main[main.index("private fun sendTo("):main.index("private fun restoredOn(")]
    assert flow.count("laptop.find(") == 2 and flow.count("keep = false") == 2
    assert "saved." not in flow.replace("saved.phoneName", "")  # nothing of this phone's link changes here
    done = main[main.index("private fun restoredOn("):main.index("// ------------------------------------------------------------ the buzz (B3)")]
    assert "saved.token = token" in done and "saved.pin = link.pin" in done
    laptop = (boss / "Laptop.kt").read_text(encoding="utf-8")
    assert "val remember = { found: String -> if (keep) remember(found) else found }" in laptop


# ============================================================== restoring older records than this PC has


def test_restoring_an_older_copy_says_in_red_what_it_removes(shop):
    """24 Nov 2026: the boss restores an older copy onto a PC that has newer records: said in red
    before Yes, restore ("This PC has records up to …. Restoring this copy removes everything after …")."""
    from datetime import datetime

    app, mirror = phone_with_copy(shop)  # the phone's copy: records up to 10:00 AM
    shop.repo.now = lambda: datetime(2026, 10, 21, 11, 40)
    redeem(shop, loan(shop, "W-8"))  # this PC takes money after it
    section = backup_section(shop)
    section.phone_button.click()
    panel = section.phone_panel
    code = app.scan_restore(panel.qr_text)
    assert send(app, code, mirror.export())[0] == 200

    def asked():
        shop.settle()
        return panel.yes_button.isVisibleTo(panel)

    assert wait_for(asked)
    assert panel.older.isVisibleTo(panel) and panel.older.property("message") == "danger"
    assert panel.older.text() == ("This PC has records up to 21 Oct 2026 · 11:40 AM. Restoring this copy removes"
                                  " everything after 21 Oct 2026 · 10:00 AM.")
    panel.cancel_button.click()


def test_restoring_an_older_file_says_so_in_red_too_and_a_current_one_doesnt(shop, tmp_path, monkeypatch):
    from datetime import datetime

    from PySide6.QtWidgets import QFileDialog

    redeem(shop, loan(shop, "W-1"))
    older = backup.back_up_to(shop.repo.conn, tmp_path, shop.db_path, shop.repo.now())  # 10:00 AM
    section = backup_section(shop)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(older), ""))
    section.restore_button.click()
    assert section.confirm.isVisibleTo(section) and not section.older.isVisibleTo(section)  # nothing newer here yet
    section.confirm.no_button.click()
    shop.repo.now = lambda: datetime(2026, 10, 21, 17, 40)
    redeem(shop, loan(shop, "W-2"))
    section.restore_button.click()
    assert section.confirm.isVisibleTo(section) and section.older.isVisibleTo(section)
    assert section.older.text() == ("This PC has records up to 21 Oct 2026 · 5:40 PM. Restoring this file removes"
                                    " everything after 21 Oct 2026 · 10:00 AM.")
    section.confirm.no_button.click()
    assert not section.older.isVisibleTo(section)  # Go back: it goes too
