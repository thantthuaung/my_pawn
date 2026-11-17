# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The pages the boss's phone opens, served over HTTPS on the shop Wi-Fi, and the
plain-HTTP download of the shop certificate (only while the PC shows its QR code).

Every answer comes from Signin; this file only turns web requests into its calls.
A POST must come from the page itself (its Origin), and only a registered phone's
token (an HttpOnly cookie) sees or answers requests.
"""
from __future__ import annotations

import http.cookies
import json
import re
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from phone_signin_test import pages
from phone_signin_test.certs import Certs
from phone_signin_test.signin import NotAPhone, Signin, SigninError, Waiting

COOKIE = "boss_phone"
TEN_YEARS = 10 * 365 * 24 * 3600


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _handler(signin: Signin, certs: Certs | None, secure: bool) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "PawnShopPhoneTest"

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

        # ------------------------------------------------------------ GET

        def do_GET(self) -> None:  # noqa: N802 - the http.server name
            path = self.path.split("?")[0]
            if not secure:  # port 8080: only the shop certificate
                if path == "/shop-ca.crt" and certs is not None:
                    self._send(200, certs.ca_der, "application/x-x509-ca-cert",
                               {"Content-Disposition": 'attachment; filename="shop-ca.crt"'})
                elif path == "/" and certs is not None:
                    self._html(pages.certificate_page(certs.fingerprint))
                else:
                    self._send(404, b"Not here", "text/plain")
                return
            if path == "/icon.svg":
                self._send(200, pages.ICON.encode(), "image/svg+xml")
            elif path == "/" or re.fullmatch(r"/r/[\w-]+", path):
                highlight = path[3:] if path.startswith("/r/") else ""
                self._html(pages.phone_page(signin.settings.origin, highlight))
            elif re.fullmatch(r"/add/[\w-]+", path):
                self._html(pages.add_page(signin.settings.origin, path[5:]))
            elif path == "/api/waiting":
                try:
                    phone = signin.phone_for(self._token())
                    self._json(200, {"phone": phone.name, "requests": signin.waiting(self._token())})
                except SigninError as error:
                    self._refused(error)
            else:
                self._send(404, b"Not here", "text/plain")

        # ------------------------------------------------------------ POST

        def do_POST(self) -> None:  # noqa: N802 - the http.server name
            if not secure or self.headers.get("Origin") != signin.settings.origin:
                self._json(403, {"error": f"Open this page as {signin.settings.origin}"})
                return
            try:
                body = self._body()
                token = self._token()
                path = self.path
                if path == "/api/add/options":
                    self._send(200, signin.add_options(body["code"], body.get("name", "")).encode(), "application/json")
                elif path == "/api/add/finish":
                    phone, new_token = signin.finish_adding(body["code"], body["credential"], signin.settings.origin)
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
                else:
                    self._json(404, {"error": "Not here"})
            except SigninError as error:
                self._refused(error)
            except (KeyError, ValueError, TypeError) as error:
                self._json(400, {"error": f"Bad request: {error}"})

    return Handler


class Server:
    """One listening port in a background thread."""

    def __init__(self, signin: Signin, certs: Certs | None, port: int, secure: bool, host: str = "0.0.0.0"):
        self.httpd = _Server((host, port), _handler(signin, certs, secure))
        if secure:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.load_cert_chain(certs.laptop_chain, certs.laptop_key)
            self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


def phone_server(signin: Signin, certs: Certs, port: int | None = None, host: str = "0.0.0.0") -> Server:
    """The HTTPS pages (port 8443)."""
    return Server(signin, certs, signin.settings.port if port is None else port, True, host)


def certificate_server(signin: Signin, certs: Certs, port: int, host: str = "0.0.0.0") -> Server:
    """The plain-HTTP certificate download (port 8080): start it only while its QR shows."""
    return Server(signin, certs, port, False, host)

