# Windows checklist (shop PC)

The long version of each step is in README.md, "Build the Windows app on the shop PC".

**The shop laptop:** Lenovo IdeaPad 1 15AMN7, 15.6", 1920 × 1080, Ryzen 5 7520U,
8 GB (5.7 GB usable), Windows 11 Home. Its USB-C is data only (no picture), so it
shows **one** external monitor, on **HDMI**.

**Bring:** `shwe-tha-min.zip` on a USB stick, a USB drive for backups, and the
second monitor plugged into the laptop's **HDMI** port. The PC needs internet for
steps 1 and 3.

## 1. Install Python 3.12

- [ ] Download Python 3.12.10 (64-bit):
  <https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe>
  (3.12.10 is the last 3.12 with a Windows installer. Not 3.13 or newer.)
- [ ] Run it. Tick **Add python.exe to PATH**, then **Install Now**.

## 2. Unzip, and the records on D:

Everything goes on **D:** (28 Nov 2026, the boss's choice): the app in `D:\PawnShop`, and
the shop's records in `D:\PawnShop\Data`, so they survive if Windows is reinstalled.

- [ ] Make the folder `D:\PawnShop`. Copy the zip into it, right-click →
  **Extract All…** → `D:\PawnShop`. Do not use Desktop or Documents (OneDrive).
- [ ] Make the folder `D:\PawnShop\Data`.
- [ ] **Tell the app where the records are** (once for this Windows user): open
  Command Prompt (Start → type `cmd` → Enter) and type
  `setx PAWNSHOP_DATA_DIR "D:\PawnShop\Data"`. It says `SUCCESS`. Then **sign out of
  Windows and sign in again** (so the Desktop shortcut sees it).
- [ ] Open `D:\PawnShop\shwe-tha-min`, click the address bar, type `cmd`, Enter. Type
  `echo %PAWNSHOP_DATA_DIR%`: it must say `D:\PawnShop\Data`.

## 3. Type these commands, one at a time

```
py -3.12 --version
py -3.12 -m venv venv
venv\Scripts\python -m pip install -r requirements-build.txt
venv\Scripts\python -m pytest
venv\Scripts\python -m PyInstaller pawnshop.spec --noconfirm
xcopy /E /I /Y dist\PawnShop D:\PawnShop\App
venv\Scripts\python scripts\seed_sample_data.py
```

- `--version` says `Python 3.12.10`.
- `pip install` brings the app's packages (a shorter list since 18 Nov 2026: the
  phone web page's packages are gone). If `D:\PawnShop\shwe-tha-min` already had a
  `venv` folder from an older zip, delete that folder first, then type the lines again.
- `pytest` runs all the tests in one go and ends with `passed` and no `failed`.
  **If anything fails, stop** and take a photo of the screen. The tests never
  touch `D:\PawnShop\Data`: they work in a temporary folder, and a test that
  tries to change anything in `D:\PawnShop\Data` fails at once.
- If `pytest` stops part way with `Windows fatal exception: access violation`, the
  zip was made before the evening of 28 Nov 2026: its tests kept every test's
  windows in memory until the PC ran out (the app itself never does this). Bring
  a new zip and set it up as above (a new `venv` too).
- PyInstaller ends with `Build complete!`.
- The last line makes the **sample data** (password `1234`), for step 4, in
  `D:\PawnShop\Data` (it says where: if it says `AppData`, the variable isn't set:
  step 2).

**Optional: how fast the lists are on this PC** (about a minute; it never stops the build):

```
venv\Scripts\python scripts\time_lists.py
```

- [ ] It prints one line for each list, with a busy day's 300 items, and a last
  line for the start-up intro (frames a second). If any line says **SLOW** (a
  list over 1 second, or the intro under 30 frames a second), take a photo of
  the screen and send it. Carry on with step 4 either way.

## 4. Check with the sample data

- [ ] **Display:** leave the laptop as the owner uses it (Settings → System →
  Display: **1920 × 1080**, Scale **150%**). The app fits by itself.
- [ ] Open the sample: type `D:\PawnShop\App\PawnShop.exe --sample` and press
  Enter. The app fills the screen and the taskbar shows. Nothing is cut off on
  the right or at the bottom: the ⓘ button is at the top right.
- [ ] **App size:** Admin (password `1234`) → **Screens** → App size: **Fit to
  screen** is chosen and the line under it says **Now 93%** (with the room it
  measured; take a photo if it says something else). The text is sharp, not blurry.
- [ ] **Start-up intro:** the Axora animation plays in the window first (about 8
  seconds) and moves smoothly, without jerks; when the logo has blurred away, the
  Counter shows at once.
  Close the app and open it again, then click during the intro: the Counter
  shows at once. The bottom-right corner of the intro says V1.0.
- [ ] **Screen size:** on the Counter, type the date 15 days ago and `500,000`,
  then Search. Three customer cards appear. Click W-6's customer, ဒေါ်နီနီဝင်း:
  the search, all three cards, **Total to collect** and the **Collect** button fit
  without scrolling, and the Collect button's text is whole.
- [ ] **Given back:** click the slim "receipts for the boss" bar at the top, then
  **Given back** on a card. "Does the paper now end with …?" shows with **No, back
  to boss** and **Yes, given back** both in view. Press **No, back to boss**.
- [ ] **Other sizes, and the app starting again by itself** (11 Dec 2026), with the
  sample opened from its practice icon (`PawnShop.exe --sample`):
  - Under the sizes it says what each looks like here ("Windows is at 150% on this
    screen … 67%: looks like 100%").
  - On the Counter, find a customer and leave the loan open. Admin → Screens →
    **80%**: it says "Not changed yet. Finish these first" with the Counter's loan.
    Press OK: the size stays. Go back to the Counter and press **Next customer**.
  - Open the **Boss screen**. Admin → Screens → **80%**: it asks "The app starts again
    now at 80%". Press **Yes**. The app closes and opens again by itself within a few
    seconds, with no intro: still the **SAMPLE DATA**, "Size changed to 80%" under the
    date, the Boss screen open again, everything a little smaller and sharp. The boss's
    phones reconnect by themselves.
  - If the app doesn't open again by itself: open it from the desktop icon, and send
    `D:\PawnShop\Data\pawnshop_sample.log`.
  - Do the same with **67%** and **100%** (at 100% on this laptop the right side and
    the bottom are cut off again; that is expected). Then choose **Fit to screen**.
  - With Windows at **125%** (Settings → System → Display → Scale), **80%** looks as
    Windows at 100%. Put Windows back as it was.
- [ ] **One copy at a time** (14 Dec 2026), with the sample open from its practice icon:
  - Double-click the **Pawn Shop (practice)** icon again: no second app opens, and the
    open one comes to the front. Press it a third time: the same.
  - Minimize the app to the taskbar, then double-click the icon: the app comes back,
    filling the screen as before.
  - Put another program in front of the app (File Explorer), then double-click the icon:
    the app comes in front of it. If the taskbar only flashes instead, take a photo.
  - Open the real app (`D:\PawnShop\App\PawnShop.exe` without `--sample`, from the
    Command Prompt or the Run box) while the practice app is open: it says "Pawn Shop
    (practice) is open. Close it first, then open Pawn Shop." Press OK: the practice app
    comes to the front, and the real one doesn't open.
  - After the restart check above (80% → Yes), the app opened again by itself, once.
- [ ] **Burmese words** (11 Dec 2026): the first tab says **ကောင်တာ**, and on the
  Counter the four choices say ရွေး · တိုးရှင်း · ရင်းသွင်း · ထပ်ယူ. Find a loan pawned
  14 months ago: its card has the red **ရက်လွန်နေပါသည်။**. Nothing is cut off at the top
  or the bottom of any Burmese word. Admin → Screens → **Words** → **English**: it says
  "English from the next start". Close the app and open the sample again: everything
  is in English (the red chip says **Overdue**). Choose **Burmese** again, and close
  and open the app once more.
- [ ] **Burmese names:** the name ဒေါ်နီနီဝင်း shows as Burmese letters, not
  boxes or `?`, in the app's own font (Noto Sans Myanmar), whatever Burmese fonts
  the laptop has: `D:\PawnShop\Data\pawnshop_sample.log` says `Burmese in Noto Sans Myanmar`
  on its newest "Started with" line. In History (password `1234`), **Table**: the
  Burmese names look the same as in the **Diary** (the same letters, the same width,
  nothing cut off at the top or the bottom), and a long Burmese address ends with …
  after a whole syllable. The same font on the Boss screen and the Customer screen.
- [ ] **History → Table → Back:** choose Payments, click a heading to sort, scroll
  down, then double-click a row: the loan's history opens. **Back to the table**
  returns to Payments, sorted and scrolled as before, with the row still chosen.
  Press the down arrow and Enter: the next row's loan opens.
- [ ] **Boss screen:** it opens full screen on the second monitor, at that
  monitor's own size (not smaller like the main window), and the
  keyboard stays on the Counter. Renew W-6 for 1 month: its receipt shows on
  the Boss screen at once, Burmese name included. F11 there switches full
  screen off and on.
- [ ] **Reports:** it opens without the password: the Counter report (only Total
  collected shows, and the payments without their interest; the rest has dots and
  an eye), the Entry report (today's new
  loans by item number) and the forfeit lists, with nothing cut off at the shop
  PC's screen size. Press an eye, type `1234`: everything shows, and **Lock**
  hides it again.
- [ ] **Excel export:** Reports → **Export to Excel** (password `1234`) → **Open it**. It opens in
  Excel with the sheets Counter report, Entry report, Forfeits and All loans, and
  W-6's renewal is there with its Burmese name: click its cell, and Excel's font box
  says **Pyidaungsu**. Do the same in History, and in History → **Table** → Payments.
- [ ] **About:** the ⓘ button shows the crystal A and "Licensed to: Sample Pawn Shop". Right-click
  `D:\PawnShop\App\PawnShop.exe` → Properties → **Details**: Pawn Shop Counter,
  version 1.0, Thant Thu Aung (Teddy), © 2026 Thant Thu Aung.
- [ ] **Item numbers:** Night entry (password `1234`) shows the next number, greyed,
  and it can't be typed over. Add a line with **Small box** chosen: the green box
  above the form says to write its number, with "Small box" and the customer's name,
  and the line is highlighted in the list. Add another, then click the first line, change the name
  and press **Save line**: it keeps its number. Only the last line has an ×.
- [ ] **Large amount:** in Night entry, type an amount of 109,200,000. It asks "Is it
  right?" with the cursor on **No**: Enter goes back to the amount box.
- [ ] **Money to count:** on the Counter, choose a loan: its item code shows big at
  once. Press **Send to count**: the Counter clears, and a **Count 1** card shows at
  the top. Search for the same loan: it says "Waiting to be counted: Count 1", with
  no Collect. Press **Counted ✓**: the card says it is saved, and Reports has the
  payment. Close the app with another job waiting: it asks first.
- [ ] **Special rate:** on a loan of 2,000,000 or less, press **Special rate**. It
  asks for the password (`1234`), then the rate is 2.5% and the total changes.
  Admin → Change log has it.
- [ ] **Past its 1-year date:** in Lost receipts, type `gold chain` in **What item is
  it?** and note B-1's first line (U Hla Maung). Search it on the Counter: a red
  warning at the top says it is past its 1-year date, and Collect is grey. Press
  **Boss allows this payment** and type `1234`: the warning turns orange and Collect
  works.
- [ ] **Lost receipts:** the tab opens on "Find a loan without the receipt". Type
  `U Mya`: the loans show as you type, with ticks. Press **Cases**, open LR-5
  (ဒေါ်ခင်မာ) → **Redeem without receipt**, tick **Proof checked on paper**, type
  `1234`: it is saved. Burmese in the cards and the case shows as letters.
- [ ] **Add money:** on the Counter, choose an active loan → **Add money**, type
  `100,000`, choose **Pay later**: the new line keeps the last line's date and
  the total box says "The boss gives … 100,000 Ks". Save: the card in the list at
  the top says "gives 100,000 Ks", and the Boss screen says "Give 100,000 Ks".
  Press **🔒 Cancel** on the card, type `1234`: it is gone and the loan is as
  before. Reports shows Money given out and the Net cash.
- [ ] **Customer screen:** press the two people button in the header. It opens and
  shows the shop name. Send a loan to count: its name and amount appear on it at
  once. Press **Counted ✓**: the line disappears. Close the app and open it again:
  the window opens again. The laptop has two screens at most (its own and the HDMI
  monitor), so it opens as a **normal window**: drag it where a customer can read
  it. Then try Admin → **Screens**: picking the HDMI monitor for the Customer screen
  swaps them; pick them back. Read it from where a customer stands.
- [ ] **USB backup:** Admin → Backup → **Back up now** → pick the USB drive. A
  new `.db` file is on the drive.
- [ ] Close the app with its **X** (not by closing Command Prompt). A new file
  is in `D:\PawnShop\Data\backups\`.

## 5. The shop's own database

- [ ] Desktop shortcut: right-click `D:\PawnShop\App\PawnShop.exe` → (Windows 11:
  **Show more options**) → **Send to** → **Desktop (create shortcut)**. Rename it
  "Pawn Shop".
- [ ] Open it. If you see "Windows protected your PC": **More info** → **Run anyway**.
- [ ] **The records are on D:** Admin → Backup → "Database file" must say
  `D:\PawnShop\Data\pawnshop.db`. If it says `AppData`, close the app, sign out and in
  again (step 2), and check again before entering anything.
  There is no SAMPLE DATA at the top.
- [ ] The owner sets the password, then Admin → **Shop name** (About shows it).
- [ ] **Go-live date**, on the first day the shop uses the app (not before):
  Admin → Go-live date → today → **Save go-live date**. Check it: on the
  Counter, search yesterday's date with any amount. It says *"This receipt is
  from before the app started… Use the paper book."*
- [ ] **Item numbers**, the same day: Admin → Item numbers → **Next number for
  2026**. If the paper book is at W-3456, type 3457 and press **Save next
  number**. Night entry now shows W-3457.
- [ ] Admin → Backup → **Back up now** to the USB drive (it remembers the folder).

## 6. The boss's phones: Boss OK

Until a phone is added, **nothing changes**: the password is typed on the PC, as
before. The boss approves in our own app, **Boss OK** (`PHONE_APP_PLAN.md`): nothing
to set on the router, no certificate on the phone. The zip brings `dist\Boss-OK-<version>.apk`
and adb for Windows in `tools\platform-tools\`. Install it **from the laptop** (below) or
**send the file** in Viber or Telegram (after that).

Two kinds of phone, one app (Admin decides which):

- **Approval phones** (the boss's Samsung, his daughter's phone): they approve, show Items
  to fetch and Today, and keep **no copy** of the records. Each needs **Android 11 or newer**,
  a screen lock and a fingerprint.
- **The shop's backup phone** (the Infinix SMART 9): it stays in the shop **on its
  charger**, keeps the copy of the records all day, looks up loans when the laptop is off,
  and can restore a PC. It approves nothing. It needs a **screen lock PIN** (no fingerprint
  needed). Boss OK shows only **Look up** and **More** on it.

### Router and laptop

- [ ] The laptop and the phones use the same **main Wi-Fi**, not a guest network.
- [ ] **AP isolation / client isolation: Off** for that Wi-Fi (photograph the page if
  you change it).
- [ ] Laptop: Settings → Network & internet → Wi-Fi → the shop network: **Network
  profile type: Private**.
- [ ] Laptop: Settings → System → Power: **Sleep: Never** while plugged in. The phones
  can't reach a sleeping laptop.
- [ ] A fixed address for the laptop is **not needed**: Boss OK finds the laptop on the
  Wi-Fi by itself and checks it is the same laptop. Admin → Boss's phones → **This
  laptop on the Wi-Fi** shows its address now, for information.
- [ ] **Firewall:** the first time the app starts its phone link (the first **Add a
  phone**), Windows asks: tick **Private networks** → **Allow access**. If it doesn't
  ask and the phones can't reach it, in Command Prompt **run as administrator**:
  `netsh advfirewall firewall add rule name="Pawn shop phones" dir=in action=allow protocol=TCP localport=8443 profile=private`
- [ ] The pawn shop app open on the laptop.

### Each phone: join the shop Wi-Fi

Menus differ between makes and Android versions. If a menu below isn't there,
**search Settings** for the words in bold.

- [ ] **Join the shop Wi-Fi.** If it says the network has no internet, choose to
  **stay connected** (and "don't ask again"). So that it doesn't leave the Wi-Fi for
  mobile data:
  - Samsung: Settings → Connections → Wi-Fi → ⋮ → **Intelligent Wi-Fi** → **Switch
    to mobile data: Off**.
  - Xiaomi: Settings → Wi-Fi → **Wi-Fi assistant** → switching to mobile data **Off**.
  - Pixel: Settings → Network & internet → **Adaptive connectivity: Off**.

### Each phone: install Boss OK (once, about 5 minutes)

- [ ] **Auto Blocker off** (Samsung): Settings → Security and privacy → **Auto
  Blocker** → Off. It blocks installing from the laptop. (Xiaomi and Pixel have none.)
- [ ] **Developer options on:**
  - Samsung: Settings → About phone → Software information → tap **Build number**
    7 times → the phone's PIN.
  - Xiaomi: Settings → About phone → tap **OS version** (HyperOS/MIUI) 7 times. Then
    Settings → Additional settings → Developer options → **Install via USB: On**
    (it asks for the Mi account).
  - Pixel: Settings → About phone → tap **Build number** 7 times.
  - Any phone: search Settings for "Build number".
- [ ] **Install, by Wi-Fi** (the phone on the shop Wi-Fi): Developer options →
  **Wireless debugging** → On → Allow → tap the words **Wireless debugging** → **Pair
  device with pairing code**. On the laptop, in the project folder (as in step 3):
  `venv\Scripts\python scripts\install_boss_app.py --wireless`, then type the
  "IP address & Port" and the 6-digit code the phone shows.
- [ ] **Or by USB cable:** Developer options → **USB debugging** → On. Plug the phone
  into the laptop, then `venv\Scripts\python scripts\install_boss_app.py`. On the
  phone: "Allow USB debugging?" → tick **Always allow from this computer** → Allow.
- [ ] If Google Play Protect asks: **Don't send** / **Install anyway**.
- [ ] **One Boss OK only:** open the phone's app list (swipe up) and search "Boss OK":
  exactly one icon. Not in Samsung's **Dual Messenger / Dual Apps**, not in **Secure
  Folder** (the script installs only for the phone's own user; a second copy would be
  an empty Boss OK).
- [ ] Afterwards: Developer options → **Wireless debugging Off** and **USB debugging
  Off** (Developer options may be switched off too; Boss OK stays). **Auto Blocker
  back On.**

### Or: send Boss OK as a file (Samsung or Xiaomi, no laptop or Developer options)

The same app, signed with the same key: a newer version sent the same way updates it and
keeps its setup.

- [ ] Send `dist\Boss-OK-<version>.apk` to the boss's phone in **Viber** or **Telegram**
  (from Viber or Telegram on the laptop, or from another phone).
- [ ] **Samsung: Auto Blocker off:** Settings → Security and privacy → **Auto Blocker** →
  Off. (Xiaomi has none.)
- [ ] On the phone, open the chat and **tap the file**. If it says the phone isn't allowed
  to install unknown apps from this source: **Settings** → **Allow from this source**
  (for Viber or Telegram) → Back.
  - Xiaomi may show its own warning first, with a few seconds' wait: tick that you
    understand the risk → **Continue**.
- [ ] **Install** (or **Update**, for a newer version).
- [ ] If **Google Play Protect** warns: **More details** → **Install anyway** (and
  **Don't send** if it offers to send the app for a scan).
- [ ] Switch the **allow off again**: search Settings for **Install unknown apps** →
  Viber (or Telegram) → **Off**.
  - Samsung: Settings → Apps → ⋮ → Special access → Install unknown apps.
  - Xiaomi: Settings → Apps → Permissions → Install unknown apps.
- [ ] **Samsung: Auto Blocker back On.**
- [ ] **One Boss OK only:** search the app list for "Boss OK": exactly one icon (not in
  Dual Messenger / Dual Apps, not in Secure Folder).

### The Infinix (the shop's backup phone): install by file and its settings

Infinix's menus (XOS 14) are from other owners' notes, not checked on this phone yet: if a
menu isn't there, **search Settings** for the words in bold, and photograph what you find.

- [ ] **Screen lock: PIN.** Settings → Security (or Password & security) → **Screen lock**
  → PIN. No fingerprint is needed.
- [ ] Join the shop Wi-Fi as above; if it says "no internet", **stay connected**.
- [ ] **Install by file:** send `dist\Boss-OK-<version>.apk` in **Telegram** (or Viber) →
  tap the file → "not allowed to install unknown apps from this source" → **Settings** →
  **Allow from this source** → Back → **Install**. If **Google Play Protect** warns: **More
  details** → **Install anyway** (and **Don't send**). If XOS shows its own **security
  scan** first, let it finish, then **Install anyway** / **Continue**.
- [ ] Switch the **allow off again**: search Settings for **Install unknown apps** →
  Telegram → **Off**.
- [ ] **One Boss OK only** (XOS has **App twin / Dual apps**: not there).
- [ ] **Battery, or XOS stops the copy with the screen off** (search Settings for each word):
  - Settings → Apps → Boss OK → Battery (or **Power saving**) → **No restrictions** /
    **Unrestricted**.
  - **Auto-start** (Settings → Apps → Auto-start management, or Phone Master → Auto-start):
    Boss OK **On**.
  - **Power marathon** / **Ultra power saving**: **Off**. Phone Master's **Smart power
    saving** / app freezing: Boss OK **not** frozen.
  - In Recents, pull Boss OK down (or tap its lock) to **lock it**, so "Clear all" leaves it.
  - Boss OK → More shows **"Battery: allowed to run in the background"**; if not, press **Let
    it run in the background** → Allow.
- [ ] Boss OK's notification "Boss OK is connected to the shop's PC · The shop's backup
  phone: it keeps the copy of the records up to date" stays: that is how Android lets it run
  all day (Android 14 doesn't time it out; it starts again by itself after a restart).
- [ ] Note: **from 2027**, Android installs a file sent like this only from a registered
  developer. Boss OK will then need Google's free **student/hobbyist** developer
  account, or the **laptop way** above (which keeps working).

### Each phone: set Boss OK up

- [ ] On the laptop: Admin → Boss's phones → **Add an approval phone** for the boss's
  phones, **Add the shop's backup phone** for the Infinix (the first phone: the boss
  password once; after that the boss's OK, or **Type the password here instead**).
- [ ] **The Infinix's restore code:** Add the shop's backup phone first asks the boss for a
  **restore code** (8 digits or more, twice). Only the boss knows it, not staff: Restore a PC
  from the phone needs it as well as the phone's PIN. **Write it down and keep it at home
  with the USB drive**: the PC doesn't keep it. A minute after the phone is added, its line in
  Admin says "Restore code: set …".
- [ ] On the phone: open **Boss OK**, check its name, **Scan the QR code**, allow the
  camera once, point it at the laptop's QR code, then the fingerprint (the Infinix: its
  PIN). It says **"Added: …"**; the laptop's list shows the phone with its kind and
  **Fingerprint or PIN**.
- [ ] Boss OK → More → **About this phone**: **Where the app's keys are kept** says "The
  secure chip (StrongBox)" or "The phone's secure area (TEE)" (green). "Software only" (red):
  don't use that phone.
- [ ] **The boss's Samsung** (it had the test version 0.3.0-beta with a copy): after the
  update, Boss OK deletes its copy by itself; About this phone → **Copy of the records**:
  "None: an approval phone keeps no copy of the records".

### The buzz (optional: Boss OK's switch, off to start)

- [ ] In Boss OK: **Buzz when the PC asks** → On → allow notifications → "Let app
  always run in background?" → **Allow**. Boss OK then says "Battery: allowed to run
  in the background".
- [ ] The phone's own battery settings, or it may stop the buzz:
  - Samsung: Settings → Apps → Boss OK → Battery → **Unrestricted**. And Settings →
    Battery → Background usage limits → **Never sleeping apps** → + → Boss OK (and
    make sure it is not under Sleeping or Deep sleeping apps).
  - Xiaomi: Settings → Apps → Manage apps → Boss OK → **Autostart: On** and Battery
    saver → **No restrictions**. In Recents, pull Boss OK down to lock it.
  - Pixel: Settings → Apps → Boss OK → App battery usage → **Unrestricted**.
  - Any phone: search Settings for "Unrestricted" or "battery optimisation".
- [ ] A quiet notification "Boss OK is listening for the shop's PC" stays while it is
  on: that is how Android lets it run.

### The shop test

- [ ] Press **Lock**, then open **Admin**: the PC shows **Use your phone** with "Open
  Admin" and a 60-second countdown (no QR code). The **Boss screen** shows "Waiting
  for your OK on your phone", "Open Admin" and the time left; the **Customer screen**
  shows nothing of it. Within a few seconds Boss OK shows "The PC asks for your OK ·
  Open Admin" → **Approve** → fingerprint: Admin opens, and the Boss screen's banner
  goes. Do the same for Night entry and History.
- [ ] **Stop asking** on the PC: the panel, Boss OK's request and the Boss screen's
  banner go.
- [ ] **Items to fetch** (Boss OK 0.2.0): redeem a loan at the Counter: its item number
  shows on Boss OK's **Items** page within 2 seconds, on every phone. **Done** on one phone:
  struck through on the other too. A redeem sent to count shows only when **Counted ✓** is
  pressed.
- [ ] **Look up** (Boss OK): type an item number: the same total to redeem as the Counter.
- [ ] The places inside: Night entry → **Change date**; Reports → an **eye** and
  **Export to Excel**; Counter → **Special rate**, **Boss allows this payment** (B-1),
  **🔒 Cancel** on an Add money card; Lost receipts → **Redeem without receipt** and
  **Close as not found**. Each asks the phone.
- [ ] **Refuse** in Boss OK: the PC says "Refused on …" and **Ask again**. Wait 60
  seconds: "No answer in 60 seconds."
- [ ] **Type the password here instead** on the PC: it works. Five wrong passwords:
  "Wait 60 seconds". Then, in Boss OK, **Use password**.
- [ ] With **mobile data on** (the shop Wi-Fi has no internet): still works. Lock the
  phone for 10 minutes, then try again.
- [ ] In Boss OK, **Change the boss password**. Then open Admin on the PC with **Type
  the password here instead** and the new password.
- [ ] **Recent OKs** in Boss OK, and Admin → Change log → **Boss's OKs only**: the same.
- [ ] **The laptop's address changes:** restart the router, then the laptop (or give the
  laptop another address): Boss OK says "Looking for the shop's laptop…", then
  "Connected" by itself.
- [ ] **The buzz** (if on): the phone's screen off for 10 minutes; then Lock and open
  Admin on the PC: the phone buzzes; tap it → Approve.
- [ ] A second phone: add it the same way (the boss approves on the first one).
- [ ] **Remove** a phone in Admin (with another phone still added): approve on the
  other phone; Boss OK on the removed one says "This phone was removed on the PC".
- [ ] **Every phone lost:** Admin → Boss's phones → **Remove** → **Type the password
  here instead** → the password: removed. (Add the phone again afterwards.)
- [ ] Admin → **Change log**: every request is there (approved on which phone, refused,
  no answer, cancelled) and every wrong password.
- [ ] Admin → Backup → **Back up now** to the USB drive: the phones are in the backup.
- [ ] **The backup phone:** Look up on the Infinix with the laptop's Wi-Fi off: the loan
  shows, with "From the copy". On the PC, with the Infinix off for 30 minutes in shop hours:
  "Backup phone away since …" under the date. At closing time the summary on the boss's
  phone ends with the USB backup line and "Shop backup phone: up to date".
- [ ] An **approval phone** with the laptop off: Look up says "Look up needs the laptop. This
  phone keeps no copy of the records."
- [ ] **Payments taken on paper** (for the day the PC is off): on the Counter, **Enter payments
  taken on paper…** → the day on the sheet → the boss's OK → each payment from the sheet with the
  amount written. A wrong amount is refused ("The sheet says …"). The line "Paper payments for
  20 Nov: 5 · total …" must match the sheet's total. Reports for that day shows them "From paper".
- [ ] **The restore code:** on the Infinix, More → Restore a PC from this phone → scan a
  restore QR code (Admin → Backup → Restore from the boss's phone, on the laptop itself), then
  type a wrong code: "That is not the restore code. 4 more tries…" → **Cancel**. History on the
  laptop shows the wrong try within a minute. (Don't try 5 times: that locks Restore for an
  hour; Admin → **Change restore code** ends the lock.)

### If Boss OK doesn't work

- **"The shop's laptop does not answer":** the same Wi-Fi? The app open on the laptop?
  The laptop awake? Firewall (Private)? Client isolation off?
- **The install says "signed with another key":** uninstall Boss OK on the phone,
  install again, and add the phone again in Admin.
- **"This phone's key no longer works":** a new fingerprint was added on the phone.
  Boss OK → About this phone → **Set this phone up again**; remove the old entry in
  Admin; add the phone again.
- **No buzz:** the battery settings above; Settings → Apps → Boss OK → Notifications
  on; and the buzz only works on the shop Wi-Fi.
- **No phone at hand:** **Type the password here instead** always works on the PC.

## 7. Update with update_laptop.bat

For each new zip, once the app is set up (steps 1 to 3). No admin rights needed; the
internet only if the package list changed (the window says so).

- [ ] With AnyDesk's file transfer, put three files in `D:\PawnShop`: the zip
  (`shwe-tha-min-<commit>.zip`), `update_laptop.bat` and `go_back.bat`. An older zip there
  can stay: the newest is used, and the window says which.
- [ ] Plug the laptop in and keep it awake: the tests take about half an hour.
- [ ] Close Pawn Shop, and any File Explorer or Command Prompt window open in
  `D:\PawnShop\shwe-tha-min` or `D:\PawnShop\App`.
- [ ] Double-click `D:\PawnShop\update_laptop.bat`. It checks first: the records setting
  (`PAWNSHOP_DATA_DIR` = `D:\PawnShop\Data`), Pawn Shop closed (if not, it waits), the zip,
  the `venv`, and room on D:. Then it says what it will do; press **Enter** to start.
- [ ] What it does, saying how far it is all along (every 15 seconds during the tests):
  - copies `D:\PawnShop\Data` to `D:\PawnShop\Backups\Data-before-update-<date-time>`
    (`Data` itself is never changed);
  - renames `shwe-tha-min` to `shwe-tha-min-old-<date-time>` and unpacks the zip into a
    new `shwe-tha-min`, then moves the `venv` over;
  - runs all the tests;
  - builds the app, renames `App` to `App-old-<date-time>`, and puts the new app in `App`;
  - makes the desktop icon **Pawn Shop (practice)** again (`PawnShop.exe --sample`);
  - keeps Boss OK's file (`dist\Boss-OK-*.apk`) and adb (`tools\platform-tools`).

  Nothing is deleted. An older `shwe-tha-min-old` stays as it is.
- [ ] It ends with **DONE** and the checks to do by hand (from part 4, with the restart
  check, the Burmese check and one copy at a time). Do them.
- [ ] **If it stops** (red **STOPPED**), it says why and what to do next. If a test fails,
  nothing is built and `D:\PawnShop\App` is unchanged. Everything it did is in
  `D:\PawnShop\Logs\update-<date-time>.txt`: send that file.
- [ ] **To go back** to the app from before: close Pawn Shop and double-click
  `D:\PawnShop\go_back.bat`. It shows what it will rename and asks first (type **Y**). It
  puts the old `shwe-tha-min` and `App` back and leaves `Data` as it is. The new app
  upgrades the records (database 21) the first time it opens them; the old app then says
  "This database was made by a newer version of the app", and go_back.bat says how to
  put the records' copy from before the update back too.
- [ ] The old folders take room on D:. Move them to a USB drive only once the new app has
  worked for a while.

## If something goes wrong

- `'py' is not recognized`: run the Python installer again → **Modify**, and
  make sure Python is added to PATH.
- The antivirus removed `PawnShop.exe`: add `D:\PawnShop` to its exceptions,
  then type the PyInstaller and `xcopy` lines again.
- The app does not open: look in `D:\PawnShop\Data\pawnshop.log`.
- **The app asks to choose a password, though the shop has one:** stop, enter
  nothing. It can't see `D:\PawnShop\Data` (a new Windows user, or Windows was
  reinstalled), so it opened a new, empty set of records on C:. Close it, do step 2's
  `setx` line again, sign out and in, and check Admin → Backup's "Database file".
- **Windows reinstalled:** the app and the records are still on D:. Install Python
  (step 1), do step 2's `setx` line, sign out and in, then step 3 from
  `D:\PawnShop\shwe-tha-min` (a new `venv`: delete the old `venv` folder first). The
  firewall asks again the first time a phone connects (step 6).
