# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""How much battery Boss OK uses on a phone (Boss OK 0.3.0 keeps a copy of the records up to date
in the background all day): Android's own battery statistics, read with adb.

    venv/bin/python scripts/boss_battery.py start    # the measurement starts now (Android's statistics reset)
    venv/bin/python scripts/boss_battery.py read     # what Boss OK used since then

The phone must be connected (USB, or Wireless debugging: scripts/install_boss_app.py). Charging
the phone to full resets Android's statistics too: read before charging it, or the measurement
starts again from that charge. On the phone itself: Settings → Battery → Battery usage → Boss OK.
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from boss_app import PACKAGE, adb_path  # noqa: E402


def adb(*args: str, serial: str | None = None) -> str:
    command = [str(adb_path())] + (["-s", serial] if serial else []) + list(args)
    return subprocess.run(command, capture_output=True, text=True, timeout=120).stdout


def app_uid(serial: str | None) -> str:
    """Boss OK's user id as the statistics name it: u0a220 for 10220."""
    found = re.search(r"(?:appId|userId)=(\d+)", adb("shell", "dumpsys", "package", PACKAGE, serial=serial))
    if not found:
        raise SystemExit("Boss OK is not on this phone")
    return f"u0a{int(found.group(1)) - 10000}"


def battery_level(serial: str | None) -> str:
    found = re.search(r"level: (\d+)", adb("shell", "dumpsys", "battery", serial=serial))
    return f"{found.group(1)}%" if found else "?"


def read(serial: str | None) -> list[str]:
    stats = adb("shell", "dumpsys", "batterystats", serial=serial)
    uid = app_uid(serial)
    lines = [f"Battery now: {battery_level(serial)}"]
    charged = stats.split("Statistics since last charge:", 1)[-1]
    since = re.search(r"Time on battery: ([^(\n]+)", charged)
    if since:
        lines.append(f"On battery since the measurement started (or the last full charge): {since.group(1).strip()}")
    used = re.search(r"Discharge: ([\d.]+) mAh", stats)
    if used:
        lines.append(f"The phone used: {used.group(1)} mAh in all")
    estimated = re.search(rf"^\s*UID {uid}: ([\d.]+)(.*)$", stats, re.MULTILINE)
    lines.append(f"Boss OK used: {estimated.group(1)} mAh ({estimated.group(2).strip()})" if estimated
                 else "Boss OK used: too little to be listed")
    total = re.search(r"Computed drain: ([\d.]+)", stats)
    if estimated and total and float(total.group(1)) > 0:
        lines.append(f"Boss OK's share of what the phone used: {100 * float(estimated.group(1)) / float(total.group(1)):.1f}%")
    return lines


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    serial = args[1] if len(args) > 1 else None
    if not args or args[0] not in ("start", "read"):
        print(__doc__)
        return 2
    if args[0] == "start":
        adb("shell", "dumpsys", "batterystats", "--reset", serial=serial)
        print(f"The measurement started: battery {battery_level(serial)}. Read it tomorrow: "
              f"venv/bin/python scripts/boss_battery.py read")
        return 0
    print("\n".join(read(serial)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
