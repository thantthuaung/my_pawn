# The boss's phone app: plan

Decided 18 Nov 2026. The boss approves on **our own Android app** ("Boss OK"), not on a
web page: he opens the app, sees the waiting request, and approves with his fingerprint
(or the password), or refuses. Setting a phone up happens inside the app: open it, scan
the QR code in Admin once, done. The PC side of `PHONE_SIGNIN_PLAN.md` (Stage 2) stays.

## Why an app, not the web page installed with Chrome

- The app trusts the laptop through the QR code (it carries the laptop's certificate
  fingerprint), so **no certificate is installed in the phone's settings**.
- The fingerprint check is Android's own (a key in the phone's secure chip, unlocked by
  the fingerprint or the phone's PIN), so it **works at the laptop's IP address: no shop
  name** on the router, no Chrome settings.
- The app can keep its traffic on the Wi-Fi even when the Wi-Fi has no internet.
- It can buzz when a request comes in, over the shop Wi-Fi, with no internet (a switch).
- A page installed with Chrome keeps every outside step (certificate, name, Chrome
  settings), may end up only a shortcut (Google builds the app, and may not for a page
  that is only on the shop Wi-Fi), and can't buzz without the internet.

## The user's answers (18 Nov 2026)

1. Our own app, stage by stage, **stopping after each stage**.
2. **The buzz:** yes, as a switch in the app (B3), **off to start**. The owner tries it at
   home and decides after an overnight battery test.
3. **The web way stays** (passkeys on the phone page) until the app passes the shop test.
4. **The laptop's address may change** (new router, power cut): the app finds the laptop
   on the Wi-Fi by itself and checks it is the same laptop by its certificate
   fingerprint. A fixed address on the router is then nice to have, not required. (B2)
5. **Approval history:** in the app, the recent requests (time, what, approved or
   refused, by which phone) (B2); in Admin → Change log, a **"Boss's OKs only"** filter
   (B1).
6. **When the last phone is removed, the phone page stops straight away** (B1).
7. **The app's signing key:** where it is, a second copy outside this Mac (a USB stick
   and Google Drive), and where its password is kept: see "The signing key" below.

## What stays, what changes, what goes

- **Stays (PC):** "Use your phone" in every place; 60-second requests, each used once;
  5 wrong passwords then a 1-minute wait; the change log; the Boss screen's banner;
  Admin → Boss's phones (list, Remove, Add); "Type the password here instead"; the
  phones in the database, backups and restore; the laptop's HTTPS page and certificate
  (the app checks its fingerprint instead of the phone installing it).
- **Changes:** Admin's Add a phone shows a QR code for the app. A phone's row says
  whether it is the app or the web page.
- **Goes, after the shop test (B5):** the phone's web pages and passkeys (the webauthn
  and cbor2 packages), the certificate download and its QR, the name with Check, the
  "QR codes open the address" and "discoverable passkey" switches, the router-name and
  Chrome steps in WINDOWS_CHECKLIST, and the Stage 1a test program.

## Stages (each ends with tests, a commit, and a stop for the owner)

- **B0 — the toolchain and an empty app on the Samsung.** Built on this Mac from the
  command line (no Android Studio, no emulator needed on the phone side), signed with the
  app's own key, installed once by USB and once by Wireless debugging (an update: the
  app keeps its data). The test app shows the phone, its Android version, whether a
  strong fingerprint is ready, and which key signed it.
- **B1 — the laptop's side.** The app's requests on the laptop's HTTPS page: adding a
  phone (a one-time code, the phone's public key), the waiting requests, approve with a
  signature over the request's own challenge, approve with the password, refuse, change
  the password, the recent requests. Tests with a pretend app (as the pretend phone
  now). Admin's QR for the app; the change log's "Boss's OKs only" filter; the page
  stops when the last phone is removed.
- **B2 — the app.** Scan the QR, the camera and local-network permissions, the
  fingerprint key, the waiting request with Approve, Use password and Refuse, Change
  the boss password, the recent requests, and finding the laptop on the Wi-Fi when its
  address changed (checked by fingerprint). Then the owner's home test.
- **B3 — the buzz (a switch, off to start).** A background service holds a connection to
  the laptop over the Wi-Fi; a request buzzes with a notification. Battery steps for
  Samsung, Xiaomi and Pixel. Then an overnight battery test at home.
- **B4 — the docs and the shop.** Spec, README, WINDOWS_CHECKLIST (adb in the zip,
  installing from the laptop by Wireless debugging), then the shop test.
- **B5 — the web way goes.** Its pages and packages are removed, the full test run, the
  zip.

## B0: how it is built

- `android/` holds the app (Kotlin, Android Gradle plugin 9.5.0, Gradle 9.8.2 through its
  wrapper, checked by its SHA-256; Java 17; Android 16 / API 36). Exact versions, each
  at least two weeks old. No libraries in B0: only Android itself.
- **Android 11 or newer** (minSdk 30): the fingerprint-or-PIN key needs it.
- `scripts/build_boss_app.py` builds and signs it (Mac) into `dist/boss-ok-<version>.apk`.
- `scripts/install_boss_app.py` installs it on a phone: by USB, or `--wireless` (pairing
  code, then connect), and opens it. It finds adb in the Android SDK (later: in the zip).
- The app's name on the phone: **Boss OK** (package `com.thantthuaung.pawnshop.boss`).

## The signing key

Android only installs an update signed by the same key as the app already on the phone.
The key never goes into git (a test checks it).

- **Where:** `~/PawnShopKeys/boss-ok-signing-key.p12` on this Mac, with `README.txt`
  beside it (what it is, how to check a copy).
- **Its password:** made by the computer, kept in this Mac's **Keychain** as
  "boss-ok-signing-key"; the build reads it from there. To see it: Keychain Access →
  search "boss-ok" → double-click → Show password.
- **Second copies of the key:** a USB stick, and Google Drive. The file is locked by its
  password, so a copy alone is useless to anyone else.
- **The password's second copy:** on paper, kept at home, **not** with the USB stick, and
  not in the same Google account as the Drive copy.
- **If the key were lost:** the app can't be updated; each phone uninstalls it, installs
  the new one, and is added again in Admin (a few minutes per phone). Nothing else is
  lost: the records are on the laptop.

## Risks

1. Google tightens installing again (developer verification, Singapore since
   30 Sept 2026, everywhere in 2027). Google lists adb as a way that stays; fallback:
   the free student/hobbyist account (email only, up to 20 devices).
2. Samsung's battery saver stops the buzz unless the app is "Unrestricted".
3. The local-network permission (Android 17) is refused: the app says why and asks again.
4. A new fingerprint enrolled on the phone voids the app's key: the phone is added again.
5. The laptop's address changes: the app looks for it on the Wi-Fi (B2).
6. A second language and toolchain to keep, and the signing key to keep safe.
7. Play Protect may warn on install: "Install anyway".
