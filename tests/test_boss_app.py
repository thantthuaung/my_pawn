# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
"""The boss's phone app, stage B0 (PHONE_APP_PLAN.md): the install script reads adb's
answers and says what went wrong in plain words; the SDK, adb and the newest app are
found; and the app's project keeps its rules: exact versions, Gradle's download checked,
the package name never changing, and never a signing key or its password in the project.
(The app's own Kotlin tests run when scripts/build_boss_app.py builds it.)"""
import os
import re
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parent.parent
ANDROID = PROJECT / "android"
sys.path.insert(0, str(PROJECT / "scripts"))
import boss_app  # noqa: E402


# ============================================================== installing


def test_adb_devices_are_read_with_their_state_and_model():
    text = """List of devices attached
R5CT123ABC             device usb:1-1 product:dm3qxxx model:SM_S918B device:dm3q transport_id:1
192.168.1.23:41234     unauthorized transport_id:2
emulator-5554          offline transport_id:3

"""
    devices = boss_app.parse_devices(text)
    assert devices == [
        boss_app.Device("R5CT123ABC", "device", "SM S918B"),
        boss_app.Device("192.168.1.23:41234", "unauthorized", ""),
        boss_app.Device("emulator-5554", "offline", ""),
    ]
    assert [device.wireless for device in devices] == [False, True, False]
    assert boss_app.parse_devices("* daemon started successfully\nList of devices attached\n\n") == []


def test_a_phone_already_connected_by_wifi_is_used_as_it_is():
    phone = boss_app.Device("adb-R5CT20M82MW-LdJyFX._adb-tls-connect._tcp", "device", "SM S908E")
    cable = boss_app.Device("R5CT20M82MW", "device", "SM S908E")
    assert boss_app.connected_by_wifi([phone, cable]) == phone
    assert boss_app.connected_by_wifi([cable]) is None  # a cable: not Wi-Fi
    assert boss_app.connected_by_wifi([phone, boss_app.Device("192.168.1.40:5555", "device", "")]) is None  # which one?
    assert boss_app.connected_by_wifi([boss_app.Device("192.168.1.40:5555", "unauthorized", "")]) is None


def test_the_wireless_address_is_the_paired_phones():
    text = """List of discovered mdns services
adb-R5CT123ABC-xYz12\t_adb-tls-pairing._tcp\t192.168.1.23:37145
adb-R5CT123ABC-xYz12\t_adb-tls-connect._tcp\t192.168.1.23:41234
adb-OTHER-abc\t_adb-tls-connect._tcp\t192.168.1.40:39999
"""
    assert boss_app.parse_mdns(text, "192.168.1.23") == "192.168.1.23:41234"  # not the pairing one
    assert boss_app.parse_mdns(text, "192.168.1.99") is None
    assert boss_app.parse_mdns(text, None) is None  # paired before, but two phones: ask which
    one = "adb-R5CT123ABC-xYz12\t_adb-tls-connect._tcp\t192.168.1.23:41234\n"
    assert boss_app.parse_mdns(one, None) == "192.168.1.23:41234"


@pytest.mark.parametrize("typed, address", [
    ("192.168.1.23:37145", "192.168.1.23:37145"),
    (" 10.0.0.5:5555 ", "10.0.0.5:5555"),
    ("192.168.1.23", None),
    ("192.168.1.300:5555", None),
    ("192.168.1.23:70000", None),
    ("pawnshop.lan:8443", None),
])
def test_an_address_typed_from_the_phones_screen_is_checked(typed, address):
    assert boss_app.check_address(typed) == address


def test_the_newest_app_is_the_one_installed(tmp_path):
    for name in ("boss-ok-0.0.9.apk", "boss-ok-0.0.10.apk", "boss-ok-0.0.2.apk", "notes.txt", "other.apk"):
        (tmp_path / name).write_text("x")
    assert boss_app.newest_apk(tmp_path) == tmp_path / "boss-ok-0.0.10.apk"  # 10 after 9, not as text
    assert boss_app.newest_apk(tmp_path / "missing") is None
    (tmp_path / "Boss-OK-0.2.2.apk").write_text("x")  # 0.2.2 on: the name the boss sees when it is sent to him
    assert boss_app.newest_apk(tmp_path) == tmp_path / "Boss-OK-0.2.2.apk"


def test_the_built_app_is_named_for_the_boss_to_read():
    """Boss OK 0.2.2: dist/Boss-OK-<version>.apk, the file sent in Viber or Telegram."""
    assert boss_app.apk_name("0.2.2") == "Boss-OK-0.2.2.apk"
    build = (PROJECT / "scripts" / "build_boss_app.py").read_text(encoding="utf-8")
    assert "target = DIST / apk_name(name)" in build


def test_the_sdk_and_adb_are_found_where_android_puts_them(tmp_path, monkeypatch):
    monkeypatch.setattr(boss_app, "PROJECT", tmp_path / "project")
    home = tmp_path / "home"
    sdk = home / "Library" / "Android" / "sdk"
    (sdk / "platform-tools").mkdir(parents=True)
    (sdk / "platform-tools" / boss_app.ADB_EXE).write_text("")
    assert boss_app.android_sdk({}, home) == sdk  # the Mac
    assert boss_app.adb_path({}, home) == sdk / "platform-tools" / boss_app.ADB_EXE
    other = tmp_path / "other"
    other.mkdir()
    assert boss_app.android_sdk({"ANDROID_HOME": str(other)}, home) == other  # ANDROID_HOME first
    windows = tmp_path / "local" / "Android" / "Sdk"
    windows.mkdir(parents=True)
    assert boss_app.android_sdk({"LOCALAPPDATA": str(tmp_path / "local")}, tmp_path / "nobody") == windows
    assert boss_app.android_sdk({}, tmp_path / "nobody") is None
    bundled = tmp_path / "project" / "tools" / "platform-tools"  # the shop's zip: its own adb first
    bundled.mkdir(parents=True)
    (bundled / boss_app.ADB_EXE).write_text("")
    assert boss_app.adb_path({}, home) == bundled / boss_app.ADB_EXE


def test_it_installs_and_opens_for_the_phones_own_user_only(tmp_path):
    """Not also in Samsung's Dual Apps or Secure Folder: there it would be a second, empty
    Boss OK (found on the owner's Samsung, 18 Nov 2026). Installing over it keeps its data."""
    apk = tmp_path / "boss-ok-0.0.2.apk"
    assert boss_app.install_args("R5CT", apk) == ["-s", "R5CT", "install", "--user", "current", "-r", str(apk)]
    assert boss_app.open_args("R5CT") == ["-s", "R5CT", "shell", "am", "start", "--user", "current", "-n",
                                          "com.thantthuaung.pawnshop.boss/.MainActivity"]


def test_a_failed_install_is_said_in_plain_words():
    assert boss_app.install_problem("Performing Streamed Install\nSuccess") is None
    assert "another key" in boss_app.install_problem(
        "adb: failed to install boss-ok-0.0.2.apk: Failure [INSTALL_FAILED_UPDATE_INCOMPATIBLE: "
        "Existing package com.thantthuaung.pawnshop.boss signatures do not match newer version; ignoring!]")
    assert "newer" in boss_app.install_problem("Failure [INSTALL_FAILED_VERSION_DOWNGRADE]")
    assert "Install via USB" in boss_app.install_problem("Failure [INSTALL_FAILED_USER_RESTRICTED: Install canceled]")
    assert boss_app.install_problem("") == "adb could not install it: no answer"


# ============================================================== the app's project


def project_files():
    skip = {".git", "venv", ".venv", "__pycache__", ".pytest_cache"}
    skip_paths = {str(ANDROID / name) for name in (".gradle", ".kotlin", "build", "app/build")}
    for here, folders, names in os.walk(PROJECT):
        folders[:] = [name for name in folders if name not in skip and os.path.join(here, name) not in skip_paths]
        yield from (Path(here, name) for name in names)


def test_the_signing_key_and_its_password_are_never_in_the_project():
    keys = [path for path in project_files() if path.suffix.lower() in {".p12", ".jks", ".keystore", ".pfx"}]
    assert keys == []
    assert not boss_app.KEY_FILE.is_relative_to(PROJECT) and boss_app.KEY_FILE.parent == Path.home() / "PawnShopKeys"
    ignored = (PROJECT / ".gitignore").read_text(encoding="utf-8").split()
    assert {"*.p12", "*.jks", "*.keystore", "*.apk"} <= set(ignored)
    gradle = (ANDROID / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    # The build gets the key's place and password from scripts/build_boss_app.py, never from a file.
    assert 'System.getenv("BOSS_KEY_FILE")' in gradle and 'System.getenv("BOSS_KEY_PASSWORD")' in gradle
    assert not re.search(r'(store|key)Password\s*=\s*"', gradle)
    assert not (ANDROID / "keystore.properties").exists() and not (ANDROID / "local.properties").exists()


def test_the_apps_project_pins_exact_versions_and_checks_gradles_download():
    wrapper = (ANDROID / "gradle" / "wrapper" / "gradle-wrapper.properties").read_text(encoding="utf-8")
    assert "distributions/gradle-9.8.2-bin.zip" in wrapper
    assert re.search(r"^distributionSha256Sum=[0-9a-f]{64}$", wrapper, re.MULTILINE)
    assert 'id("com.android.application") version "9.5.0"' in (ANDROID / "build.gradle.kts").read_text(encoding="utf-8")
    for name in ("settings.gradle.kts", "build.gradle.kts", "app/build.gradle.kts"):
        text = (ANDROID / name).read_text(encoding="utf-8")
        for version in re.findall(r'"[\w.-]+:[\w.-]+:([^"]+)"', text) + re.findall(r'version "([^"]+)"', text):
            assert re.fullmatch(r"\d+(\.\d+)*", version), f"{name}: {version} is not an exact version"


def test_the_app_brings_its_own_burmese_font_and_its_licence():
    """Phones in Myanmar may have a Zawgyi system font: the app draws Unicode Burmese with its
    own Noto Sans Myanmar (SIL Open Font License 1.1, whose text must go with it)."""
    fonts = ANDROID / "app" / "src" / "main" / "res" / "font"
    for name in ("noto_sans_myanmar_regular.ttf", "noto_sans_myanmar_bold.ttf"):
        assert (fonts / name).read_bytes()[:4] == b"\x00\x01\x00\x00", name  # a TrueType font
    licence = (ANDROID / "app" / "src" / "main" / "assets" / "fonts" / "NotoSansMyanmar-OFL.txt").read_text(encoding="utf-8")
    assert "SIL Open Font License, Version 1.1" in licence and "Noto Project Authors" in licence
    ui = (ANDROID / "app" / "src" / "main" / "kotlin" / "com" / "thantthuaung" / "pawnshop" / "boss" / "Ui.kt").read_text(
        encoding="utf-8")
    assert ui.count("Fonts.of(") >= 3  # every text, button and box


def test_the_buzz_shows_only_the_kind_and_is_private():
    """No customer's name or amount on the phone's screen or lock screen (checked on the
    virtual phone; this guards the code): the notification says the request's kind, is
    private, and its lock-screen version says only that the PC asks."""
    boss = ANDROID / "app" / "src" / "main" / "kotlin" / "com" / "thantthuaung" / "pawnshop" / "boss"
    buzz = (boss / "Buzz.kt").read_text(encoding="utf-8")
    ask = buzz[buzz.index("fun ask("):buzz.index("fun clear(")]
    assert ".setContentText(request.kind)" in ask and "request.action" not in ask
    assert ".setVisibility(Notification.VISIBILITY_PRIVATE)" in ask and ".setPublicVersion(locked)" in ask
    main = (boss / "MainActivity.kt").read_text(encoding="utf-8")
    assert "getString(R.string.approve_prompt, request.kind)" in main  # Android's own box: the phone's font


def test_the_apps_package_name_never_changes():
    """A phone takes another package name for another app: it would lose its setup."""
    gradle = (ANDROID / "app" / "build.gradle.kts").read_text(encoding="utf-8")
    assert 'namespace = "com.thantthuaung.pawnshop.boss"' in gradle
    assert 'applicationId = "com.thantthuaung.pawnshop.boss"' in gradle
    assert boss_app.PACKAGE == "com.thantthuaung.pawnshop.boss"


def test_the_item_buzz_and_list_show_only_the_item_number_and_its_type():
    """Boss OK 0.2.0 (spec 6.12): an item to fetch on the lock screen and in the list is
    only "W-21 · Normal": no customer's name, no amount (the details show inside the app)."""
    boss = ANDROID / "app" / "src" / "main" / "kotlin" / "com" / "thantthuaung" / "pawnshop" / "boss"
    buzz = (boss / "Buzz.kt").read_text(encoding="utf-8")
    item = buzz[buzz.index("fun item("):buzz.index("fun clearItems(")]
    assert ".setContentText(itemText(context, line))" in item
    assert ".setContentTitle(context.getString(R.string.item_notify_title))" in item
    # 0.2.3: "W-21 · Normal · Counting": the number, the type and the state, nothing else
    words = buzz[buzz.index("fun itemText("):buzz.index("fun stateWords(")]
    assert "R.string.item_notify_state, line.code, line.type, context.getString(state))" in words
    assert "R.string.item_notify_text, line.code, line.type)" in words
    assert not re.search(r"line\.(?!code|type|state)", words)
    protocol = (boss / "Protocol.kt").read_text(encoding="utf-8")
    line = protocol[protocol.index("data class FetchLine("):protocol.index("companion object", protocol.index("data class FetchLine("))]
    assert "name" not in line and "paid" not in line and "address" not in line
    main = (boss / "MainActivity.kt").read_text(encoding="utf-8")
    row = main[main.index("private fun itemRow("):main.index("private fun markDone(")]
    # 0.2.1: a card with the number, the type's tag and the time it came out; 0.2.3: its state; still no name
    assert "ui.itemCard(line.code, line.type, line.typeKey, state, line.state, time, line.done, toggle)" in row
    assert "line.name" not in row and "line.paid" not in row
    words = (ANDROID / "app" / "src" / "main" / "res" / "values" / "strings.xml").read_text(encoding="utf-8")
    assert '<string name="item_notify_title">Item to fetch</string>' in words
    assert '<string name="item_notify_text">%1$s · %2$s</string>' in words
    assert '<string name="item_notify_state">%1$s · %2$s · %3$s</string>' in words
    assert '<string name="item_state_counting">Counting</string>' in words


def test_the_added_note_goes_away_by_itself():
    """Boss OK 0.2.2: the green "Added: ... The PC shows it in Boss's phones." note on Items
    goes away by itself after a few seconds (seen on the virtual phone; this guards the code)."""
    boss = ANDROID / "app" / "src" / "main" / "kotlin" / "com" / "thantthuaung" / "pawnshop" / "boss"
    main = (boss / "MainActivity.kt").read_text(encoding="utf-8")
    added = main[main.index("listNote = getString(R.string.added, saved.phoneName) to true"):]
    assert "main.postDelayed(forgetAdded, ADDED_SHOWN_MS)" in added[:300]
    forget = main[main.index("private val forgetAdded = Runnable {"):]
    assert "listNote = null" in forget[:200]
    shown = int(re.search(r"const val ADDED_SHOWN_MS = (\d+)L", main).group(1))
    assert 3000 <= shown <= 8000  # long enough to read, short enough to be "a few seconds"


def test_the_closing_summary_shows_no_amount_on_the_lock_screen():
    """Boss OK 0.2.4 (spec 6.12): the lock screen says only "Closing summary · tap to see"; the
    full line goes in only while the phone is unlocked, whatever Android's own lock-screen
    setting is (checked on the virtual phone; this guards the code). The Today page only reads."""
    boss = ANDROID / "app" / "src" / "main" / "kotlin" / "com" / "thantthuaung" / "pawnshop" / "boss"
    buzz = (boss / "Buzz.kt").read_text(encoding="utf-8")
    show = buzz[buzz.index("private fun showSummary("):buzz.index("fun clearSummary(")]
    assert ".setVisibility(Notification.VISIBILITY_PRIVATE)" in show and ".setPublicVersion(hidden)" in show
    hidden = show[show.index("val hidden"):show.index("val builder")]
    assert "R.string.summary_notify_locked" in hidden and "shown" not in hidden and ".setContentText" not in hidden
    assert "if (full && shown != null)" in show  # the figures only when asked for in full
    summary = buzz[buzz.index("fun summary("):buzz.index("fun summaryFor(")]
    assert "full = !locked(context)" in summary
    service = buzz[buzz.index("class BuzzService"):]
    assert "Intent.ACTION_SCREEN_OFF -> Buzz.summaryFor(context, full = false)" in service
    assert "Intent.ACTION_USER_PRESENT -> Buzz.summaryFor(context, full = true)" in service
    assert "&summary=${saved.summarySeen}" in service and "saved.summarySeen = summary.id" in service
    words = (ANDROID / "app" / "src" / "main" / "res" / "values" / "strings.xml").read_text(encoding="utf-8")
    assert '<string name="summary_notify_locked">Closing summary · tap to see</string>' in words
    main = (boss / "MainActivity.kt").read_text(encoding="utf-8")
    today = main[main.index("private fun showToday("):main.index("the boss's recent OKs")]
    assert '"POST"' not in today and 'laptop.reach("GET", "/app/today")' in today  # read-only
    assert "pulled(Screen.TODAY)" in today
    assert "Buzz.PAGE_TODAY -> showToday()" in main  # a tap on the buzz opens it



def test_the_apps_code_uses_no_regex_flag_android_lacks():
    """Boss OK 0.3.0: Android's regular expressions have no (?U) flag (the Mac's Java has): a class using
    it can't even load on a phone, though its tests pass on the Mac."""
    boss = ANDROID / "app" / "src" / "main" / "kotlin" / "com" / "thantthuaung" / "pawnshop" / "boss"
    for source in boss.glob("*.kt"):
        assert not re.search(r'Regex\(\s*"[^"]*\(\?U\)', source.read_text(encoding="utf-8")), source.name


def test_a_page_that_reaches_the_laptop_again_wakes_the_background_connection():
    """Boss OK 0.3.0 (seen on the virtual phone, 21 Nov): back from hours away, a page reached the laptop
    while the background connection was still in its pause (up to 5 minutes), so the copy caught up late.
    The page wakes it at once; and "Up to date" needs the PC's newest number heard in the last 45 seconds."""
    boss = ANDROID / "app" / "src" / "main" / "kotlin" / "com" / "thantthuaung" / "pawnshop" / "boss"
    main = (boss / "MainActivity.kt").read_text(encoding="utf-8")
    fetched = main[main.index("private fun onFetched("):main.index("private fun removed(")]
    assert "if (before.second.second != true) Buzz.nudge(this)" in fetched
    assert "lookOf(freshness()) == chromeLook" in fetched  # the bar drawn again when it turns amber by itself
    assert "saved.caughtUpAt, saved.contactAt)" in main
    buzz = (boss / "Buzz.kt").read_text(encoding="utf-8")
    start = buzz[buzz.index("override fun onStartCommand("):buzz.index("override fun onDestroy(")]
    assert "intent?.action == Buzz.NUDGE" in start and "wake.notifyAll()" in start
    offline = (boss / "Offline.kt").read_text(encoding="utf-8")
    assert "const val HEARD_SECONDS = 45L" in offline and "state != null && heard &&" in offline
