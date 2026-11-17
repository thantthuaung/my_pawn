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

## If something goes wrong

- `'py' is not recognized`: run the Python installer again → **Modify**, and
  make sure Python is added to PATH.
- The antivirus removed `PawnShop.exe`: add `C:\PawnShop` to its exceptions,
  then type the PyInstaller and `xcopy` lines again.
- The app does not open: look in `%LOCALAPPDATA%\PawnShop\pawnshop.log`.
