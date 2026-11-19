# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""Build the boss's phone app, "Boss OK" (PHONE_APP_PLAN.md), signed with its own key.

On the Mac, from the project folder:

    venv/bin/python scripts/build_boss_app.py            # test it, build it, sign it
    venv/bin/python scripts/build_boss_app.py --new-key  # once ever: make the signing key

The app goes to dist/Boss-OK-<version>.apk, and scripts/install_boss_app.py puts it on a
phone. It needs the Android SDK (~/Library/Android/sdk) and Java 17.

The signing key is ~/PawnShopKeys/boss-ok-signing-key.p12, never in the project folder;
its password is in this Mac's Keychain ("boss-ok-signing-key"), read here and handed to
the build without being written down. --new-key makes both, and refuses if either is
already there: a phone only takes updates signed by the key it was installed with.
"""
from __future__ import annotations

import argparse
import hashlib
import os
import re
import secrets
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from boss_app import (  # noqa: E402
    ANDROID, APP_NAME, DIST, KEY_ALIAS, KEY_FILE, KEY_FOLDER, KEYCHAIN_ACCOUNT, KEYCHAIN_SERVICE, android_sdk, apk_name,
)

BUILD_TOOLS = "36.1.0"  # as android/app/build.gradle.kts
APK_OUT = ANDROID / "app" / "build" / "outputs" / "apk" / "release" / "app-release.apk"
KEY_README = """Boss OK's signing key (the boss's phone app, Pawn Shop Counter)
================================================================

boss-ok-signing-key.p12 signs every version of the Boss OK app. Android only installs an
update signed by the same key as the app already on the phone.

Its password is NOT in this folder. On the Mac it is in the Keychain: open Keychain Access,
search "boss-ok", double-click "boss-ok-signing-key", tick Show password. Keep a copy on
paper at home, apart from the USB stick.

Copies of this file: a USB stick, and Google Drive. To check a copy is good, its SHA-256
must be:

    {file_sha256}

(Mac: shasum -a 256 boss-ok-signing-key.p12; Windows: certutil -hashfile boss-ok-signing-key.p12 SHA256)

The certificate inside (what the Boss OK app shows as "Signed by"):

    SHA-256 {cert_sha256}

If it is ever lost: the app can't be updated. Each phone uninstalls Boss OK, installs the
one signed by a new key, and is added again in Admin. No records are lost.
"""


def say(text: str) -> None:
    print(text, flush=True)


def fail(text: str) -> None:
    say(f"\n{text}")
    sys.exit(1)


def java_home() -> str:
    """Java 17 (the Android build's own)."""
    if os.environ.get("JAVA_HOME"):
        return os.environ["JAVA_HOME"]
    if sys.platform == "darwin":
        found = subprocess.run(["/usr/libexec/java_home", "-v", "17"], capture_output=True, text=True)
        if found.returncode == 0:
            return found.stdout.strip()
    fail("Java 17 is not found. Mac: brew install openjdk@17. Or set JAVA_HOME.")
    return ""


def keychain_password() -> str | None:
    if os.environ.get("BOSS_KEY_PASSWORD"):
        return os.environ["BOSS_KEY_PASSWORD"]
    if sys.platform != "darwin":
        return None
    found = subprocess.run(["security", "find-generic-password", "-a", KEYCHAIN_ACCOUNT, "-s", KEYCHAIN_SERVICE, "-w"],
                           capture_output=True, text=True)
    return found.stdout.strip() if found.returncode == 0 else None


def certificate_sha256(key_file: Path, password: str) -> str:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.serialization import pkcs12

    _, certificate, _ = pkcs12.load_key_and_certificates(key_file.read_bytes(), password.encode())
    return certificate.fingerprint(hashes.SHA256()).hex().upper()


def colons(hex_text: str) -> str:
    return ":".join(hex_text[i:i + 2] for i in range(0, len(hex_text), 2)).upper()


def new_key() -> None:
    """Once ever: the key in ~/PawnShopKeys, its password (made here) in the Keychain."""
    if sys.platform != "darwin":
        fail("Make the key on the Mac (its password goes in the Mac's Keychain).")
    if KEY_FILE.exists():
        fail(f"There is already a key: {KEY_FILE}. Nothing was changed.")
    if keychain_password() is not None:
        fail(f'The Keychain already has "{KEYCHAIN_SERVICE}". Nothing was changed.')
    password = secrets.token_urlsafe(24)
    subprocess.run(["security", "add-generic-password", "-a", KEYCHAIN_ACCOUNT, "-s", KEYCHAIN_SERVICE,
                    "-l", KEYCHAIN_SERVICE, "-j", f"The password of {KEY_FILE} (Boss OK's signing key)",
                    "-w", password], check=True)
    KEY_FOLDER.mkdir(mode=0o700, exist_ok=True)
    keytool = Path(java_home()) / "bin" / "keytool"
    made = subprocess.run([
        str(keytool), "-genkeypair", "-keystore", str(KEY_FILE), "-storetype", "PKCS12", "-alias", KEY_ALIAS,
        "-keyalg", "RSA", "-keysize", "4096", "-validity", "18250",
        "-dname", "CN=Boss OK, OU=Thant Thu Aung (Teddy), O=Pawn Shop Counter",
        "-storepass:env", "BOSS_KEY_PASSWORD", "-keypass:env", "BOSS_KEY_PASSWORD",
    ], env={**os.environ, "BOSS_KEY_PASSWORD": password}, capture_output=True, text=True)
    if made.returncode != 0:
        subprocess.run(["security", "delete-generic-password", "-a", KEYCHAIN_ACCOUNT, "-s", KEYCHAIN_SERVICE],
                       capture_output=True)
        fail(f"keytool could not make the key: {made.stderr.strip()}")
    KEY_FILE.chmod(0o600)
    file_sha256 = hashlib.sha256(KEY_FILE.read_bytes()).hexdigest()
    cert = colons(certificate_sha256(KEY_FILE, password))
    (KEY_FOLDER / "README.txt").write_text(KEY_README.format(file_sha256=file_sha256, cert_sha256=cert),
                                           encoding="utf-8")
    say(f"Made the signing key: {KEY_FILE}")
    say(f'Its password is in the Keychain as "{KEYCHAIN_SERVICE}".')
    say(f"The key file's SHA-256: {file_sha256}")
    say(f"Its certificate's SHA-256: {cert}")
    say(f"Read {KEY_FOLDER / 'README.txt'}, then copy the key to a USB stick and to Google Drive.")


def badging(apk: Path, sdk: Path) -> tuple[str, str]:
    """(versionCode, versionName), as Android reads them from the app."""
    out = subprocess.run([str(sdk / "build-tools" / BUILD_TOOLS / "aapt2"), "dump", "badging", str(apk)],
                         capture_output=True, text=True, check=True).stdout
    match = re.search(r"versionCode='(\d+)' versionName='([^']+)'", out)
    if not match:
        fail("Could not read the app's version.")
    return match.group(1), match.group(2)


def signer_sha256(apk: Path, sdk: Path) -> str:
    out = subprocess.run([str(sdk / "build-tools" / BUILD_TOOLS / "apksigner"), "verify", "--print-certs", str(apk)],
                         capture_output=True, text=True)
    match = re.search(r"Signer #1 certificate SHA-256 digest: ([0-9a-f]+)", out.stdout)
    if out.returncode != 0 or not match:
        fail(f"The app is not signed properly: {out.stderr.strip() or out.stdout.strip()}")
    return match.group(1).upper()


def build(version_code: int | None, version_name: str | None) -> None:
    sdk = android_sdk()
    if sdk is None:
        fail("The Android SDK is not found (~/Library/Android/sdk). Set ANDROID_HOME.")
    password = keychain_password()
    if not KEY_FILE.exists() or password is None:
        fail(f"The signing key is missing ({KEY_FILE}, and its password in the Keychain). Put back the copy from "
             "the USB stick or Google Drive; only on the very first build: --new-key.")
    gradlew = ANDROID / ("gradlew.bat" if sys.platform == "win32" else "gradlew")
    args = [str(gradlew), "--no-daemon", "--console=plain", "-p", str(ANDROID),
            ":app:testReleaseUnitTest", ":app:assembleRelease"]
    if version_code is not None:
        args.append(f"-PbossVersionCode={version_code}")
    if version_name is not None:
        args.append(f"-PbossVersionName={version_name}")
    env = {**os.environ, "JAVA_HOME": java_home(), "ANDROID_HOME": str(sdk),
           "BOSS_KEY_FILE": str(KEY_FILE), "BOSS_KEY_PASSWORD": password}
    APK_OUT.unlink(missing_ok=True)
    say(f"Testing and building {APP_NAME} (Gradle prints as it goes)…")
    if subprocess.run(args, env=env).returncode != 0 or not APK_OUT.exists():
        fail("The build failed (see above). Nothing was copied to dist/.")
    code, name = badging(APK_OUT, sdk)
    signer = signer_sha256(APK_OUT, sdk)
    if signer != certificate_sha256(KEY_FILE, password):
        fail("The app is signed by another key than ~/PawnShopKeys' one. Nothing was copied to dist/.")
    DIST.mkdir(exist_ok=True)
    target = DIST / apk_name(name)
    shutil.copyfile(APK_OUT, target)
    say(f"\nBuilt {APP_NAME} {name} (version code {code}): {target}")
    say(f"Its SHA-256: {hashlib.sha256(target.read_bytes()).hexdigest()}")
    say(f"Signed by the Boss OK key, certificate SHA-256 {colons(signer)}")
    say("Put it on a phone: venv/bin/python scripts/install_boss_app.py (add --wireless for Wi-Fi)")


def main() -> None:
    parser = argparse.ArgumentParser(description=f"Build {APP_NAME}, the boss's phone app.")
    parser.add_argument("--new-key", action="store_true", help="once ever: make the signing key")
    parser.add_argument("--version-code", type=int, help="another version code (to test an update)")
    parser.add_argument("--version-name", help="another version name, e.g. 0.0.1")
    options = parser.parse_args()
    if options.new_key:
        new_key()
    else:
        build(options.version_code, options.version_name)


if __name__ == "__main__":
    main()
