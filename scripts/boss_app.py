# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""What scripts/build_boss_app.py and scripts/install_boss_app.py share: where things are,
and reading adb's answers (PHONE_APP_PLAN.md). Only the standard library, so it also runs
on the shop PC."""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

PROJECT = Path(__file__).resolve().parent.parent
ANDROID = PROJECT / "android"
DIST = PROJECT / "dist"
PACKAGE = "com.thantthuaung.pawnshop.boss"
ACTIVITY = f"{PACKAGE}/.MainActivity"
APP_NAME = "Boss OK"

# The signing key: never in the project folder (PHONE_APP_PLAN.md, "The signing key").
KEY_FOLDER = Path.home() / "PawnShopKeys"
KEY_FILE = KEY_FOLDER / "boss-ok-signing-key.p12"
KEY_ALIAS = "boss-ok"
KEYCHAIN_SERVICE = "boss-ok-signing-key"  # the Mac's Keychain item that holds its password
KEYCHAIN_ACCOUNT = "pawnshop"

ADB_EXE = "adb.exe" if sys.platform == "win32" else "adb"


def android_sdk(env: dict[str, str] | None = None, home: Path | None = None) -> Path | None:
    """The Android SDK: ANDROID_HOME, ANDROID_SDK_ROOT, or where Android's tools put it."""
    env = os.environ if env is None else env
    home = Path.home() if home is None else home
    places = [env.get("ANDROID_HOME"), env.get("ANDROID_SDK_ROOT"), home / "Library" / "Android" / "sdk"]
    if env.get("LOCALAPPDATA"):
        places.append(Path(env["LOCALAPPDATA"]) / "Android" / "Sdk")
    for place in places:
        if place and Path(place).is_dir():
            return Path(place)
    return None


def adb_path(env: dict[str, str] | None = None, home: Path | None = None) -> Path | None:
    """adb: in the project's tools folder (the shop's zip, later), else in the Android SDK."""
    bundled = PROJECT / "tools" / "platform-tools" / ADB_EXE
    if bundled.is_file():
        return bundled
    sdk = android_sdk(env, home)
    if sdk is not None and (sdk / "platform-tools" / ADB_EXE).is_file():
        return sdk / "platform-tools" / ADB_EXE
    return None


def version_key(name: str) -> tuple[int, ...]:
    """'0.0.10' after '0.0.9'."""
    return tuple(int(part) for part in re.findall(r"\d+", name))


APK_PREFIX = "Boss-OK-"  # dist/Boss-OK-<version>.apk: the file sent to a phone has a name the boss can read (0.2.2)


def apk_name(version: str) -> str:
    return f"{APK_PREFIX}{version}.apk"


def newest_apk(folder: Path = DIST) -> Path | None:
    """The newest dist/Boss-OK-<version>.apk (or an older build's boss-ok-<version>.apk)."""
    found = [(version_key(path.stem[len(APK_PREFIX):]), path) for path in folder.glob("*.apk")
             if path.stem.lower().startswith(APK_PREFIX.lower())] if folder.is_dir() else []
    return max(found)[1] if found else None


@dataclass(frozen=True)
class Device:
    serial: str
    state: str  # "device" (ready), "unauthorized" (tap Allow on the phone), "offline"
    model: str

    @property
    def wireless(self) -> bool:
        return ":" in self.serial or "_adb-tls-connect" in self.serial


def parse_devices(text: str) -> list[Device]:
    """`adb devices -l`:

        List of devices attached
        R5CT123ABC     device usb:1-1 product:dm3qxxx model:SM_S918B device:dm3q transport_id:1
        192.168.1.23:41234  unauthorized transport_id:2
    """
    found = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) < 2 or line.startswith(("List of devices", "*")):
            continue
        model = next((part.removeprefix("model:") for part in parts[2:] if part.startswith("model:")), "")
        found.append(Device(parts[0], parts[1], model.replace("_", " ")))
    return found


def connected_by_wifi(devices: list[Device]) -> Device | None:
    """The one phone already connected by Wi-Fi (Wireless debugging, paired before), if any:
    then no pairing or address is needed."""
    ready = [device for device in devices if device.wireless and device.state == "device"]
    return ready[0] if len(ready) == 1 else None


def parse_mdns(text: str, ip: str | None) -> str | None:
    """`adb mdns services`: the phone's Wireless debugging address to connect to (ip:port),
    for the phone just paired at `ip`; or, for one paired before (`ip` None), the only one.

        List of discovered mdns services
        adb-R5CT123ABC-xYz12	_adb-tls-connect._tcp	192.168.1.23:41234
    """
    found = []
    for line in text.splitlines():
        if "_adb-tls-connect._tcp" in line:
            match = re.search(r"(\d{1,3}(?:\.\d{1,3}){3}):(\d+)", line)
            if match and (ip is None or match.group(1) == ip):
                found.append(f"{match.group(1)}:{match.group(2)}")
    return found[0] if len(set(found)) == 1 else None


ADDRESS = re.compile(r"^(\d{1,3}(?:\.\d{1,3}){3}):(\d{1,5})$")


def check_address(text: str) -> str | None:
    """'192.168.1.23:37145' as typed from the phone's screen, or None if it isn't one."""
    match = ADDRESS.match(text.strip())
    if not match or not all(0 <= int(part) <= 255 for part in match.group(1).split(".")):
        return None
    return match.group(0) if 0 < int(match.group(2)) < 65536 else None


def install_args(serial: str, apk: Path) -> list[str]:
    """For the phone's own user only: plain `adb install` also puts it in Samsung's Dual Apps
    and other profiles, as copies of their own (a second, empty Boss OK). -r keeps its data."""
    return ["-s", serial, "install", "--user", "current", "-r", str(apk)]


def open_args(serial: str) -> list[str]:
    return ["-s", serial, "shell", "am", "start", "--user", "current", "-n", ACTIVITY]


# What adb says when an install fails, in plain words.
INSTALL_PROBLEMS = {
    "INSTALL_FAILED_UPDATE_INCOMPATIBLE": (
        "The Boss OK on the phone was signed with another key, so Android won't update it. "
        "Uninstall it on the phone (it must then be added again in Admin), and install again."
    ),
    "INSTALL_FAILED_VERSION_DOWNGRADE": (
        "The phone has a newer Boss OK than this one. Build the newest version and install that."
    ),
    "INSTALL_FAILED_USER_RESTRICTED": (
        "The phone refused the install. Xiaomi: Developer options → Install via USB: on. "
        "Others: tap Install on the phone when it asks."
    ),
    "INSTALL_FAILED_VERIFICATION_FAILURE": (
        "Google Play Protect stopped it. On the phone, when it asks, choose Install anyway."
    ),
    "INSTALL_FAILED_ABORTED": "The install was cancelled on the phone. Try again and tap Install.",
    "INSTALL_FAILED_INSUFFICIENT_STORAGE": "The phone is out of space. Free some, then try again.",
}


def install_problem(output: str) -> str | None:
    """None if adb said Success, else what went wrong in plain words."""
    if "Success" in output:
        return None
    for code, words in INSTALL_PROBLEMS.items():
        if code in output:
            return words
    return f"adb could not install it: {output.strip() or 'no answer'}"
