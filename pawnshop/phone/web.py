# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The pages the boss's phone opens, served over HTTPS on the shop Wi-Fi (at the shop's
name, with passkeys, or at the laptop's address, password only), and the plain-HTTP
download of the shop certificate (only while the PC shows its QR code).

Every answer comes from Signin; this file only turns web requests into its calls. A POST
must come from the page itself (its Origin), and only a registered phone's token (an
HttpOnly cookie, kept per address by the browser) sees or answers requests.

The Boss OK app has its own requests under /app/ (PHONE_APP_PLAN.md): its token in an
Authorization header, never a cookie, and nothing from a web page (one with an Origin).
"""
from __future__ import annotations

import http.cookies
import json
import re
import ssl
import sys
import tempfile
import threading
import urllib.parse
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from pawnshop.phone import pages
from pawnshop.phone.certs import Certs
from pawnshop.phone.signin import WAIT_LONGEST, NotAPhone, Signin, SigninError, Waiting

COOKIE = "boss_phone"
TEN_YEARS = 10 * 365 * 24 * 3600
APP_API = 1  # the Boss OK app's requests, as PHONE_APP_PLAN.md describes them


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    # Reopening the port at once after the app closes. Not on Windows: there the same
    # setting lets a second program take a port already in use.
    allow_reuse_address = sys.platform != "win32"


def _handler(signin: Signin, certs: Certs | None, secure: bool,
             new_password_problem: Callable[[str, str], str | None] | None) -> type[BaseHTTPRequestHandler]:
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
            if secure:
                self.send_header("Strict-Transport-Security", "max-age=31536000")
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data: object, headers: dict[str, str] | None = None) -> None:
            self._send(status, json.dumps(data).encode(), "application/json", headers)

        def _html(self, text: str) -> None:
            self._send(200, text.encode(), "text/html; charset=utf-8")

        def _token(self) -> str | None:
            cookie = http.cookies.SimpleCookie(self.headers.get("Cookie", ""))
            return cookie[COOKIE].value if COOKIE in cookie else None

        def _here(self) -> str:
            """This page's own origin: the name's or the address's (from the Host the phone asked for)."""
            host = self.headers.get("Host", "")
            origin = f"https://{host}"
            for known in signin.settings.origins:
                if known == origin or known == f"{origin}:443":
                    return known
            return signin.settings.qr_origin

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
            if not secure:
                self._send(404, b"Not here", "text/plain")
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
                    phone = signin.app_phone_for(token)
                    self._json(200, {"phone": phone.name, "requests": signin.waiting(token)})
                elif method == "GET" and path == "/app/wait":  # the buzz (B3): answered when a request comes
                    phone = signin.app_phone_for(token)
                    query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                    seen = query.get("seen", [""])[0]
                    timeout = float(query.get("timeout", [WAIT_LONGEST])[0])
                    self._json(200, {"phone": phone.name, "requests": signin.wait_for_request(token, seen, timeout)})
                elif method == "GET" and path == "/app/history":
                    signin.app_phone_for(token)
                    self._json(200, {"requests": signin.history(token)})
                elif method == "POST" and path == "/app/add":
                    body = self._body()
                    phone, new_token = signin.add_app(body["code"], body.get("name", ""), body["key"], body["proof"])
                    self._json(200, {"phone": phone.name, "token": new_token, "computer": signin.computer})
                elif method == "POST" and path in ("/app/approve", "/app/password", "/app/refuse"):
                    body = self._body()
                    signin.app_phone_for(token)
                    if path == "/app/approve":
                        request = signin.approve_in_app(token, body["id"], body["signature"])
                    elif path == "/app/password":
                        request = signin.approve_with_password(token, body["id"], body.get("password", ""))
                    else:
                        request = signin.refuse(token, body["id"])
                    self._json(200, {"status": request.status})
                elif method == "POST" and path == "/app/change-password" and new_password_problem is not None:
                    body = self._body()
                    signin.app_phone_for(token)
                    signin.change_password(token, body.get("current", ""), body.get("new", ""),
                                           body.get("repeat", ""), new_password_problem)
                    self._json(200, {"changed": True})
                else:
                    self._json(404, {"error": "Not here"})
            except SigninError as error:
                self._refused(error)
            except (KeyError, ValueError, TypeError) as error:
                self._json(400, {"error": f"Bad request: {error}"})

        # ------------------------------------------------------------ GET

        def do_GET(self) -> None:  # noqa: N802 - the http.server name
            path = self.path.split("?")[0]
            if path.startswith("/app/"):
                self._app("GET", path)
                return
            if not secure:  # port 8080: only the shop certificate
                if path == "/shop-ca.crt" and certs is not None:
                    self._send(200, certs.ca_der, "application/x-x509-ca-cert",
                               {"Content-Disposition": 'attachment; filename="shop-ca.crt"'})
                elif path == "/" and certs is not None:
                    self._html(pages.certificate_page(certs.fingerprint))
                else:
                    self._send(404, b"Not here", "text/plain")
                return
            here = self._here()
            passkeys = signin.passkeys_at(here)
            if path == "/icon.svg":
                self._send(200, pages.ICON.encode(), "image/svg+xml")
            elif path == "/" or re.fullmatch(r"/r/[\w-]+", path):
                highlight = path[3:] if path.startswith("/r/") else ""
                self._html(pages.phone_page(here, highlight, passkeys))
            elif re.fullmatch(r"/add/[\w-]+", path):
                self._html(pages.add_page(here, path[5:], passkeys))
            elif path == "/api/waiting":
                try:
                    phone = signin.phone_for(self._token())
                    self._json(200, {"phone": phone.name, "passkey": passkeys and phone.has_passkey,
                                     "requests": signin.waiting(self._token())})
                except SigninError as error:
                    self._refused(error)
            else:
                self._send(404, b"Not here", "text/plain")

        # ------------------------------------------------------------ POST

        def do_POST(self) -> None:  # noqa: N802 - the http.server name
            if self.path.split("?")[0].startswith("/app/"):
                self._app("POST", self.path.split("?")[0])
                return
            origin = self.headers.get("Origin")
            if not secure or origin not in signin.settings.origins:
                self._json(403, {"error": f"Open this page as {signin.settings.qr_origin}"})
                return
            try:
                body = self._body()
                token = self._token()
                path = self.path
                if path == "/api/add/options":
                    self._send(200, signin.add_options(body["code"], body.get("name", ""), origin).encode(),
                               "application/json")
                elif path in ("/api/add/finish", "/api/add/plain"):
                    if path == "/api/add/finish":
                        phone, new_token = signin.finish_adding(body["code"], body["credential"], origin)
                    else:
                        phone, new_token = signin.add_without_passkey(body["code"], body.get("name", ""), origin)
                    cookie = f"{COOKIE}={new_token}; Path=/; Max-Age={TEN_YEARS}; HttpOnly; Secure; SameSite=Strict"
                    self._json(200, {"phone": phone.name}, {"Set-Cookie": cookie})
                elif path == "/api/approve/options":
                    self._send(200, signin.approve_options(token, body["id"]).encode(), "application/json")
                elif path == "/api/approve":
                    request = signin.approve(token, body["id"], body["credential"])
                    self._json(200, {"status": request.status})
                elif path == "/api/password":
                    request = signin.approve_with_password(token, body["id"], body.get("password", ""))
                    self._json(200, {"status": request.status})
                elif path == "/api/refuse":
                    request = signin.refuse(token, body["id"])
                    self._json(200, {"status": request.status})
                elif path == "/api/change-password" and new_password_problem is not None:
                    signin.change_password(token, body.get("current", ""), body.get("new", ""),
                                           body.get("repeat", ""), new_password_problem)
                    self._json(200, {"changed": True})
                else:
                    self._json(404, {"error": "Not here"})
            except SigninError as error:
                self._refused(error)
            except (KeyError, ValueError, TypeError) as error:
                self._json(400, {"error": f"Bad request: {error}"})

    return Handler


class Server:
    """One listening port in a background thread."""

    def __init__(self, signin: Signin, certs: Certs | None, port: int, secure: bool, host: str = "0.0.0.0",
                 new_password_problem: Callable[[str, str], str | None] | None = None):
        self.httpd = _Server((host, port), _handler(signin, certs, secure, new_password_problem))
        if secure:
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
                 new_password_problem: Callable[[str, str], str | None] | None = None) -> Server:
    """The HTTPS pages (port 8443)."""
    return Server(signin, certs, signin.settings.port if port is None else port, True, host, new_password_problem)


def certificate_server(signin: Signin, certs: Certs, port: int, host: str = "0.0.0.0") -> Server:
    """The plain-HTTP certificate download (port 8080): start it only while its QR shows."""
    return Server(signin, certs, port, False, host)
