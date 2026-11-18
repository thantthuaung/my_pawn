# Windows checklist (shop PC)

The long version of each step is in README.md, "Build the Windows app on the shop PC".

**Bring:** `shwe-tha-min.zip` on a USB stick, a USB drive for backups, and the
second monitor plugged in. The PC needs internet for steps 1 and 3.

## 1. Install Python 3.12

- [ ] Download Python 3.12.10 (64-bit):
  <https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe>
  (3.12.10 is the last 3.12 with a Windows installer. Not 3.13 or newer.)
- [ ] Run it. Tick **Add python.exe to PATH**, then **Install Now**.

## 2. Unzip

- [ ] Make the folder `C:\PawnShop`. Copy the zip into it, right-click →
  **Extract All…** → `C:\PawnShop`. Do not use Desktop or Documents (OneDrive).
- [ ] Open `C:\PawnShop\shwe-tha-min`, click the address bar, type `cmd`, Enter.

## 3. Type these commands, one at a time

```
py -3.12 --version
py -3.12 -m venv venv
venv\Scripts\python -m pip install -r requirements-build.txt
venv\Scripts\python -m pytest
venv\Scripts\python -m PyInstaller pawnshop.spec --noconfirm
xcopy /E /I /Y dist\PawnShop C:\PawnShop\App
venv\Scripts\python scripts\seed_sample_data.py
```

- `--version` says `Python 3.12.10`.
- `pytest` ends with `passed` and no `failed`. **If anything fails, stop** and
  take a photo of the screen.
- PyInstaller ends with `Build complete!`.
- The last line makes the **sample data** (password `1234`), for step 4.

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
- [ ] Open the sample: type `C:\PawnShop\App\PawnShop.exe --sample` and press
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
- [ ] **Other sizes:** Admin → Screens → App size → **90%**. It says "90% from the
  next start". Close the app and open the sample again: everything is a little
  smaller and still sharp. Do the same with **80%** and **100%** (at 100% on this
  laptop the right side and the bottom are cut off again; that is expected).
  Then choose **Fit to screen** again, and close and open the app once more.
- [ ] **Burmese names:** the name ဒေါ်နီနီဝင်း shows as Burmese letters, not
  boxes or `?`. In History (password `1234`), **Table**: the Burmese names look the
  same as in the **Diary** (the same letters, nothing cut off at the top or the
  bottom), and a long Burmese address ends with … after a whole syllable.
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
  W-6's renewal is there with its Burmese name. Do the same in History,
  and in History → **Table** → Payments.
- [ ] **About:** the ⓘ button shows the crystal A and "Licensed to: Sample Pawn Shop". Right-click
  `C:\PawnShop\App\PawnShop.exe` → Properties → **Details**: Pawn Shop Counter,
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
  the window opens again. With **three screens**, check it opens on its own screen,
  then try Admin → **Screens**: picking the Boss screen's screen swaps them. Read it
  from where a customer stands.
- [ ] **USB backup:** Admin → Backup → **Back up now** → pick the USB drive. A
  new `.db` file is on the drive.
- [ ] Close the app with its **X** (not by closing Command Prompt). A new file
  is in `%LOCALAPPDATA%\PawnShop\backups\`.

## 5. The shop's own database

- [ ] Desktop shortcut: right-click `C:\PawnShop\App\PawnShop.exe` → (Windows 11:
  **Show more options**) → **Send to** → **Desktop (create shortcut)**. Rename it
  "Pawn Shop".
- [ ] Open it. If you see "Windows protected your PC": **More info** → **Run anyway**.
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

## 6. The boss's phones (after the phone test)

Until a phone is added, **nothing changes**: the password is typed on the PC, as
before. Do this part once the shop's phone test (`PHONE_SIGNIN_PLAN.md`, "Shop
test") has shown which name works. Whatever it found is a setting in **Admin →
Boss's phones**: nothing to rebuild.

**While the laptop has internet:** nothing extra (step 3 installs the phone
packages too). **On each phone, while it has internet:** update **Chrome** and
**Google Play services** in the Play Store. The phone needs a screen lock with
fingerprint or face.

### Router (photograph each settings page you change)

- [ ] The laptop and the phones use the same **main Wi-Fi**, not a guest network.
- [ ] **AP isolation / client isolation: Off** for that Wi-Fi.
- [ ] A **fixed address for the laptop**: a DHCP reservation for the laptop's Wi-Fi
  MAC address, for example `192.168.1.50` (turn off Random hardware addresses on
  the laptop first, below, so its MAC address stays the same).
- [ ] If the router has "local DNS", "host names" or "DNS entries": add **`pawnshop`**
  pointing to that address. Write down the full name it gives (for example
  `pawnshop.lan` or `pawnshop.home`).

### Laptop

- [ ] Settings → Network & internet → Wi-Fi → the shop network: **Network profile
  type: Private**, and **Random hardware addresses: Off**.
- [ ] Settings → System → Power: **Sleep: Never** while plugged in. The phones can't
  reach a sleeping laptop.
- [ ] If the test used the laptop's own name: Settings → System → About → **Rename
  this PC** to `PAWNSHOP`, then restart (its name is then `pawnshop.local`).
- [ ] **Firewall:** the first time the app starts its phone page (the **Check**
  button below does it), Windows asks: tick **Private networks** → **Allow access**.
  If it doesn't ask and the phones can't reach it, in Command Prompt **run as
  administrator**:
  `netsh advfirewall firewall add rule name="Pawn shop phones" dir=in action=allow protocol=TCP localport=8443,8080 profile=private`

### In the app: Admin → Boss's phones → Phone page

Set these **before** any phone installs the certificate. A name or address
changed later makes a new certificate, and every phone then installs it again.

- [ ] **This laptop's fixed address:** press **Use 192.168.1.50** (the laptop's
  address now). It must be the address the router reserved. If the app says
  "This laptop is not at … now", the reservation is not working yet.
- [ ] **Name:** type the name the test found (for example `pawnshop.lan`) and press
  **Check**. It must say "… leads to this laptop (192.168.1.50), and the phone page
  answers there." Anything else says what to fix.
- [ ] **If no name worked in the test:** turn on **QR codes open the address
  (password only)**. The phones then open `https://192.168.1.50:8443` and approve
  with the password typed **on the phone** (no fingerprint: passkeys need a name).
- [ ] **If adding a phone failed in the test without it:** turn on **Ask for a
  discoverable passkey**.
- [ ] Leave the **Port** at 8443. Press **Save**.

### Each phone

Menus differ between makes and Android versions. If a menu below isn't there,
**search Settings** for the words in bold.

- [ ] **Join the shop Wi-Fi.** If it says the network has no internet, choose to
  **stay connected** (and "don't ask again"). So that it doesn't leave the Wi-Fi
  for mobile data:
  - Samsung: Settings → Connections → Wi-Fi → ⋮ → **Intelligent Wi-Fi** → **Switch
    to mobile data: Off**.
  - Xiaomi: Settings → Wi-Fi → **Wi-Fi assistant** → switching to mobile data **Off**.
  - Pixel: Settings → Network & internet → **Adaptive connectivity: Off**.
- [ ] **Chrome:** ⋮ → Settings → Privacy and security → **Use secure DNS: Off**.
- [ ] **Private DNS: Off** (or Automatic):
  - Samsung: Settings → Connections → More connection settings → **Private DNS**.
  - Xiaomi: Settings → Connection & sharing → **Private DNS**.
  - Pixel: Settings → Network & internet → **Private DNS**.
- [ ] **The shop certificate:** on the laptop, Admin → Boss's phones → Shop
  certificate → **Show its QR code**. Scan it with the phone's camera, open the
  link, press **Download shop-ca.crt**, and check the code on the phone matches
  the fingerprint on the laptop. Then install it:
  - Samsung: Settings → Security and privacy → More security settings → **Install
    from device storage** → **CA certificate** → Install anyway → `shop-ca.crt`.
  - Xiaomi: Settings → Passwords & security → Privacy → Encryption & credentials →
    **Install a certificate** → **CA certificate** → Install anyway → `shop-ca.crt`.
  - Pixel: Settings → Security & privacy → More security & privacy → Encryption &
    credentials → **Install a certificate** → **CA certificate** → Install anyway →
    `shop-ca.crt`.
  - Any phone: **search Settings for "CA certificate"**.

  A notice "Network may be monitored" may appear afterwards; it is harmless.
  Press **Hide it** on the laptop (the download stops).
- [ ] **Open the page:** in Chrome type the address the laptop shows under Boss's
  phones ("The phone page is running: https://pawnshop.lan:8443"). It must open
  with **no warning** and say "This phone is not added".
- [ ] **Add the phone:** on the laptop, Boss's phones → **Add a phone**. The first
  phone: type the boss password once. After that: the boss approves on a phone he
  already has (or **Type the password here instead**). A QR code shows: scan it,
  give the phone a name (for example "Boss's Samsung"), press **Add this phone**,
  and use the fingerprint. The laptop says "Added: …".
- [ ] Chrome ⋮ → **Add to Home screen**: the shop icon. The boss opens it from there.

### Check

- [ ] Press **Lock**, then open **Admin**: the PC shows **Use your phone** with "Open
  Admin" and a 60-second countdown (no QR code). The **Boss screen** shows "Waiting
  for your OK on your phone", "Open Admin" and the time left; the **Customer
  screen** shows nothing of it. Tap the shop icon on the phone → **Approve** →
  fingerprint: Admin opens, and the Boss screen's banner goes. Do the same for Night
  entry and History.
- [ ] **Stop asking** on the PC: the panel and the Boss screen's banner go.
- [ ] The places inside: Night entry → **Change date**; Reports → an **eye** and
  **Export to Excel**; Counter → **Special rate**, **Boss allows this payment** (B-1),
  **🔒 Cancel** on an Add money card; Lost receipts → **Redeem without receipt** and
  **Close as not found**. Each asks the phone.
- [ ] **Refuse** on the phone: the PC says "Refused on …" and **Ask again**. Wait 60
  seconds: "No answer in 60 seconds."
- [ ] **Type the password here instead** on the PC: it works. Five wrong passwords:
  "Wait 60 seconds". Then, on the phone, **Use password**.
- [ ] **Every phone lost:** Admin → Boss's phones → **Remove** → **Type the password
  here instead** → the password: removed. (Add the phone again afterwards.)
- [ ] On the phone page, **Change the boss password**. Then open Admin on the PC with
  **Type the password here instead** and the new password.
- [ ] Restart the **router**, then the **laptop**: it still works (Boss's phones still
  shows 192.168.1.50).
- [ ] Lock the phone for 10 minutes, then try again. Try with mobile data **off**
  and **on**.
- [ ] A second phone: add it the same way (the boss approves on the first one).
- [ ] **Remove** (for a lost phone): Boss's phones → Remove → approve on the other
  phone. The removed phone's page says "This phone is not added".
- [ ] Admin → **Change log**: every request is there (approved on which phone, refused,
  no answer, cancelled) and every wrong password.
- [ ] Admin → Backup → **Back up now** to the USB drive: the phones are in the backup.

### If the phones don't work

- **A certificate warning** in Chrome: the certificate is not installed, or the name
  or address changed after it was (a new certificate): install it again.
- **"This site can't be reached":** the same Wi-Fi? Client isolation off? The laptop
  awake? Firewall (Private)? Press **Check** in Boss's phones.
- **Check says the name leads to this laptop, but the phone can't find it:** Chrome
  "Use secure DNS" and Private DNS must be off. If it still can't: turn on **QR
  codes open the address (password only)**.
- **Adding the phone fails:** turn on **Ask for a discoverable passkey** and try
  again; or add it once with mobile data on.
- **"This phone is not added" after changing the name:** passkeys belong to a name:
  remove the phone and add it again.
- **No phone at hand:** **Type the password here instead** always works.

## 7. The Boss OK app on the boss's phones (instead of the web page)

The boss approves in our own app, **Boss OK**: no certificate on the phone, no name on
the router (`PHONE_APP_PLAN.md`). Part 6's web page stays as a fallback until this has
passed at the shop. Each phone needs **Android 11 or newer**, a screen lock and a
fingerprint. The zip brings `dist\boss-ok-<version>.apk` and adb for Windows in
`tools\platform-tools\`.

### Router and laptop

- [ ] As in part 6: the same **main Wi-Fi** (no guest network), **client isolation
  off**, the laptop's network **Private**, **Sleep: Never**, and the firewall rule for
  port 8443. A fixed address for the laptop is **nice to have, not required**: Boss
  OK finds the laptop on the Wi-Fi by itself and checks it is the same laptop.
- [ ] The pawn shop app open on the laptop.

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

### Each phone: set Boss OK up

- [ ] On the laptop: Admin → Boss's phones → **Add a phone** (the first phone: the boss
  password once; after that the boss's OK, or **Type the password here instead**).
- [ ] On the phone: open **Boss OK**, check its name, **Scan the QR code**, allow the
  camera once, point it at the laptop's QR code, then the fingerprint. It says
  **"Added: …"**; the laptop's list shows the phone as **Boss OK app**.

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

- [ ] Press **Lock**, open **Admin**: within a few seconds Boss OK shows "The PC asks
  for your OK · Open Admin" → **Approve** → fingerprint: Admin opens. The Boss
  screen's banner goes.
- [ ] **Use password**, **Refuse**, one left to run out (60 seconds), and **Stop
  asking** on the PC: each is right in Boss OK and on the PC.
- [ ] With **mobile data on** (the shop Wi-Fi has no internet): still works.
- [ ] **Recent OKs** in Boss OK, and Admin → Change log → **Boss's OKs only**: the same.
- [ ] **The laptop's address changes:** restart the router (or give the laptop another
  address): Boss OK says "Looking for the shop's laptop…", then "Connected" by itself.
- [ ] **The buzz** (if on): the phone's screen off for 10 minutes; then Lock and open
  Admin on the PC: the phone buzzes; tap it → Approve.
- [ ] **Remove** a phone in Admin (with another phone still added): Boss OK on it says
  "This phone was removed on the PC".
- [ ] Admin → Backup → **Back up now**.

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

## If something goes wrong

- `'py' is not recognized`: run the Python installer again → **Modify**, and
  make sure Python is added to PATH.
- The antivirus removed `PawnShop.exe`: add `C:\PawnShop` to its exceptions,
  then type the PyInstaller and `xcopy` lines again.
- The app does not open: look in `%LOCALAPPDATA%\PawnShop\pawnshop.log`.
