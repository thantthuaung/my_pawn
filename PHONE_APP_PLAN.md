# The boss's phone app: plan

## Where we are (18 Nov 2026)

- **Thant's home test passed** on his Samsung (Boss OK 0.1.1: setting up with the
  camera, Approve, Use password, Refuse, Recent OKs, the buzz).
- **B5 is done:** Boss OK is the only phone way; "Type the password here instead" on
  the PC stays the backup. The phone web page, passkeys, the shop certificate and its
  download, the name with Check, the fixed address, the two switches, the Stage 1a
  test program and `PHONE_SIGNIN_PLAN.md` are gone. Web-page phones in a database are
  removed when the new version first opens it (each logged), after the usual copy.
  Boss OK itself did not change: the Samsung's 0.1.1 keeps working.
- **Boss OK 0.2.0 (19 Nov 2026, Thant's word, before the demo):** pages at the bottom
  (Items · Approve · Look up · More), **Items to fetch** instead of copying item numbers
  into a book, and **Look up a loan** (spec 6.12; API 2 below). The fallback, if it isn't
  ready for the demo: the tag `demo-2026-11-20` on the PC and Boss OK 0.1.1.
- **Boss OK 0.2.1 (19 Nov 2026, the look only):** a smaller header with a status dot and the
  date, an Android bottom bar with icons, item cards with coloured type tags, short
  movements (none with Android's "Remove animations"), and the navy status bar (spec 6.12).
  The laptop adds `type_key` and `time` to each item line. Checked at the largest font
  size and on a small screen.
- **Boss OK 0.2.2 (19 Nov 2026, the look only):** the header and a floating, rounded bottom
  bar (frosted glass on Android 12 and newer, solid white on older phones; hidden while the
  keyboard is up) stay in place while only the page under them changes; rounder cards,
  pill buttons with a soft press; each page keeps its place (spec 6.12).
- **Boss OK 0.2.3 (19 Nov 2026, Thant's word, before the demo; the fallback is the tag
  `demo-2026-11-20-v2`):** Look up finds a loan as the Counter does, by the receipt's first
  line (a calendar and the amount), with item number behind a small switch (API 3 below);
  a tidier loan card, with its status as a coloured tag; Items to fetch shows an item the
  moment it is sent to count (Counting, then Paid in the same place, or Cancelled: put it back);
  pull to refresh (AndroidX SwipeRefreshLayout 1.2.0) on Items, Approve, the Look up results and
  Recent OKs.
- **Boss OK 0.2.4 (20 Nov 2026, Thant's word; the demo was cancelled):** the closing summary.
  At the closing time set in Admin (6:00 PM until set), or as the PC app closes before it, the
  boss's phone buzzes with today's summary: Total collected (Reports' own figure), the items
  given back, the receipts still with him, and only if any, what is not done (spec 6.12). The
  lock screen says only "Closing summary · tap to see"; the full line only while unlocked. A
  tap opens the Today page (also in More), live and read-only (API 4 below). Migration 17.
- **Boss OK 0.3.0 (20 Nov 2026, Thant's word; built in stages, each tested, committed and reported):
  a live copy of the records on the boss's phones** (spec 6.12; API 5 below). Stage 1, the PC's side,
  is done: change numbers (migration 18), the changes, a full copy, the fingerprint, and each
  phone's copy in Admin. Stage 2 is done: the PC's rules, words and answers in Boss OK (Calc,
  Words, Answers), checked against the PC's on the same files (`tests/shared/`). Stage 3 is done:
  the encrypted copy on the phone (SQLCipher 4.20.0), kept up to date in the background, with its
  checks, saved copies, newer-records notes and deletion (spec 6.12). Stage 4 is done: the pages from
  the copy while the laptop isn't connected, how fresh it is on every page, the opening time, the
  rules' version (spec 6.12); on Thant's Samsung as the test version 0.3.0-beta. Stage 5 is done:
  a PC restored from the boss's phone (Admin → Backup → Restore from the boss's phone; in Boss OK,
  More → Restore a PC from this phone), and the question before a backup file is restored when a
  phone has newer records (spec 6.12). Then, before stage 6 (Thant, 24 Nov 2026), in parts, each
  tested and reported: **A** (done) the cancels (Cancel lost receipt with the boss's OK; a redeem,
  renewal or partial payment of today on the wrong loan, spec 3.15; PC database version 19; the
  rules' version 2, as a cancelled payment is in no total on the phones either) and the red
  warning before restoring older records than the PC has; **B** (done) two kinds of phone (approval
  phones keep no copy; the shop's backup phone keeps it, the Infinix: Look up and More only, its
  PIN for Restore; spec 6.12), keys never kept only in software, the USB reminder and the backup
  phone's warning (26 Nov 2026: an approval phone keeps nothing: its pages' records only in memory,
  forgotten when Boss OK leaves the screen or after 5 minutes away; no Recents picture); **C** (done) stage 6, payments taken on paper (version 20). Then 7 (the home
  and shop tests, the battery over a full day).
- **A PC restored from an older USB backup must never wipe newer records from the phones**
  (Thant, 20 Nov 2026; built in stages 3 and 5, each with tests):
  - *Stage 3, the phone:* before a fresh full copy replaces its copy, the phone keeps the old one
    as **"Copy before the refresh on <date, time>"**, besides the 7 nightly ones, usable for
    Restore like them. One is kept; a later refresh replaces it only with a copy at least as
    new, so the newest records are never lost by two refreshes in a row.
  - *Stage 3, the PC and the phone:* "newer" is told by the records themselves: the newest time
    on them (the newest change-log row, payment or loan change, all stamped by the PC's clock),
    and by change numbers when both are of the same generation. A restore notes what it
    restored (the backup's generation, change number and newest time). A phone that comes back
    with more than that gets: in Admin (that phone's line) and in History, "Boss's Samsung had
    newer records than this PC (change 18,500; this PC 18,200). Its copy was kept on the phone."
    (times instead of numbers when they aren't comparable); the phone shows the same note, and
    its old copy is the "Copy before the refresh".
  - *Stage 5, the PC (done):* before Admin → Backup → Restore from a backup file, the backup's newest
    time (and change number) is compared with each phone's (the PC keeps, for each phone, the
    newest time of the records it last caught up with). If a phone is newer: "Boss's Samsung
    has newer records (2:14 PM today). Restore from the phone instead?" (Restore from the phone /
    Restore the file anyway / Go back).
  - Tests for all three.
- **A phone removed while it is away, when it was the only phone** (Thant, 21 Nov 2026: left as it
  is): removing the last phone stops the PC's phone link, so that phone only hears it was removed
  once the link runs again (another phone added) or deletes its copy itself after 90 days. The
  boss has two phones; a lost phone is erased with Samsung Find (Find My Mobile), which also
  erases Boss OK and its copy.
- **Next:** the shop test (`WINDOWS_CHECKLIST.md`, part 6), with the zip made when Thant goes
  to the shop. The demo of 20 Nov was cancelled; the AI assistant (planned 19 Nov) is on hold.

## Decisions for Thant (made overnight, 18 Nov 2026: the safer choice each time)

1. **B2 and B3 are one commit** (`e8787f4`): the buzz lives in the same files as the app.
2. **The QR code on the virtual phone** came from a test build (debuggable) that takes the
   QR code's text from the test, as the virtual phone has no camera to point at the Mac.
   The real app (signed with the Boss OK key) ignores it. The camera itself opened on the
   virtual phone; reading a real QR code is first tried on your Samsung (step 6).
3. **A new fingerprint on the phone voids the app's key** (Android's setting): then that
   phone is set up again. Safer than letting a new finger approve.
4. **Android 16 (API 36) as the target**, not 17: no extra "local network" question on the
   phone. When we move to 17, the app must ask for it.
5. **The token stays in the app's private storage** (Android keeps other apps out; never in
   a backup). It alone can't approve with the fingerprint (that needs the key in the chip);
   with it, the password still has to be typed.
6. **The buzz away from the shop** tries at most every 5 minutes and looks over the Wi-Fi at
   most once an hour (battery). At the shop it is told at once.
7. **The buzz is a normal high-priority notification** (Android's own sound and a vibration),
   not a full-screen alarm.
8. **The app is 14 MB** (mostly the camera library). Not shrunk: shrinking can break camera
   code, and 14 MB installs fine from the laptop.
9. **When I remake the zip** (when you say you're going to the shop): it will bring
   `dist/Boss-OK-<version>.apk` and adb for Windows (Google's platform-tools) in
   `tools/platform-tools/`, so the shop laptop needs no download.
10. **Not done, as you said:** nothing installed on your Samsung tonight; no B5.

**B5 (18 Nov 2026), the safer choice each time:**

11. **The laptop's certificate is now its own** (self-signed): no certificate authority
    is left. Its **key stays**, so the pin in Boss OK stays and phones already added
    keep working; the upgrade deletes the authority and its key, and the laptop makes
    its certificate again with the same key.
12. **The QR code keeps its form** (`https://<address>:<port>/add/<code>#boss-ok&…`),
    now with the laptop's own address, so Boss OK 0.1.1 reads it unchanged: no new app
    version was needed. A camera (not Boss OK) that opens it gets only "Not here. Scan
    Admin's QR code in the Boss OK app."
13. **The port stays a setting** (8443), in "This laptop on the Wi-Fi", for a laptop
    where another program needs 8443. Each phone saved the port when it was added, so
    with phones the app asks first ("each one must be added again").
14. **`PHONE_SIGNIN_PLAN.md` is deleted** (it was the web page's plan; git keeps it).
    The PC's rules are in the spec (6.12), the app's in this plan.
15. **Web-page phones are removed with a change-log row each**: "Removed Samsung A54 (it
    used the web page, which is gone: add it again in Boss OK)", reason "App upgrade:
    the phone web page is gone". The change log's old rows (passkey approvals, the
    name, the address) stay and read as before.
16. *(0.2.0, 19 Nov)* **A done item gets an Undo button** in Done's place, rather than a tap
    on the line undoing it: a tap on the line always opens its details, so looking at a done
    item never undoes it by mistake.
17. *(0.2.0)* **Items are recorded only while a phone is added**, so a phone added later
    doesn't start with every redeem since the app began as "not done".
18. *(0.2.0)* **The lists refresh every 1.5 seconds while open** (as Approve already did),
    and the buzz is woken within half a second of a redeem; no push service, no internet.

## The plan

Decided 18 Nov 2026. The boss approves on **our own Android app** ("Boss OK"), not on a
web page: he opens the app, sees the waiting request, and approves with his fingerprint
(or the password), or refuses. Setting a phone up happens inside the app: open it, scan
the QR code in Admin once, done. Since B5 it is the only phone way.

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
   *Changed 18 Nov 2026: after the home test passed, B5 removed it.*
4. **The laptop's address may change** (new router, power cut): the app finds the laptop
   on the Wi-Fi by itself and checks it is the same laptop by its certificate
   fingerprint. A fixed address on the router is then nice to have, not required. (B2)
5. **Approval history:** in the app, the recent requests (time, what, approved or
   refused, by which phone) (B2); in Admin → Change log, a **"Boss's OKs only"** filter
   (B1).
6. **When the last phone is removed, the phone link stops straight away** (B1).
7. **The app's signing key:** where it is, a second copy outside this Mac (a USB stick
   and Google Drive), and where its password is kept: see "The signing key" below.

## What stayed, what changed, what went (done in B5, 18 Nov 2026)

- **Stayed (PC):** "Use your phone" in every place; 60-second requests, each used once;
  5 wrong passwords then a 1-minute wait; the change log; the Boss screen's banner;
  Admin → Boss's phones (list, Remove, Add); "Type the password here instead"; the
  phones in the database, backups and restore; the laptop's HTTPS link and its key
  (the app checks its fingerprint).
- **Changed:** Admin's Add a phone shows a QR code for the app only. "Phone page"
  became **This laptop on the Wi-Fi**: the laptop's address now (for information) and
  the port. The laptop's certificate is its own (no certificate authority).
- **Went:** the phone's web pages and passkeys (the webauthn and cbor2 packages, and
  pyOpenSSL, pyasn1, pyasn1-modules and typing-extensions, which only they needed),
  the certificate download and its QR, the name with Check, the fixed address, the
  "QR codes open the address" and "discoverable passkey" switches, the router-name,
  certificate and Chrome steps in WINDOWS_CHECKLIST, the Stage 1a test program, and
  `PHONE_SIGNIN_PLAN.md`.

## Stages (each ends with tests, a commit, and a stop for the owner)

- **B0 — the toolchain and an empty app on the Samsung.** Built on this Mac from the
  command line (no Android Studio, no emulator needed on the phone side), signed with the
  app's own key, installed once by USB and once by Wireless debugging (an update: the
  app keeps its data). The test app shows the phone, its Android version, whether a
  strong fingerprint is ready, and which key signed it.
- **B1 — the laptop's side (done 18 Nov 2026).** The app's requests on the laptop's HTTPS page: adding a
  phone (a one-time code, the phone's public key), the waiting requests, approve with a
  signature over the request's own challenge, approve with the password, refuse, change
  the password, the recent requests. Tests with a pretend app (as the pretend phone
  now). Admin's QR for the app; the change log's "Boss's OKs only" filter; the page
  stops when the last phone is removed.
- **B2 — the app (built and tested on the virtual phone, 18 Nov 2026).** Scan the QR, the camera and local-network permissions, the
  fingerprint key, the waiting request with Approve, Use password and Refuse, Change
  the boss password, the recent requests, and finding the laptop on the Wi-Fi when its
  address changed (checked by fingerprint). Then the owner's home test.
- **B3 — the buzz (a switch, off to start; built and tested on the virtual phone, 18 Nov 2026).** A background service holds a connection to
  the laptop over the Wi-Fi; a request buzzes with a notification. Battery steps for
  Samsung, Xiaomi and Pixel. Then an overnight battery test at home.
- **B4 — the docs (done 18 Nov 2026) and the shop.** Spec, README, WINDOWS_CHECKLIST part 7, part 6 since B5 (adb in the zip,
  installing from the laptop by Wireless debugging), then the shop test. The checklist
  must say (learned on the owner's Samsung in B0): turn **Auto Blocker** off while
  installing (Settings → Security and privacy → Auto Blocker) and on again after; the
  script installs for the phone's own user only, so no second, empty Boss OK appears in
  Samsung's **Dual Apps** or Secure Folder (check there is one Boss OK icon).
- **B5 — the web way goes (done 18 Nov 2026, after the home test).** Its pages and
  packages are removed, web-page phones are removed at the upgrade (logged), the full
  test run. The zip when Thant goes to the shop.

## B0: how it is built

- `android/` holds the app (Kotlin, Android Gradle plugin 9.5.0, Gradle 9.8.2 through its
  wrapper, checked by its SHA-256; Java 17; Android 16 / API 36). Exact versions, each
  at least two weeks old. No libraries in B0: only Android itself.
- **Android 11 or newer** (minSdk 30): the fingerprint-or-PIN key needs it.
- `scripts/build_boss_app.py` builds and signs it (Mac) into `dist/Boss-OK-<version>.apk`.
- `scripts/install_boss_app.py` installs it on a phone: by USB, or `--wireless` (pairing
  code, then connect), and opens it. It finds adb in the Android SDK (later: in the zip).
- The app's name on the phone: **Boss OK** (package `com.thantthuaung.pawnshop.boss`).

## B1: what the laptop answers the app

The laptop's phone link (HTTPS, port 8443, a setting) answers the app under `/app/`,
and nothing else ("Not here"). JSON in and out. The app's token goes in a header,
`Authorization: Bearer <token>`; a request with an `Origin` header (from a web page) is
refused, and a cookie never works.

- **The QR code** (Admin → Add a phone):
  `https://<the laptop's address>:<port>/add/<code>#boss-ok&k=<pin>&a=<ip>,<ip>&p=<port>`.
  The app reads the code, `k` (the laptop key's pin), `a` (the laptop's addresses) and
  `p` (the port). (The form is from the time the web page shared it; it stays, so Boss
  OK 0.1.1 reads it unchanged.)
- **The pin:** base64url (no padding) of the SHA-256 of the laptop certificate's public
  key (SubjectPublicKeyInfo, DER). The app accepts the server only if its certificate's
  key has this pin; it does not check the name or address in the certificate. The
  laptop keeps this key when its certificate is made again (its own, self-signed since
  B5; before, a shop certificate authority made it).
- `GET /app/hello` → `{"app": "pawnshop", "api": 1, "computer": "…"}`: for finding the
  laptop on the Wi-Fi (B2); no token.
- `POST /app/add` `{code, name, key, proof}` → `{phone, token}`. `key`: the app's
  EC P-256 public key, SubjectPublicKeyInfo DER, base64url. `proof`: its ECDSA
  (SHA-256, DER) signature over `boss-ok:add:<code>`. The code works once, 5 minutes.
- `GET /app/requests` → `{phone, requests: [{id, action, kind, computer, seconds, challenge}]}`.
  `kind`: the action up to its first " · ", with no name or amount, for the lock screen
  and Android's own boxes (0.1.1).
- `GET /app/wait?seen=<id>` (the buzz): the same list, as soon as there is a request it has
  not seen, or after 25 seconds.
- `POST /app/approve` `{id, signature}`: the signature over
  `boss-ok:approve:<id>:` followed by the request's challenge (32 bytes, base64url in
  the list). → `{status}`.
- `POST /app/password` `{id, password}`, `POST /app/refuse` `{id}` → `{status}`.
- `POST /app/change-password` `{current, new, repeat}` → `{changed: true}`.
- `GET /app/history` → `{requests: [{at, status, action, phone, how}]}`: the last 20
  boss's OKs from the change log, newest first.
- Refusals: `{error, not_a_phone, wait?}` with 403 (not an added phone, or a web
  page) or 400.

**API 2 (Boss OK 0.2.0, 19 Nov 2026): Items to fetch and Look up.** `/app/hello` says
`"api": 2`. Every answer's words, dates and amounts are as the PC shows them.

- `GET /app/items` → `{today, latest, items: [{id, code, type, type_key, done, earlier, day, time}]}`:
  today's items and earlier ones not done yet (those first, `earlier: true`), newest
  first in each. Only the item number, its type (`type_key`: normal, small_box, package,
  for the tag's colour, 0.2.1) and when it came out (`time`): no name, no amount.
- `GET /app/items/<id>` → `{id, code, type, type_key, description, name, address, paid, loan,
  interest, came_out, done, done_by, done_at}`.
- `POST /app/items/done` `{id, done}` → the item as above. Logged in the change log
  (`what = fetch`); the same again changes nothing.
- `GET /app/lookup?code=W-21` (or `21`: this year's letter) → `{found: false, code}` or
  `{found: true, code, type, name, address, description, pawn_date, original, amount,
  rate, status, active, notes: […], forfeit, closed, total?, interest?, months?}`
  (`total`: today's total to redeem, an active loan only). Nothing is saved.
- `GET /app/wait?seen=<id>&items=<latest>`: also answers at once when an item newer than
  `items` comes; the answer adds `items: {latest, new: [{id, code, type}]}` (without
  `items=`, it gives `latest` to start from, and waits for requests only).

**API 3 (Boss OK 0.2.3, 19 Nov 2026): Look up by the receipt's first line.** `/app/hello`
says `"api": 3`. Boss OK 0.2.3 against an older PC app says to use By item number.

- `GET /app/find?date=2026-10-20&amount=455000` (the amount with or without commas, or
  none: every loan from that day) → `{date, amount, matches, problem, hint, loans: [{id,
  code, type, type_key, name, amount, tag, tag_key}]}`: the loans of that first line as the
  Counter's search finds them, in the order entered; `amount` is the first line's; `tag` is
  the status as one short tag (`tag_key`: active, with_boss, counting, done, forfeited,
  lost, for its colour). No loan: `matches` is empty, and `problem` and `hint` say why, as
  the Counter does (or that the receipt is from before the app started). A date that is not
  `YYYY-MM-DD`, or an amount that is not a number above 0: 400.
- `GET /app/loans/<id>` → one of them, as `/app/lookup` answers (`{found: false, code: ""}`
  if there is none).
- `/app/lookup` and `/app/loans/<id>` add `id`, `type_key`, `tag`, `tag_key` and `extra`
  (what the tag leaves out: "Receipt with boss" under another tag, "Waiting to be counted:
  Count 3", "Lost-receipt case LR-1", "Past its 1-year date: …"). `status` and `notes` stay
  as before, for an older Boss OK. Nothing is saved.
- Items to fetch (0.2.3): each line adds `state` (counting, paid, cancelled), and its `time`
  is when it got there; an item adds `state`, `count` (its count's number, or 0), `paid_at`
  and `cancelled_at` (`came_out`: when it showed, sent to count for one that was). A
  Redeem sent to count is a line at once (counting), the same line turns paid when counted,
  or cancelled. `latest` and `items=` are now the buzz's number, not an item's id: a new
  item and a cancelled count each take the next one (not turning paid), so `new` holds both;
  an older Boss OK works as before with it.

**API 4 (Boss OK 0.2.4, 20 Nov 2026): the closing summary and the Today page.** `/app/hello`
says `"api": 4`.

- `GET /app/wait?…&summary=<id>`: `id` is the newest closing summary the phone has (0 for
  none). The wait also answers at once when there is one of today's newer than it, and the
  answer adds `summary: {id, line, warning, time}` (or `null`): `line` "Today: collected
  4,250,000 Ks · 12 items out · 2 receipts still with you", `warning` "3 items to fetch not
  marked Done · 1 count still open" or empty, `time` when it was made ("6:00 PM"). Only
  today's, never an earlier day's. The phone buzzes and keeps its id, and its next wait names
  it: then the laptop logs that this phone has it (once). Without `summary=` (an older Boss OK)
  nothing changes.
- `GET /app/today` → `{today, collected, nothing, items_out, with_boss, not_done, open_counts,
  line, warning, closing_time, sent, summary, changed, said}`: today's figures now (`collected`
  as Reports shows it, with commas; `nothing`: none yet), `summary` the summary's state in words
  ("The closing summary goes at 6:00 PM.", "Closing summary sent at 6:00 PM."), and if money
  came in after it, `changed` ("Changed after the summary at 6:00 PM") and `said` ("The summary
  said: collected 4,250,000 Ks · 12 items out"). Read-only.
- The app closing answers the waiting phones at once (with a summary made as it closes) and
  waits a moment for them before the link stops.

**API 5 (Boss OK 0.3.0, 20 Nov 2026): the live copy.** `/app/hello` says `"api": 5`. A phone's copy
is read-only: none of these change the records.

- `GET /app/wait?…&copy=<n>`: `n` is the change number the phone's copy has (the PC shows it in
  Admin). The wait also answers at once when the PC's newest change number is not `n`, and the
  answer adds `copy: {generation, latest}`.
- `GET /app/copy/changes?after=<n>&generation=<g>[&limit=]` → `{generation, after, to, latest,
  full, changes: [[number, table, rowid, [its values now] or null (gone)]], check}`: the changes
  after `n`, oldest first (500 at most), each changed row as it is now. `full: true`: take a fresh
  full copy instead (another generation, behind the 30 days kept, or ahead of the PC). When `to`
  is `latest`, `check` is each table's row count (the quick check). A number missing on the
  way: ask again from the one the phone has; the same change twice changes nothing.
- `GET /app/copy/full?reason=first|generation|behind|check|asked` → `application/gzip`, JSON
  lines: `{format: 1, generation, schema, change, tables: [{name, columns}]}`, then a line for
  each row `[table, rowid, values…]`, then `{end: true, rows, fingerprint}`. In History, with
  the reason, once it has gone out.
- `GET /app/copy/fingerprint[?change=<n>&mine=<hex>]` → `{generation, change, fingerprint, rows,
  agree}`. The fingerprint: SHA-256 over every copied row, tables by name, rows by rowid; each
  row is `t`, the table's name (4-byte length, UTF-8), its rowid and values (`n` null; `i` the
  integer in digits then `;`; `s` 4-byte length and UTF-8 text; `r` 8-byte IEEE 754 real; `b`
  4-byte length and bytes), then `.`. `agree`: whether the phone's (at the same change number)
  is the PC's; null at another number (catch up and ask again). A difference is in History.
- Never copied: the password, the phones and their tokens, the laptop's key and certificate,
  the port, and the PC's own folders, screens and app size.
- Stage 3: the wait's `copy` adds `pc` (this PC app's build: a new one, the phone checks its copy
  in full). The full copy's header adds `newest` (the records' newest time) and `note`. A phone
  replacing a copy says so: `/app/copy/full?reason=…&had=<its change>&generation=<its generation>
  &newest=<its newest time>`; if it is newer than these records (a restore from an older backup),
  History has it and the header's `note` says it for the phone. `POST /app/copy/deleted {on,
  reason}`: the phone deleted its copy by itself (90 days without reaching the laptop): History.
- Stage 4: the full copy's header and the wait's `copy` add `rules` (the version of the rules and words
  Boss OK works out offline: `live_copy.RULES`, Boss OK's `Calc.RULES_VERSION`, bumped together); the
  wait's `copy` adds `now` (the PC's clock, which the phone checks its own date against). The setting
  `opening_time` ("HH:MM", Admin, 9:00 AM until set) is copied like any other.
- Stage 5, a PC restored from a phone: Admin's QR code has the Add a phone form with
  `/restore/<code>` (10 minutes, once). `POST /app/restore/copy?code=&phone=&key=&proof=&ticket=
  &kind=newest|before-refresh|nightly&made=` with the copy itself (`application/gzip`, as the full
  copy) → `{state: "checking"}`; `proof`: the phone's key's signature of
  `boss-ok:restore:<code>:<the copy's fingerprint>`; `ticket`: the phone's own secret for its
  answer. `GET /app/restore/state?code=&ticket=` → `{state: checking|ready|restored|failed|cancelled,
  problem, computer}`, and once restored `token` (to that ticket only: the phone is added).
  `POST /app/restore/cancel {code}`. No token for these: the code from the PC's screen is the proof.
- Two kinds of phone (24 Nov 2026): `/app/requests`, `/app/wait` and `/app/add` add `kind`
  (`approval` or `backup`); the phone keeps what it last heard. A backup phone gets no requests, items
  or summary in the wait, and `/app/items…`, `/app/today`, `/app/history`, `/app/approve…`,
  `/app/refuse` and `/app/change-password` answer 400 for it; an approval phone gets no `copy` in the
  wait, and `/app/copy/…` answer 400 for it. The closing summary and `/app/today` add `notes`:
  `[{text, warn}]` (the last USB backup, the shop's backup phone).
- The restore code (24 Nov 2026, spec 6.12): the backup phone's wait answer carries `restore_code:
  {id, code}` while a new one is on its way (it answers at once the first time); the phone keeps only
  HMAC-SHA256(its hardware key, salt + code), then `POST /app/restore-code/taken {id}` (the PC forgets
  the code, keeps only when). `POST /app/restore-code/wrong {tries: [{at, pc, left, locked}]}`: wrong
  codes typed on the phone, for History (50 at most at once). The restore protocol itself is unchanged:
  the phone checks the code before it shows the copies or asks for the PIN.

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
