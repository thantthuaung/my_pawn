# Boss sign-in with his phone: the plan

Status (17 Nov 2026): **Stage 1a and Stage 2 are built.** The sign-in is in the app
(spec 6.12), built so that whatever the real-phone test finds needs only a setting in
**Admin → Boss's phones**, not new code (see "What the phone test decides" below).
Until a phone is added, the app works exactly as before. Next: the real-phone test
(Stage 1b, at home or at the shop), then setting it up at the shop (Stage 3,
`WINDOWS_CHECKLIST.md` part 6).

## What it does

Staff must never see the boss password being typed.

- Whenever a boss-only action needs the password, the PC shows only **"Use your phone"**
  and waits: what is asking ("Open Admin", "Allow a payment past the 1-year date ·
  W-12 · U Mya"), a 60-second countdown, **Stop asking**, and a small link
  **Type the password here instead**. Nothing to type on the PC. (Changed 18 Nov 2026:
  no QR code there, and Stop asking instead of Cancel; the Boss screen shows the
  request too.)
- On the boss's phone, a private page served by the app on the laptop over the shop
  Wi-Fi shows what is asking and on which computer. He presses **Approve** and uses
  his fingerprint or face (a passkey; the phone's screen lock also counts), or taps
  **Use password** and types it on the phone, or **Refuse**.
- The phone won't light up by itself (a web page can't, without the internet). The boss
  taps the shop icon on his home screen, and the waiting request is already there. If the page is already open, new requests show by
  themselves.

### Where it applies

Opening Night entry, Admin and History (the tab then stays open until it is left or
Lock is pressed, as now) · Night entry's Change date · Reports' eye and Export ·
the Counter's Special rate switch, Boss allows this payment, and Cancel on an Add
money card · Lost receipts' Redeem without receipt and Close as not found · changing
the password (on the phone page). Only the very first password, before any phone is
added, is typed on the PC.

**Until a phone is added, everything works exactly as now, with the password on the PC.**

### The rules

- Each request is **single-use**, **expires after 60 seconds**, and unlocks **only that
  one action**. Approving never happens by itself because the phone is nearby: the boss
  presses Approve and the phone checks his fingerprint, face or screen lock every time.
- Approving needs **both** a registered phone's own token **and** a passkey check with
  user verification required. Passkeys in Google Password Manager may sync between his
  two phones if they share a Google account, so the token decides which phone it is;
  each phone only uses its own passkey.
- Each passkey check is tied to its one request (its own challenge), so it can never
  be used for another action.
- **Only registered phones can open the page.** Anyone else who opens it sees "This
  phone is not added" and nothing else.
- **Removing a phone kills its token at once.**
- **Password limits:** 5 wrong tries in a row, then a 1-minute wait, counted together on
  the phone page and on the PC link. Every wrong try is logged.
- **Every request goes in the change log:** approved (by which phone, passkey or
  password), refused, expired, cancelled, and each use of "Type the password here
  instead".

### Phones

- **Admin → Boss's phones:** each phone's name, when it was added and last used.
- **Add a phone:** the boss password once on the PC, then a one-time QR code (5
  minutes). The phone scans it, gets a name, and makes its passkey.
- **Remove a phone** (a lost one): with the boss's approval, from his other phone or the
  password.
- **Change the password** on the phone page. The backup on the PC, behind "Type the
  password here instead", is for when no phone works, and is logged.

## How it is built

- **A small HTTPS server inside the app** on the laptop (port 8443), only on the shop
  Wi-Fi. No internet and no cloud.
- **Passkeys (WebAuthn)**, checked with the `webauthn` package. Passkeys only work on a
  name, never a bare IP address, so the laptop needs a local name the phones can find
  (which one: chosen after Stage 1, see below).
- **The shop certificate:** the app makes a small certificate authority and the laptop's
  certificate. Each phone installs the authority once.
  - The authority may only vouch for the shop's own names (X.509 name constraints): even
    if its key were copied, it could not fake any other website on the boss's phone.
  - The laptop's certificate starts a few days in the past (the clocks may differ) and is
    made again by itself before it runs out (about a year); the phones don't notice.
  - The plain-HTTP download of the certificate (port 8080) runs **only while the PC is
    showing its QR code**.
- **Where things live:** the authority, the laptop's certificate and the phone list
  live in the **data folder**, not the app folder, so updating or rebuilding the app
  never breaks the phones: **inside the database itself** (built in Stage 2), so every
  backup carries them. A restore keeps the laptop's own phones if it has any (a phone
  removed since the backup stays removed); a new laptop with none takes the backup's,
  and the phones keep working.
- **The laptop's fixed address** (Stage 2): the certificate covers it too, so if no
  name works at the shop, the page still works at `https://192.168.1.50:8443` with the
  password on the phone (passkeys need a name; the password doesn't). The authority
  stays limited to the shop's own names and that one address.
- **Packages** (pinned in requirements.txt, each at least two weeks old when chosen):
  `webauthn` 3.0.1 (with `cbor2`, `pyOpenSSL`, `pyasn1`, `pyasn1-modules`),
  `cryptography` 50.0.2 (with `cffi`, `pycparser`), `segno` 1.6.6 (QR codes),
  `typing-extensions` 4.16.0.

## Stages

1. **Stage 1a, on the Mac (done):** the separate test program `phone_signin_test`, and
   its automatic tests (`tests/test_phone_signin.py`, with a pretend phone).
2. **Stage 1b, real phone:** the home test (below) if an Android phone is at hand, and
   the shop test (below) on the shop laptop with one of the boss's phones. Then stop and
   report.
3. **Stage 2, on the Mac (built 17 Nov 2026):** into the app: "Use your phone" in every
   place above, Admin → Boss's phones, the phone pages, password change on the phone,
   the change log, the backups; spec, README and Windows checklist; tests and
   screenshots.
4. **Stage 3, at the shop:** install the new app, set up both phones, final checks.

## What the phone test decides (and where it is set)

Every finding is a setting in **Admin → Boss's phones → Phone page** (press **Check**
after setting a name). Set them before the phones install the certificate: a name or
address the certificate doesn't cover yet makes a new one, and every phone installs
it again.

| The test found | Set |
|---|---|
| A name opens on the phone with no warning (e.g. `pawnshop.lan`, `pawnshop.local`) | **Name** → Check → Save |
| No name works | **This laptop's fixed address** and **QR codes open the address (password only)** |
| Adding a phone fails without it | **Ask for a discoverable passkey** |
| Port 8443 is taken on the laptop | **Port** |

The fixed address is worth setting in every case: the page then also works there,
with the password, if the name ever stops working.

## The test program (Stage 1a)

A separate program, not part of the app. **It never touches the shop's records:** it
keeps its own certificate, phones, test password and log in a folder of its own
(`~/PawnShopPhoneTest` on the Mac, `%LOCALAPPDATA%\PawnShopPhoneTest` on Windows), and
refuses to run in the shop's data folder or in any folder that holds `pawnshop.db`.

It shows, big, **the address the phones open** (for example
`https://pawnshop.lan:8443`), the computer's name and IP address, and:

- **Name to try:** a setting you can change at the shop without rebuilding
  (`pawnshop.lan`, `PAWNSHOP.local`, `pawnshop.home`, the computer's own `NAME.local`,
  or any name you type). The certificate covers all of the listed names, so switching
  between them needs no new certificate on the phone; a new name not on the list makes
  a new certificate (the phone installs it again). A passkey belongs to one name: after
  switching, add the phone again.
- **Get the shop certificate** (QR to download it), **Add a phone** (test password, then
  QR), **Ask the boss** (a test request with "Use your phone", its QR, the countdown,
  Cancel and "Type the password here instead"), the phones with **Remove**, and the log.
- **Ask for a discoverable passkey:** a switch to try if adding a phone fails.

### How to run it

- **Mac:** in the project folder, `venv/bin/python -m phone_signin_test`
- **Windows laptop:** in Command Prompt in the project folder (where `venv` is),
  **`venv\Scripts\python -m phone_signin_test`**
- To start with a name: add `--name pawnshop.lan` (or `--name PAWNSHOP.local`).
  Other ports: `--port 8443`.

### What to install on the Windows laptop while it has internet

1. Copy the new project files onto the laptop (as for every update).
2. In Command Prompt in the project folder: `venv\Scripts\pip install -r requirements.txt`
   (this adds the new packages; nothing else is needed on the laptop).
3. On each Android phone, while it has internet: update **Chrome** and **Google Play
   services** in the Play Store.

## Home test (Stage 1b at home, if an Android phone is at hand)

**You need:** the Mac and an Android phone with a screen lock and fingerprint or face,
both on your home Wi-Fi (not a guest network). Before starting, update Chrome and
Google Play services on the phone.

1. **On the Mac:** `venv/bin/python -m phone_signin_test`. If macOS asks whether Python
   may accept incoming connections, choose **Allow**.
2. **Test password:** type one (for example `1234`) and press **Set**.
3. **Name:** pick the Mac's own name ending in `.local` from the list (shown as
   `thants-macbook-air.local` or similar) and press **Use this name**. If your router
   has its own names for devices (some use `.lan` or `.home`), you can try one later.
4. **On the phone:**
   - Chrome ⋮ → Settings → Privacy and security → **Use secure DNS: Off**.
   - Android Settings → Private DNS: **Off** or **Automatic**. (Pixel: Network &
     internet → Private DNS. Samsung: Connections → More connection settings → Private
     DNS.)
5. **Certificate:** on the Mac press **Get the shop certificate**. On the phone, scan the
   QR with the camera, open the link, press **Download shop-ca.crt**, and check the code
   on the phone page matches the one on the Mac. Then install it:
   - Pixel / plain Android: Settings → Security & privacy → More security & privacy →
     Encryption & credentials → **Install a certificate → CA certificate** → Install
     anyway → choose `shop-ca.crt` in Downloads.
   - Samsung: Settings → Security and privacy → More security settings → **Install from
     device storage → CA certificate** → Install anyway → choose `shop-ca.crt`.

   (Menus differ a little between versions: search Settings for "CA certificate".) A
   notice "Network may be monitored" may appear afterwards; it is harmless. Press
   **Done** on the Mac.
6. **Open the address:** in Chrome on the phone, type the address shown big on the Mac
   (for example `https://thants-macbook-air.local:8443`). It must open with **no
   warning**, and say "This phone is not added". If it doesn't, note exactly what it says.
7. **Add the phone:** on the Mac press **Add a phone**, type the test password, and scan
   the QR with the phone. Give the phone a name, press **Add this phone**, and use your
   fingerprint. The Mac shows "Added". Then Chrome ⋮ → **Add to Home screen**.
8. **Ask the boss:** on the Mac press **Ask the boss**. On the phone tap the shop icon
   (or scan the QR), press **Approve with fingerprint or face**: the Mac shows
   "Approved · passkey". Also try:
   - **Refuse** → "Refused by the boss";
   - wait 60 seconds → "Expired";
   - **Use password** on the phone, and 5 wrong passwords → "Wait 60 seconds";
   - **Type the password here instead** on the Mac.
9. **No internet:** unplug the internet cable from the router (or switch the modem
   off), keeping the Wi-Fi on. Turn **mobile data off** on the phone. If Android asks
   about the network having no internet, choose to **stay connected**. Repeat step 8.
   Then turn **mobile data on** and repeat step 8 again.
10. **After a while:** lock the phone for 5 minutes, unlock it, repeat step 8. Close and
    start the test program again, repeat step 8.
11. **If adding the phone fails with no internet:** tick **Ask for a discoverable
    passkey** on the Mac and try again. If it still fails, add the phone with the
    internet back on, then try approving with it off again.
12. **Send me:** the phone's make, model and Android version; what worked and what
    didn't; photos of any message on the phone; and the log (the Log box, or the file
    `log.jsonl` in `~/PawnShopPhoneTest`).

## Shop test (Stage 1b at the shop)

**Before going:** update Chrome and Google Play services on the boss's phones (they need
a screen lock with fingerprint or face). Bring the router's admin password, and note
its brand and model. Install the new packages on the laptop while it has internet
(above).

**Router** (photograph each settings page you change):
1. The laptop and the phones on the same main Wi-Fi, not a guest network.
2. **AP isolation / client isolation: Off** for that Wi-Fi.
3. A fixed address for the laptop: a **DHCP reservation** for the laptop's Wi-Fi MAC
   address (for example 192.168.1.50).
4. If the router has "local DNS", "host names" or "DNS entries": add **`pawnshop`**
   pointing to that address, and write down the full name it gives (for example
   `pawnshop.lan`).

**Laptop (Windows 10/11):**
1. Settings → Network & internet → Wi-Fi → the shop network: **Network profile type:
   Private**, and **Random hardware addresses: Off**.
2. Settings → System → About → **Rename this PC** to `PAWNSHOP`, then restart (this gives
   it the name `PAWNSHOP.local`).
3. Firewall: when Windows asks the first time, tick **Private networks → Allow access**.
   If it doesn't ask, in Command Prompt run as administrator:
   `netsh advfirewall firewall add rule name="Pawn shop phones" dir=in action=allow protocol=TCP localport=8443,8080 profile=private`
4. Power: plugged in, and **Sleep: Never** while plugged in.

**Run the test:** `venv\Scripts\python -m phone_signin_test` in the project folder.
Then for one of the boss's phones, steps 2–8 of the home test, trying the names in this
order until one opens on the phone with no warning: the router's name (`pawnshop.lan`
or what the router gave), then `PAWNSHOP.local`.

**Each phone** (as in the home test): join the shop Wi-Fi; if it has no internet, choose
**stay connected** and **don't ask again**; on Samsung also Wi-Fi → ⋮ → Intelligent
Wi-Fi → **Switch to mobile data: Off**; Chrome **Use secure DNS: Off**; Private DNS
Off or Automatic; install the shop certificate; add the phone; Add to Home screen.

**Also check:**
- It still works after **restarting the router** and **restarting the laptop** (the
  laptop gets the same address; the test program started again).
- It still works after the phone has been **locked for a while** (10 minutes).
- With mobile data **off** and **on**.
- Refuse, expiry, Use password, 5 wrong passwords, and the PC link.

**Send me:** what worked with which name, photos of the router pages and of any message
on the phone, and `log.jsonl` from `%LOCALAPPDATA%\PawnShopPhoneTest`.

## Risks (most likely first)

1. **The local name may not be found on Android.** Android doesn't always find `.local`
   names, many home routers can't set a name, and Chrome's "Use secure DNS" or Android's
   Private DNS can bypass the shop router. Fallback if no name works (built in): the
   page at the laptop's fixed address, with the password on the phone.
2. **Android may not create a passkey without internet** (Google Password Manager may
   want it the first time). Fallbacks: the discoverable switch; or add each phone once
   with mobile data on (approving then works offline).
3. **With Wi-Fi without internet and mobile data on, Android may send traffic over
   mobile data** and not reach the laptop. Fix: "stay connected", and "switch to mobile
   data" off.
4. **Chrome must accept the shop certificate.** Android also shows a "network may be
   monitored" notice after installing one (harmless).
5. **Router client isolation, or a guest Wi-Fi network,** stops the phones reaching the
   laptop.
6. **Windows Firewall** blocks the phones if the Wi-Fi is marked Public.
7. **The laptop's address changing,** or Windows' random Wi-Fi address breaking the
   router's fixed address.
8. **Phones without Google Play services** (some Huawei models) can't use passkeys; they
   can still use "Use password" on the phone.
9. **The laptop asleep:** the phones can't reach it.
10. **60 seconds** may be short if the phone is in a pocket; the QR on the PC makes it
    quicker.

## Your decisions (17 Nov 2026)

- Build Stage 1a, which must never touch the shop's records: yes.
- The four packages and what they need, pinned: yes.
- Only registered phones can open the page: yes (so a staff member scanning the QR sees
  nothing).
- Change the password on the phone page, with the PC backup behind "Type the password
  here instead", logged: yes.
- 5 wrong tries, then a 1-minute wait, on the phone and the PC link, every wrong try
  logged: yes.
- The local name is chosen after Stage 1.

**Stage 2 (17 Nov 2026):** build it into the app so that whatever the real-phone test
finds needs only a setting:
- The name is a setting in Admin → Boss's phones, with a Check button.
- If no name works, the page still works at the laptop's fixed IP for "Use password";
  the certificate covers that IP too, and the authority stays limited to the shop's
  own names and address.
- "Ask for a discoverable passkey" is a setting too.
- Until a phone is added, nothing changes: the password on the PC, as now.
- "Type the password here instead" works everywhere, always.
