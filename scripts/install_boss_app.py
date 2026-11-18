# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Put the boss's phone app, "Boss OK", on a phone with adb, and open it (PHONE_APP_PLAN.md).

From the project folder, with the phone's Developer options on:

    venv/bin/python scripts/install_boss_app.py              # by USB cable (USB debugging on)
    venv/bin/python scripts/install_boss_app.py --wireless   # by Wi-Fi (Wireless debugging on)

It installs the newest dist/boss-ok-<version>.apk (or the .apk named). Installing over the
app already on the phone keeps its data. --wireless asks for what the phone's Wireless
debugging screen shows: the pairing address and code, the first time on that phone.
"""
from __future__ import annotations

import argparse
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from boss_app import (  # noqa: E402
    APP_NAME, Device, adb_path, check_address, connected_by_wifi, install_args, install_problem, newest_apk, open_args,
    parse_devices, parse_mdns,
)

WAIT_SECONDS = 90


def say(text: str) -> None:
    print(text, flush=True)


def fail(text: str) -> None:
    say(f"\n{text}")
    sys.exit(1)


class Adb:
    def __init__(self, path: Path):
        self.path = path

    def run(self, *args: str, timeout: int = 120) -> str:
        done = subprocess.run([str(self.path), *args], capture_output=True, text=True, timeout=timeout)
        return (done.stdout + done.stderr).strip()

    def devices(self) -> list[Device]:
        return parse_devices(self.run("devices", "-l"))


def wait_for_phone(adb: Adb, serial: str | None, wireless: bool) -> Device:
    """The one phone, ready: waits while it is unplugged, or until Allow is tapped on it."""
    told = ""
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        found = [d for d in adb.devices() if (serial is None or d.serial == serial) and d.wireless == wireless]
        ready = [d for d in found if d.state == "device"]
        if len(ready) == 1:
            return ready[0]
        if len(ready) > 1:
            fail("More than one phone is connected: " + ", ".join(f"{d.model or d.serial} ({d.serial})" for d in ready)
                 + ". Unplug the others, or add --serial with the one to use.")
        if any(d.state == "unauthorized" for d in found):
            text = ("On the phone: “Allow USB debugging?” → tick “Always allow from this computer” → Allow."
                    if not wireless else "On the phone, allow this computer when it asks.")
        elif wireless:
            text = "Waiting for the phone on the Wi-Fi…"
        else:
            text = ("Waiting for the phone: plug it in with a USB cable, with USB debugging on "
                    "(Settings → Developer options → USB debugging).")
        if text != told:
            say(text)
            told = text
        time.sleep(2)
    fail("No phone answered. Check the cable (a data cable, not charge-only) and USB debugging, then try again.")
    raise AssertionError


def ask(question: str) -> str:
    try:
        return input(question).strip()
    except EOFError:
        return ""


def connect_wireless(adb: Adb) -> str:
    """Pairs (the first time) and connects by Wi-Fi: the phone's ip:port to use."""
    say("On the phone: Settings → Developer options → Wireless debugging (tap the words) → "
        "Pair device with pairing code.")
    pairing = ask("Type the “IP address & Port” it shows (Enter if this phone was paired before): ")
    ip = None
    if pairing:
        pairing = check_address(pairing) or fail(f"“{pairing}” is not an address like 192.168.1.23:37145.")
        code = ask("Type the “Wi-Fi pairing code” (6 digits): ")
        out = adb.run("pair", pairing, code, timeout=60)
        if "Successfully paired" not in out:
            fail(f"Pairing did not work: {out}. Open Pair device with pairing code again (each code works once).")
        say("Paired.")
        ip = pairing.split(":")[0]
    address = None
    for _ in range(5):  # the phone announces its address on the Wi-Fi (paired before: the only one there)
        address = parse_mdns(adb.run("mdns", "services"), ip)
        if address:
            break
        time.sleep(1)
    if address is None:
        typed = ask("Type the “IP address & Port” at the top of the Wireless debugging screen "
                    "(not the pairing one): ")
        address = check_address(typed) or fail(f"“{typed}” is not an address like 192.168.1.23:41234.")
    out = adb.run("connect", address, timeout=30)
    if "connected to" not in out:
        fail(f"Could not connect to {address}: {out}. Is the phone on the same Wi-Fi as this computer?")
    say(f"Connected by Wi-Fi to {address}.")
    return address


def main() -> None:
    parser = argparse.ArgumentParser(description=f"Put {APP_NAME} on a phone.")
    parser.add_argument("apk", nargs="?", type=Path, help="the app to install (default: the newest in dist/)")
    parser.add_argument("--wireless", action="store_true", help="by Wi-Fi (Wireless debugging), not a cable")
    parser.add_argument("--serial", help="which phone, when more than one is connected")
    options = parser.parse_args()

    apk = options.apk or newest_apk()
    if apk is None or not apk.is_file():
        fail("No app to install. Build it first: venv/bin/python scripts/build_boss_app.py")
    found = adb_path()
    if found is None:
        fail("adb is not found. It comes with the Android SDK (platform-tools).")
    adb = Adb(found)
    adb.run("start-server", timeout=60)
    serial = options.serial
    if options.wireless and serial is None:
        already = connected_by_wifi(adb.devices())  # paired before and still connected: nothing to type
        serial = already.serial if already else connect_wireless(adb)
    phone = wait_for_phone(adb, serial, options.wireless)
    say(f"Installing {apk.name} on {phone.model or phone.serial}…")
    problem = install_problem(adb.run(*install_args(phone.serial, apk), timeout=300))
    if problem:
        fail(problem)
    adb.run(*open_args(phone.serial), timeout=30)
    say(f"Done: {APP_NAME} is on {phone.model or phone.serial}. It opens on the phone in a moment.")


if __name__ == "__main__":
    main()
