# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The phone link: what the Boss OK app asks the laptop, over HTTPS on the shop Wi-Fi
(spec 6.12; PHONE_APP_PLAN.md, "B1: what the laptop answers the app").

Every answer comes from Signin; this file only turns web requests into its calls. The
app's token comes in an Authorization header, and nothing from a web page (a request
with an Origin) is answered. Anything not under /app/ is "Not here".
"""
from __future__ import annotations

import json
import ssl
import sys
import tempfile
import threading
import urllib.parse
from collections.abc import Callable
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from pawnshop.phone.certs import Certs
from pawnshop.phone.restore import PhoneRestore
from pawnshop.phone.signin import WAIT_LONGEST, NotAPhone, Signin, SigninError, Waiting

# The Boss OK app's requests, as PHONE_APP_PLAN.md describes them (2: Items to fetch, Look up;
# 3: Look up by the receipt's first line; 4: the closing summary and the Today page; 5: the live copy)
APP_API = 5
NOT_HERE = b"Not here. Scan Admin's QR code in the Boss OK app."


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # Reopening the port at once after the app closes. Not on Windows: there the same
    # setting lets a second program take a port already in use.
    allow_reuse_address = sys.platform != "win32"


def note_newer(phone: str, newer) -> str:
    """The note for a phone that had newer records than this PC (History, Admin and the phone say the same)."""
    from pawnshop.ui import strings as s

    return s.copy_newer_text(phone, newer)


def _handler(signin: Signin, new_password_problem: Callable[[str, str], str | None] | None,
             restore: PhoneRestore | None = None) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "PawnShop"

        def log_message(self, format: str, *args: object) -> None:  # noqa: A002 - quiet: Signin keeps the log
            pass

        # ------------------------------------------------------------ helpers

        def _send(self, status: int, body: bytes, kind: str, headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data: object, headers: dict[str, str] | None = None) -> None:
            self._send(status, json.dumps(data).encode(), "application/json", headers)

        def _body(self) -> dict:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length > 64_000:
                raise SigninError("Too much data")
            return json.loads(self.rfile.read(length) or b"{}")

        def _refused(self, error: SigninError) -> None:
            data = {"error": str(error), "not_a_phone": isinstance(error, NotAPhone)}
            if isinstance(error, Waiting):
                data["wait"] = error.seconds
            self._json(403 if isinstance(error, NotAPhone) else 400, data)

        # ------------------------------------------------------------ the Boss OK app

        def _app(self, method: str, path: str) -> None:
            """The app's requests: its token in a header; never a web page's (an Origin)."""
            if not path.startswith("/app/"):
                self._send(404, NOT_HERE, "text/plain; charset=utf-8")
                return
            if self.headers.get("Origin") is not None:
                self._json(403, {"error": "Only the Boss OK app", "not_a_phone": True})
                return
            auth = self.headers.get("Authorization", "")
            token = auth[len("Bearer "):] if auth.startswith("Bearer ") else None
            try:
                if method == "GET" and path == "/app/hello":
                    self._json(200, {"app": "pawnshop", "api": APP_API, "computer": signin.computer})
                elif method == "GET" and path == "/app/requests":
                    phone = signin.phone_for(token)
                    self._json(200, {"phone": phone.name, "kind": phone.kind, "requests": signin.waiting(token)})
                elif method == "GET" and path == "/app/wait":  # the buzz: answered when a request or an item comes
                    phone = signin.phone_for(token)
                    query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    seen = query.get("seen", [""])[0]
                    timeout = float(query.get("timeout", [WAIT_LONGEST])[0])
                    after = int(query["items"][0]) if query.get("items", [""])[0].strip() else None
                    # 0.2.4: the newest closing summary the phone has (an older app doesn't ask)
                    had = int(query["summary"][0]) if query.get("summary", [""])[0].strip() else None
                    if had is not None:
                        signin.summary_had(token, had)  # the one it has: logged as got, once
                    # 0.3.0: the change number its copy has (an older app doesn't say)
                    copy = int(query["copy"][0]) if query.get("copy", [""])[0].strip() else None
                    if copy is not None:
                        signin.copy_at(token, copy)
                    with signin.answering():
                        requests, latest = signin.wait_for_request(token, seen, timeout, after, had, copy)
                        new = signin.items_after(token, after) if after is not None and latest > after else []
                        answer = {"phone": phone.name, "kind": phone.kind, "requests": requests,
                                  "items": {"latest": latest, "new": new}}
                        summary = signin.summary_for(token, had) if had is not None else None
                        if had is not None:
                            answer["summary"] = summary
                        latest_copy = signin.copy_latest(token) if copy is not None else None
                        if latest_copy is not None:  # the shop's backup phone only (an approval phone keeps none)
                            answer["copy"] = latest_copy
                        new_code = signin.code_for(token)  # 24 Nov 2026: its new restore code, until it took it
                        if new_code is not None:
                            answer["restore_code"] = new_code
                        self._json(200, answer)
                        if summary is not None:  # it went out: logged when the phone says it has it
                            signin.summary_sent(token, summary["id"])
                elif method == "GET" and path == "/app/today":  # 0.2.4: the Today page
                    self._json(200, signin.today(token))
                elif method == "GET" and path == "/app/copy/changes":  # 0.3.0: the live copy
                    query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    after = int(query.get("after", ["0"])[0])
                    limit = int(query["limit"][0]) if query.get("limit", [""])[0].strip() else None
                    if after < 0 or (limit is not None and not 1 <= limit <= 5000):
                        raise ValueError("after must be 0 or more, and limit from 1 to 5000")
                    self._json(200, signin.copy_changes(token, after, query.get("generation", [""])[0], limit))
                elif method == "GET" and path == "/app/copy/full":
                    query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    had = int(query["had"][0]) if query.get("had", [""])[0].strip() else 0
                    full = signin.copy_full(token, had, query.get("generation", [""])[0], query.get("newest", [""])[0],
                                            note_newer)
                    self._send(200, full.body, "application/gzip", {"X-Copy-Change": str(full.change)})
                    signin.copy_full_sent(token, full.change, query.get("reason", ["asked"])[0][:20])  # it went out
                elif method == "POST" and path == "/app/restore-code/taken":  # 24 Nov 2026: the backup phone has it
                    body = self._body()
                    self._json(200, {"taken": signin.code_taken(token, int(body["id"]))})
                elif method == "POST" and path == "/app/restore-code/wrong":  # wrong restore codes typed on it
                    body = self._body()
                    tries = body.get("tries")
                    self._json(200, {"logged": signin.code_wrong(token, tries if isinstance(tries, list) else [])})
                elif method == "POST" and path == "/app/copy/deleted":  # the phone deleted its copy by itself
                    body = self._body()
                    signin.copy_deleted(token, str(body.get("on", "")), str(body.get("reason", "")))
                    self._json(200, {"logged": True})
                elif method == "GET" and path == "/app/copy/fingerprint":
                    query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    change = int(query["change"][0]) if query.get("change", [""])[0].strip() else None
                    self._json(200, signin.copy_fingerprint(token, change, query.get("mine", [""])[0]))
                elif method == "GET" and path == "/app/items":
                    self._json(200, signin.items(token))
                elif method == "GET" and path.startswith("/app/items/") and path[len("/app/items/"):].isdigit():
                    self._json(200, signin.item(token, int(path[len("/app/items/"):])))
                elif method == "POST" and path == "/app/items/done":
                    body = self._body()
                    self._json(200, signin.item_done(token, int(body["id"]), bool(body.get("done", True))))
                elif method == "GET" and path == "/app/lookup":
                    query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    self._json(200, signin.lookup(token, query.get("code", [""])[0]))
                elif method == "GET" and path == "/app/find":  # 0.2.3: by the receipt's first line
                    query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    day = date.fromisoformat(query.get("date", [""])[0])
                    typed = query.get("amount", [""])[0].replace(",", "").strip()
                    amount = int(typed) if typed else None
                    if amount is not None and amount <= 0:
                        raise ValueError("the amount must be more than 0")
                    self._json(200, signin.find(token, day, amount))
                elif method == "GET" and path.startswith("/app/loans/") and path[len("/app/loans/"):].isdigit():
                    self._json(200, signin.loan(token, int(path[len("/app/loans/"):])))
                elif method == "GET" and path == "/app/history":
                    self._json(200, {"requests": signin.history(token)})
                elif path.startswith("/app/restore/") and restore is not None:  # 0.3.0: a PC restored from a phone
                    query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    arg = lambda name: query.get(name, [""])[0]  # noqa: E731
                    if method == "POST" and path == "/app/restore/copy":  # the copy itself: gzip, as it is
                        restore.receive(arg("code"), arg("phone"), arg("key"), arg("proof"), arg("ticket"), arg("kind"),
                                        arg("made"), self.rfile, int(self.headers.get("Content-Length", "0") or 0))
                        self._json(200, {"state": "checking"})
                    elif method == "GET" and path == "/app/restore/state":
                        self._json(200, restore.answer(arg("code"), arg("ticket")))
                    elif method == "POST" and path == "/app/restore/cancel":
                        restore.cancel(str(self._body().get("code", "")), by_phone=True)
                        self._json(200, {"state": "cancelled"})
                    else:
                        self._json(404, {"error": "Not here"})
                elif method == "POST" and path == "/app/add":
                    body = self._body()
                    phone, new_token = signin.add_app(body["code"], body.get("name", ""), body["key"], body["proof"])
                    self._json(200, {"phone": phone.name, "token": new_token, "computer": signin.computer,
                                     "kind": phone.kind})
                elif method == "POST" and path in ("/app/approve", "/app/password", "/app/refuse"):
                    body = self._body()
                    signin.phone_for(token)
                    if path == "/app/approve":
                        request = signin.approve_in_app(token, body["id"], body["signature"])
                    elif path == "/app/password":
                        request = signin.approve_with_password(token, body["id"], body.get("password", ""))
                    else:
                        request = signin.refuse(token, body["id"])
                    self._json(200, {"status": request.status})
                elif method == "POST" and path == "/app/change-password" and new_password_problem is not None:
                    body = self._body()
                    signin.change_password(token, body.get("current", ""), body.get("new", ""),
                                           body.get("repeat", ""), new_password_problem)
                    self._json(200, {"changed": True})
                else:
                    self._json(404, {"error": "Not here"})
            except SigninError as error:
                self._refused(error)
            except (KeyError, ValueError, TypeError) as error:
                self._json(400, {"error": f"Bad request: {error}"})

        def do_GET(self) -> None:  # noqa: N802 - the http.server name
            self._app("GET", urllib.parse.urlparse(self.path).path)

        def do_POST(self) -> None:  # noqa: N802 - the http.server name
            self._app("POST", urllib.parse.urlparse(self.path).path)

    return Handler


class Server:
    """The phone link: one HTTPS port, in a background thread."""

    def __init__(self, signin: Signin, certs: Certs, port: int, host: str = "0.0.0.0",
                 new_password_problem: Callable[[str, str], str | None] | None = None,
                 restore: PhoneRestore | None = None):
        self.httpd = _Server((host, port), _handler(signin, new_password_problem, restore))
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        with tempfile.TemporaryDirectory(prefix="pawnshop-phone-") as folder:  # read once, then gone
            chain, key = certs.write(Path(folder))
            context.load_cert_chain(chain, key)
        self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


def phone_server(signin: Signin, certs: Certs, port: int | None = None, host: str = "0.0.0.0",
                 new_password_problem: Callable[[str, str], str | None] | None = None,
                 restore: PhoneRestore | None = None) -> Server:
    """The phone link (port 8443, a setting); `restore`: a PC restored from a phone (0.3.0)."""
    return Server(signin, certs, signin.settings.port if port is None else port, host, new_password_problem, restore)
