# Pawn Shop Counter App

A desktop app for the pawn shop counter: find a loan from the paper receipt,
collect the money (redeem, renew or partial payment), send receipts to the boss
to write on, type in the day's loans at night, see the day's reports, follow
up lost receipts, and fix records in Admin. It runs on the shop's Windows PC;
it is developed on a Mac.

- What it must do, and the shop's rules: [PAWN_SHOP_SPEC.md](PAWN_SHOP_SPEC.md)
- The approved look: [design/](design/README.md)
- Made by Thant Thu Aung (Teddy). © 2026 Thant Thu Aung. All rights reserved:
  proprietary, see [LICENSE](LICENSE) and [About and licence](#about-and-licence).

**Contents**

1. [The screens](#the-screens)
2. [Set up for development (Mac or Windows)](#set-up-for-development-mac-or-windows)
3. [Run the app](#run-the-app)
4. [Run the tests](#run-the-tests)
5. [The code on GitHub](#the-code-on-github)
6. [Build the Windows app on the shop PC](#build-the-windows-app-on-the-shop-pc)
7. [The password](#the-password)
8. [Backups and restore](#backups-and-restore)
9. [The first day: old loans stay on paper](#the-first-day-old-loans-stay-on-paper)
    - [Item numbers and item types](#item-numbers-and-item-types)
    - [Counting the money while serving the next customer](#counting-the-money-while-serving-the-next-customer)
    - [Special rate](#special-rate)
    - [The Customer screen](#the-customer-screen)
10. [Lost receipts](#lost-receipts)
11. [Reports and Excel](#reports-and-excel)
    - [History](#history)
    - [History's table: every loan and payment](#historys-table-every-loan-and-payment)
12. [Where the data lives](#where-the-data-lives)
13. [Sample data](#sample-data)
14. [About and licence](#about-and-licence)
15. [Fonts](#fonts)
16. [Troubleshooting](#troubleshooting)

## The screens

| Tab | Password | What it is for |
|---|---|---|
| **Customer screen** | no | A separate window for customers, from the header button: the names and amounts still being counted. Nothing else. |
| **Counter** | no | Find the loan by the first line of the receipt (or by its date alone, to see every loan from that day), pick the customer, collect or send it to be counted. The receipts waiting for the boss and the money to count are at the top. |
| **Night entry** | yes | Type in the day's receipts, then save them all at once. The app gives each item its number and fills in the date; the boss changes the date (with the password) for late receipts. |
| **Reports** | for some figures | One day: the Counter report (payments), the Entry report (new loans), the loans near or past their 1-year date, Export to Excel. Anyone can open it; the interest and some counts show only after the password. |
| **Admin** | yes | Edit a loan, forfeit items, rates, go-live date, item numbers, password, the boss's phones, backup and restore, large amounts, shop name, screens, change log. |
| **History** | yes | A diary of everything that happened on a day, a table of every loan and payment, each loan's whole history, Export to Excel. Read-only. |
| **Lost receipts** | no (some steps ask for it) | Find the loan of a customer who lost the receipt, and a case for the ones the shop wants to follow. Its count shows who is due back today. |
| **Boss screen** | no | A separate window for the boss's second monitor: the receipts to write, in large text. |

When the app starts, the **Axora intro** plays first (about 8 seconds):
particles gather, the crystal A turns in, AXORA appears, then the logo blurs away
and the Counter is there, with no fade. **A click or any key skips straight to the Counter** (Ctrl,
Shift or Alt on their own don't, so Alt+Tab to another program leaves it be). The
app opens its database while the intro plays, so the intro never makes it slower;
if the database is still being upgraded (a new version, the first time), the
logo waits until it is ready, then the ending plays. On a PC too slow to keep 30
frames a second, the intro makes its blur simpler rather than stutter.

The Boss screen opens full screen on a second monitor if one is connected.
Otherwise press **Boss screen** at the top right (on a screen less than 1500
pixels wide it shows only its monitor icon, to leave room for the six tabs). **F11** switches it between
full screen and a window. The ⓘ button at the far right opens **About**.

On the Counter, **Hide** folds the receipts for the boss into one slim bar in
the top row, next to the date ("3 receipts for the boss · Show"); clicking the
bar opens them again. A short window (less than about 970 pixels tall, e.g. on
a 1366×768 screen) starts with the bar, so the search, the customer cards and
Total to collect fit without scrolling.

### Screen size

The app opens maximized and needs 1366×690 inside its window: a 1366×768
screen at 100% display scaling, less the taskbar (40 pixels, 48 on Windows 11)
and the window's title bar.

A screen with less room, such as the shop's 15.6-inch laptop at 1920×1080 and 150%
(1280×720 of room), draws the main window smaller by itself, at the largest
size that fits (93% on that laptop), so nothing is cut off and Windows can
stay at 150% for other programs. Text stays sharp: Qt draws it at that size.
The Boss screen and the Customer screen keep their size on their own monitors.
**Admin → Screens → App size** picks Fit to screen (the default), 100%, 90% or
80%; a change applies the next time the app starts. The log next to the
database says what the app measured each time it starts (`App size: …`).

### Keyboard

Everything can be done without the mouse:

- **Tab** and **Shift+Tab** move between boxes and buttons, in the order they
  are on screen. **Enter** or **Space** presses the button that has the focus
  (it has a light blue ring).
- **Enter** in the Counter's amount box searches (in the date box, with no
  amount yet, it moves on to the amount); in Night entry it adds the loan.
- Where only one choice can be picked (Redeem | Renew | Partial payment, the
  months to renew, the Admin menu, the Reports filters), Tab stops once and
  the **arrow keys** move between the choices.
- In a table (History, Night entry's list), Tab stops once and the **Up/Down**
  arrows choose a row (it turns light blue): **Enter** opens a History row, and
  **Left/Right** choose between the loans of a Night entry save. In Night
  entry's list, **F2** edits the chosen line, and **Delete** removes the last
  line, like its ×. Enter does nothing there, so it can't change the list by
  mistake.
- **Ctrl+1** Counter, **Ctrl+2** Night entry, **Ctrl+3** Reports,
  **Ctrl+4** Admin, **Ctrl+5** History, **Ctrl+6** Lost receipts (Cmd instead
  of Ctrl on the Mac).
- In a date box: **Up/Down** change the day, **Alt+Down** or **F4** opens the
  calendar, where the arrow keys, Page Up/Down and Enter work and Esc closes it.

## Set up for development (Mac or Windows)

Python **3.12** is needed. The virtual environment folder is called `venv`
(no dot in front, see [Mac: Qt cannot start](#mac-qt-cannot-start)).

Mac (Terminal, in this folder):

```
python3.12 -m venv venv
venv/bin/python -m pip install -r requirements.txt
```

Windows (Command Prompt, in this folder):

```
py -3.12 -m venv venv
venv\Scripts\python -m pip install -r requirements.txt
```

## Run the app

With the sample data (safe to try anything; make it first, see
[Sample data](#sample-data)):

- Mac: `venv/bin/python -m pawnshop.app --sample`
- Windows: `venv\Scripts\python -m pawnshop.app --sample`

With the real database: the same command without `--sample`.

## Run the tests

- Mac: `venv/bin/python -m pytest`
- Windows: `venv\Scripts\python -m pytest`

The screen tests draw the windows off screen, so no window opens. The tests
never touch the real data: see [Where the data lives](#where-the-data-lives).

How fast the lists are is not part of the tests (a slower PC must never stop a
build). To see it, time every list with a busy day's numbers (300 events,
receipts, loans or changes each); it takes about a minute and prints each list's
time, marking any over 1 second as SLOW. Its last line is the start-up intro: how
many frames a second it paints at its busiest moment, SLOW under 30:

- Mac: `venv/bin/python scripts/time_lists.py`
- Windows: `venv\Scripts\python scripts\time_lists.py`

It works in a temporary folder and never touches the shop's data.

The deliberate-break checks show that the tests would catch a mistake: each set in
`scripts/break_checks/` makes small breaks, one at a time, in a copy of the project and
says whether its tests caught each one (`--list` names the sets). They take a while
(the Burmese words' set about half an hour):

- Mac: `venv/bin/python scripts/break_checks/run.py burmese_2026_12_11`
- Windows: `venv\Scripts\python scripts\break_checks\run.py burmese_2026_12_11`

They also work in a temporary folder and never touch the project folder or the shop's data.

## The code on GitHub

The code is backed up in a private repository,
<https://github.com/thantthuaung/my_pawn> (branch `main`). Only committed files
go there: `.gitignore` keeps out `venv`, databases, backups, logs, Excel files
and screenshots, so no shop data is ever sent. The shop PC doesn't use GitHub;
it still gets the zip (step 2 below).

To send new commits, in Terminal in this folder:

```
git push
```

Then open the GitHub page: the newest commit is at the top. Never add
`--force`, which can delete history on GitHub.

If it asks for a login, the username is `thantthuaung` and the password is a
**token**, not your GitHub password. To make one: GitHub → your picture →
**Settings** → **Developer settings** → **Personal access tokens** →
**Fine-grained tokens** → **Generate new token**. Repository access: **Only
select repositories** → `my_pawn`. Permissions: **Contents** → **Read and
write**. Generate, copy it, and paste it as the password. The Mac's Keychain
remembers it.

## Build the Windows app on the shop PC

The Windows app (`PawnShop.exe`) must be built **on Windows**; it can't be
built on the Mac. This takes about 20 minutes the first time. You need the
shop PC, an internet connection for step 1 and 4, and a USB stick. The short
version, to tick off at the PC: [WINDOWS_CHECKLIST.md](WINDOWS_CHECKLIST.md).

### 1. Install Python 3.12

1. Open <https://www.python.org/downloads/windows/> and download the newest
   **Python 3.12** "Windows installer (64-bit)" (3.12.x, not 3.13 or newer).
2. Run it. On the first screen tick **"Add python.exe to PATH"**, then click
   **Install Now**. Keep the other options as they are (they install the `py`
   launcher, which the steps below use).
3. Check it: open **Command Prompt** (Start menu, type `cmd`, Enter) and type

   ```
   py -3.12 --version
   ```

   It should say `Python 3.12.something`.

### 2. Get the project onto the PC

On the Mac, commit your work first, then make a zip of the committed files
(it leaves out `venv`, databases and screenshots, which must not be copied):

```
git archive --format=zip --prefix=shwe-tha-min/ -o ~/Downloads/shwe-tha-min.zip HEAD
```

Copy `shwe-tha-min.zip` from Downloads to a USB stick, plug it into the shop PC, and:

1. Make the folder `C:\PawnShop` (File Explorer → This PC → Local Disk (C:) →
   New folder).
2. Copy the zip there, right-click it → **Extract All…** → Extract to
   `C:\PawnShop`. You now have `C:\PawnShop\shwe-tha-min\` with `README.md`
   and `pawnshop.spec` inside.

Do not put the project on the Desktop or in Documents: on many PCs those are
synced by OneDrive, which causes the same kind of trouble iCloud caused on the
Mac.

### 3. Open Command Prompt in the project folder

In File Explorer, open `C:\PawnShop\shwe-tha-min`, click the address bar,
type `cmd` and press Enter. A Command Prompt opens in that folder. All the
commands below are typed there.

### 4. Install what the app needs

```
py -3.12 -m venv venv
venv\Scripts\python -m pip install -r requirements-build.txt
```

`requirements-build.txt` is the app's own list plus PyInstaller, the tool that
builds the `.exe`, at the exact versions used on the Mac. The app's own list is Qt,
openpyxl (Excel), pytest (the tests), cryptography (the boss's phones) and segno (their
QR code). Since 18 Nov 2026 it is shorter: the phone web page's packages (webauthn and
its own needs) are gone. A `venv` folder from an older zip still has them: delete the
folder and make it again with the two lines above.

### 5. Run the tests

```
venv\Scripts\python -m pytest
```

The last line must say `passed` with no `failed`. If anything fails, stop and
send the output to whoever looks after the app.

### 6. Build

```
venv\Scripts\python -m PyInstaller pawnshop.spec --noconfirm
```

It takes a minute or two and ends with `Build complete!`.

### 7. Where the finished app is

```
C:\PawnShop\shwe-tha-min\dist\PawnShop\
    PawnShop.exe
    _internal\        (everything the app needs; keep it next to PawnShop.exe)
```

Copy the `dist\PawnShop` folder into `C:\PawnShop` and rename the copy to
`App`, so you have `C:\PawnShop\App\PawnShop.exe` with `_internal` beside it.
The shop uses this copy, so the project folder can be rebuilt later without
disturbing it.

Make a Desktop shortcut: right-click `C:\PawnShop\App\PawnShop.exe` → **Send
to** → **Desktop (create shortcut)** (on Windows 11, click **Show more
options** first), then rename the shortcut to "Pawn Shop".

### 8. First start

1. Double-click the shortcut. The first time, Windows may show **"Windows
   protected your PC"** because the app is not signed by a company: click
   **More info** → **Run anyway**. It does not ask again.
2. After the intro (click to skip it), the app opens on Admin and asks the owner to **set the password**.
3. In **Admin → Go-live date**, save today's date, and in **Admin → Item
   numbers**, save the next number after the paper book's last one (see
   [The first day](#the-first-day-old-loans-stay-on-paper)).
4. In **Admin → Backup**, plug in the backup USB drive and press **Back up
   now**; the first time it asks which folder to use.
5. With the second monitor connected, check that the Boss screen opens on it.

The shop's records are not in `C:\PawnShop` at all: they are in
`%LOCALAPPDATA%\PawnShop\` (Admin → Backup shows the full path). Rebuilding or
replacing the app never touches them.

### 9. Check on the shop PC

These can only be checked on Windows, so try them once after the first build:

- The start-up intro moves smoothly, and a click skips it.
- Burmese names show correctly, in the app's own Noto Sans Myanmar (whatever
  Burmese fonts the PC has: Zawgyi-One and older ones too).
- The Boss screen opens full screen on the second monitor, and F11 works.
- The window opens maximized and fits the screen, with the taskbar showing.
  On the Counter, the search, the customer cards and **Collect** are all in
  view. On a small screen at 125% or 150%, the app draws itself smaller to fit
  (Admin → Screens → App size, "Now 93%").
- Export to Excel, then **Open it**: the file opens in Excel.
- Right-click `PawnShop.exe` → Properties → Details: Pawn Shop Counter, 1.0,
  Thant Thu Aung (Teddy), © 2026 Thant Thu Aung.
- Back up now to the USB drive, then look at the file on the drive.
- Close the app: `%LOCALAPPDATA%\PawnShop\backups\` gets a new automatic backup.

### Updating the app later

1. Make a new zip on the Mac (step 2) and extract it on the PC to a new folder,
   e.g. `C:\PawnShop\shwe-tha-min-2`.
2. Repeat steps 3 to 6 in that folder.
3. Close the app, then replace `C:\PawnShop\App` with the new `dist\PawnShop`
   folder (delete the old `App` folder's contents, copy the new ones in).

The database, backups and password stay as they are. If a new version changes
the database, it upgrades it the first time it opens; make a **Back up now**
before updating, just in case.

## The password

Night entry, Admin and History share **one password**. Reports opens without
it, but shows some figures only after it. The Counter, Lost receipts and the
Boss screen need none; in Lost receipts, redeeming without the receipt and
closing as not found ask for the same password there and then, and so do the
Counter's Special rate switch and a payment past the 1-year date.

- The first time the app opens, it asks the owner to set the password (at
  least 4 letters or numbers).
- A tab locks again when you leave it or press **Lock** at the top right.
- Change it in **Admin → Password**. The change log notes every change, never
  the password itself.
- The sample database's password is **1234**.
- **Once the boss adds a phone** (below), every place that asks for the password
  asks his phone instead, so staff never see it typed. The password on the PC is
  still there, behind **Type the password here instead**.

### Forgotten password

There is no reset button in the app on purpose. On the shop PC, open Command
Prompt in the project folder (step 3 above) and run:

```
venv\Scripts\python scripts\reset_password.py
```

It shows which database it will change, asks for the new password twice
(nothing shows while you type), and writes "Password reset" in Admin → Change
log. The app can stay open. On the Mac: `venv/bin/python scripts/reset_password.py`.
Add `--sample` to reset the sample database's password instead.

## Backups and restore

**Automatic:** the app copies the database every time Night entry is saved
and every time the app closes, into the `backups` folder next to the database.
The newest 30 are kept; older ones are deleted. **Admin → Backup** shows when
the last one was made.

**Back up now** (Admin → Backup) copies the database to a folder you choose,
for example a USB drive, as `pawnshop_YYYY-MM-DD_HHMM.db`. The first time, it
asks for the folder; **Change folder** picks another. Do this regularly and
keep the USB drive away from the shop PC, so a fire or theft can't take both.

**Restore from a backup** (Admin → Backup → Choose backup file…):

1. Pick the backup file (a `.db` file from the USB drive or the `backups`
   folder).
2. The app checks it and says how many loans it has and when it was last
   changed. Press **Yes, restore** only if that is the one you want.
3. The current records are first copied to the `backups` folder as
   `pawnshop_before_restore_….db`, so a restore can be undone by restoring
   that file.

**Before an update:** when a new version of the app opens the records the
first time, it first saves a copy of them in the `backups` folder, as
`pawnshop_before_upgrade_v11_….db` (never deleted automatically). If it can't
save that copy (for example the disk is full), it changes nothing and says so.

The password and this computer's settings (backup folder, export folder) stay
as they were. Damaged files and files from a newer version of the app are
refused, and so is a backup of the sample database in the real one.

## The first day: old loans stay on paper

The shop starts fresh. Only new loans go into the app; the loans already in the
paper book stay there until they finish. On the first day, the boss saves the
**go-live date** in **Admin → Go-live date** (it goes in the change log). Then:

- On the Counter, a search with a date before it says *"This receipt is from
  before the app started on … Use the paper book."*
- Night entry won't take a receipt dated before it: *"This receipt is from
  before the app started. Keep it in the paper book."*
- Reports notes that its totals only include loans in the app.

The go-live date can't be after today, or after a loan already in the app.

The same day, the boss carries the item numbers on from the paper book in
**Admin → Item numbers**: if the book is at W-3456, the next number is 3457. See
[Item numbers and item types](#item-numbers-and-item-types).

## Item numbers and item types

Night entry gives each new item its number: the year's letter and a running
number, like **W-1234**. Staff can't type over it. All the numbers come from the
**date on the receipt**: lines for 31 December typed after midnight still get
the old year's letter. Each year has its own letter (2024 Z, 2025 B, 2026 W),
and its numbers start again at 1.

The date is the app's too: today, or yesterday before 6:00 AM, greyed and
locked. For **late receipts** (from an earlier day, typed in late) the boss
presses **Change date**, types the password and the receipts' date. The lines
added then are marked **Late**, an orange note says so with **Back to today**,
and the date goes back to today by itself when the list is saved or Night
entry locks. Each late receipt is in the change log, and the Entry report for
its date shows a Late chip.

- A very large amount (over 20,000,000 Ks at first; Admin → **Large amounts**)
  asks "Is it right?" before the line is added. The cursor starts on **No**, which
  goes back to the amount box, so an extra 0 is caught before it is written on the
  item.
- After adding a line, a highlighted box above the form says what to write on the
  item: **W-1234 · Small box**, with the customer's name and the description beside
  it. It stays until the next line is added. The newest line in tonight's list is
  highlighted too. The grey **Next number** box in the form is only the number the
  next loan will get.
- There are no gaps and no repeats, and a saved number is never used again,
  whatever happens to the loan later. Loans from before this keep their codes.
- Once a line is in tonight's list its number is fixed, because it may already
  be on the item. Only the last line can be removed (its number goes to the next
  line). To fix an earlier line, click it (or choose it and press **F2**), change
  it and press **Save line**. It keeps its number, so its date must stay in the
  same year.
- Each item has a type, chosen with the three buttons beside the number:
  **Normal** (already chosen), **Small box** or **Package**. All types share the
  same numbers. The type shows with the code everywhere: the Counter (also the
  big "Fetch the item"), the Boss screen, History and its Table, Lost receipts,
  Admin, Reports and the Excel files. The boss
  can change a loan's type in **Admin → Edit a loan**, with a reason.

**Admin → Item numbers** (all in the change log):

- **Yearly letters:** a letter belongs to one year, and can't change once a
  number has been saved with it.
- **The next number** for this year. It can't be one already used.
- Neither can change while tonight's list has lines with those numbers: save the
  list first.

**Each new year:** from 1 January, until the boss sets the year's letter, a
message says *"Set the letter for 2027 in Admin"* when the app starts and when
Night entry opens, and Night entry can't give numbers for that year (31
December's lines still can).

A restore from an older backup keeps the next number where it was, so numbers
already written on items since that backup are not given again.

## Counting the money while serving the next customer

The amounts are large and counted by hand. As soon as a loan is chosen, its item
code and type show big, so the item can be fetched straight away. Then there are
two ways to take the money:

- **Collect** works as it always did, for when the money is already counted.
- **Send to count**, next to it, saves no payment. It makes a job with its own
  number, **Count 1, 2, 3…** (restarting each day, separate from the boss's receipt
  numbers), holding the action, the customer, the item and the exact amount, and the
  Counter clears for the next customer.

The job waits in the **Money to count** strip at the top of the Counter, and the
strip only shows while something is in it. When a second staff member has counted
the money:

- **Counted ✓** saves the payment exactly as Collect would have, with the figures
  from when it was sent, and on that day even if it is after midnight. There is no
  Yes/No question. For a Renew or Partial payment, this is when the receipt goes to
  the boss: the card says which number to put it under.
- **Cancel** drops the job and saves nothing.

While it waits, the loan shows **Waiting to be counted: Count 3** and can't be paid
again. Nothing can change its figures either: the Special rate switch, Admin's Edit
a loan, forfeiting it and linking it to a lost-receipt case all wait until it is
counted or cancelled.

Only counted payments are in the totals, Reports and History. The jobs are kept in
the database, so they are still there after a restart, and closing the app with
jobs waiting asks first.

## Special rate

Some special customers get the lower rate (2.5% today) even when the amount is
2,000,000 or less.

- **Special rate** on the Counter, on the loan, asks for the boss's password every
  time, whichever way it is switched. Night entry, already behind the password, has
  the same switch for new loans.
- It applies to the payment being made now and to every payment after it, and stays
  on: renewals and partial payments keep it instead of picking the rate again.
  Switching it off picks the rate again from the current amount.
- Staff see a **Special 2.5%** chip on the loan.
- Every switch on or off is in the change log, and payments keep the rate actually
  used.
- History's table has an **All rates | Special rate** filter on the Loans list.

## Items past their 1-year date

When the loan chosen on the Counter is past its 1-year date (from the day after
the date "Forfeits after …" shows), a red warning sits at the top of the loan:
"This item is past its 1-year date (since 13 Sep 2027). Tell the boss before
taking money." The amounts show, but **Collect** and **Send to count** stay grey.

- The boss presses **Boss allows this payment** and types the password. The
  warning turns orange and the buttons work, for this loan and this one payment.
  Choosing a loan again, Next customer, or the payment saved or sent to count
  ends it: the next payment asks again.
- Each OK is in the change log ("Payment past the 1-year date") and in History
  ("Boss allowed a payment past the 1-year date (since …)").
- Loans already marked Forfeited stay as they were: nothing to collect.
- The database refuses such a payment too unless it carries the boss's OK for
  that loan, and each OK is used by one payment only (a payment sent to be
  counted takes it along).

## Add money on the same item

A customer who pawned a valuable item for a small amount can take more money on
the same item later. On the Counter, choose the loan, then **Add money**:

1. Type **how much more**.
2. Ask the customer and choose **Pay interest now** or **Pay later** (nothing
   is chosen at first):
   - **Pay interest now**: they pay the interest owed so far (the usual rules
     and rounding). The new line is today's date and the new amount.
   - **Pay later**: nothing now. The new line keeps the last line's date, and
     the whole new amount counts from that date.

   Example: 1,000,000 from 1 Oct, 500,000 more on 20 Oct: pay now 30,000 and the
   new line is `20 Oct 2026 · 1,500,000`; or pay later and it is
   `1 Oct 2026 · 1,500,000`.
3. Save. **You don't hand out the money.** The receipt goes in the boss's tray;
   **the boss gives the customer the 500,000 Ks when he writes the new line.**
   Given back asks whether the paper ends with the new line and the customer got
   the money.

The rate is picked again from the new amount (unless the loan has the special
rate). It can't be done while the loan is paid ahead, while the receipt is with
the boss, or (without the boss's OK) past the 1-year date; a very large new
amount is asked about first. There is no Send to count for it.

Until the line is given back, the boss can press **🔒 Cancel** on its card in
the list at the top and type the password: it is removed as if it never
happened, and the loan is as before. If interest was paid, the card says to
give it back. The change log keeps a line saying it was cancelled.

## The Customer screen

A separate read-only window for customers, opened with the **Customer screen**
button in the header (the two people icon, next to the Boss screen's). Press it
again to close the window. F11 toggles full screen and Esc leaves it.

While money is being counted it says *"Please wait while we count your money"*,
then each waiting customer's **full name and amount**, oldest first, in text big
enough to read from a few metres away. It shows **nothing else, ever**: no item
codes, ID numbers, addresses or payment types. A counted or cancelled line simply
disappears. If there are more lines than fit, it shows the oldest and "+ 3 more".
When nothing is waiting it shows only the shop name (Admin → Shop name).

If it was open when the app closed, it opens again on start.

To change its words, for example to Burmese, edit the `CUSTOMER_` lines in
`pawnshop/ui/strings.py`.

**Which screen it goes on:** Admin → Screens.

| Screens connected | Boss screen | Customer screen |
|---|---|---|
| 3 or more | full screen on the second | full screen on the third |
| 2 | full screen on the second | a normal window |
| 1 | a normal window | a normal window |

In Admin → Screens the boss can pick differently. The main screen stays with the
Counter. Picking the screen the other window is on swaps them, and an open window
moves at once. This computer remembers it, and a restore keeps it. The same
section has the App size (see "Screen size").

## Lost receipts

A customer who lost the receipt can't be served at the Counter. The **Lost
receipts** tab (no password) helps find their loan; the shop checks the proof
on paper itself. The full rules are in PAWN_SHOP_SPEC.md, section 3.10.

1. **Find a loan without the receipt** (the tab opens on it): type whatever the
   customer says: name, address, **What item is it?** ("gold chain"), the
   original date and amount, the renew date and new amount. Every loan that
   matches shows, with ticks for what matches, most matches first. Finding a
   loan changes nothing: without a case, nothing is blocked.
2. **Start a case** only when the shop wants to follow it: on the loan's card,
   or **Start a case without a loan**. Add a phone number if they have one;
   "Come back on" is a week from today. Cases are numbered LR-1, LR-2, … and
   the numbers never start again.
3. As soon as a case has its loan, **the Counter blocks its receipt**: if
   anyone brings it in, a red box says it was reported lost and no money can
   be collected for it.
4. **Each visit**: write what happened and the next come-back day. The tab's
   count shows the customers due back today (or overdue). **Edit** corrects
   the name, address, phone, item, what they remember or the come-back date;
   each change is in the case's history.
5. **Redeem without receipt** (password): once the shop has checked the proof
   on paper, tick **Proof checked on paper**, add a note if you like, and type
   the password. It is the normal redeem: the loan is done and the case closed.
   Keep the proof papers with the paper book, marked with the case number. If
   the customer wants to keep the gold pawned, make a new pawn with today's
   date and a new receipt at Night entry. If the old receipt turns up later,
   the Counter says it is no longer valid.

**Receipt found** (staff) closes a case and frees the Counter. **Close as not
found** (password) closes a case that has no loan. Every step is in History.

Cases from before 16 Nov 2026 recorded the proof in the app (ID card and the
village head's letter). They keep it, read-only. Their ID numbers show partly
hidden on the Counter and in this tab (12/KaMaYa(N)••••56), in full in History
(behind the password), and never in an Excel file.

Admin's old "Lost receipt" mark is gone: when the app is updated, each loan
marked that way becomes a closed case ("Marked lost in Admin") with its note.

## Reports and Excel

Reports shows today's figures; **Change date** shows another day. Anyone can
open it. Some figures are hidden, with dots and an eye: interest collected and
loan money returned, and each payment's interest, rounding and loan paid (Counter
report; everyone sees the payments with their totals), and the number of new
loans, the item types and the special rate (Entry report). An eye asks for the boss's
password; then everything shows until you leave Reports, press **Lock**, or 5
minutes pass. **Export to Excel** asks for the password too. From top to bottom:

- **Counter report:** interest collected, loan money returned, total collected,
  **money given out** (Add money) and the **Net cash** (total collected − money
  given out, for the cash drawer: everyone sees it), and every payment, with
  filters, a Given out column and a totals row.
- **Entry report:** the loans with that pawn date: how many, the money lent, how
  many of each item type and with the special rate, and a table sorted by item
  number, with filters by item type and a totals row. A receipt typed in late
  has "Late" under its item number, on screen and in Excel.
- **Forfeits:** the two forfeit lists.

The totals only count loans in the app, not the paper book. The two forfeit lists always
count from today. An item can be forfeited from the **day after** its 1-year
date: a loan whose 1-year date is 10 Nov 2027 is in "Forfeit in the next 30
days" until then, and in "Past the 1-year date" from 11 Nov 2027. **Export to Excel** asks where to save
(the Documents folder at first, then the folder used last time) and writes one
file. Each report sheet prints on one page width, and All loans has filters on
its heading row.

Amounts and dates are real numbers and dates in Excel, so they can be added up
and sorted. No Excel file ever contains an ID card number, and every sheet ends
with the app's credit line. If saving fails because the file is open in Excel, close it and
export again. The file's sheets are **Counter report**, **Entry report**,
**Forfeits**, and **All loans**. A file from the sample database is named
`pawnshop_SAMPLE_report_…` and says SAMPLE DATA at the top.

### History

History is a diary: pick a day (**Change date**; today at first) and it lists
everything that happened, in time order with the time:

- **Redeem, Renew, Partial payment**: the customer, item code and first line
  of the receipt, the months, the exact interest, what was collected and the
  rounding, the loan money paid, the total, the new date or amount, and the
  number of the receipt sent to the boss.
- **Given back**: the receipt the boss wrote, and the line on it.
- **Night entry**: each save, with how many loans and the money lent. Each
  loan's name is a link to its history.
- **Forfeit**, and **Admin changes** with what changed and the reason.
- **Lost receipt**: each step of a case (opened, loan linked, visit, edited,
  redeemed, closed). A redeem without the receipt also says so on its
  own row, with the money.

Payments and forfeits are on the day they were collected for (as in Reports);
Night entry saves, receipts given back and Admin changes on the day they were
done. **Search** finds a name or item code on that day, and the buttons show
one type. Click a row (or choose it with the arrow keys and press Enter) to see that loan's whole history
on every day; **Back** returns to the day.

**All days** (next to **Change date**) makes the search look across every day:
the results show the date as well as the time, newest first (up to the newest
200). **One day**, or picking a date, goes back to a single day. Export to
Excel then writes everything the search found.

**Export to Excel** writes the whole day (whatever the search and buttons
show) to `pawnshop_history_<date>.xlsx`, one row per event, with one row for
each loan of a Night entry save.

Nothing in History can be changed or deleted. Names, addresses, item codes and
first lines are shown **as they were at the time**: every payment, forfeit and
new loan keeps a copy of them, so a later Admin edit does not change the past.
(Records from before this was added got their copy from the change log when
the app was updated.)

### History's table: every loan and payment

**Diary | Table**, next to the History title, switches between the diary above
and a table of all the records:

- **Loans | Payments**: every loan, or every pawn, redeem, renew, partial
  payment and forfeit (payments show names and codes as they were then).
- **From** and **To** dates (a loan's pawn date, a payment's day; **Clear
  dates** empties them), the **Status** of loans or the **Type** of payments (each
  button shows how many), **All rates | Special rate** for loans, and a **Name or
  item code** search.
- Click a column heading to sort by it; click it again to turn the order round.
  Item codes sort by the loan's pawn year, then the number, so W-2 comes before
  W-10, and any code not in that form comes after them, in text order.
  The arrow in the heading shows the order. Double-click a row (or press Enter)
  to see that loan's whole history; **Back to the table** returns.
- **Export to Excel** writes exactly what the table shows, filtered and in the
  same order, to `pawnshop_loans_<date>.xlsx` or `pawnshop_payments_<date>.xlsx`,
  with a line saying what it was filtered by. One Excel sheet holds about a
  million rows: if the table shows more than 1,000,000, it asks for a shorter
  date range instead. A long export shows its progress and can be cancelled.

The diary stays quick on a busy day too: a day with 300 events shows in about a
tenth of a second, as does every other list in the app (long lists of cards,
like the receipts for the boss, show 30 at once and the next 30 as you scroll).

The table stays quick however many records there are: it reads 200 rows at a time and
the next 200 as you scroll, and the database sorts and filters using indexes
made for each column. Tried with 2 million loans and 3.6 million payments on the
Mac: a page took under half a second in every order and filter, most of them a
few hundredths; a name search took up to about a second there (one reading of
the name index), and takes much less in a normal shop. The first start after updating builds these
indexes once (well under a second for a normal shop).

## Where the data lives

- Windows: `%LOCALAPPDATA%\PawnShop\` (e.g. `C:\Users\Shop\AppData\Local\PawnShop\`)
- Mac: `~/Library/Application Support/PawnShop/`

| File | What it is |
|---|---|
| `pawnshop.db` | the shop's records: every loan, payment, receipt line and change |
| `pawnshop_sample.db` | the sample database, for trying things |
| `pawnshop.log` | errors, for whoever looks after the app (`pawnshop_sample.log` for the sample) |
| `pawnshop_night_draft.json` | Night entry's list while it is not saved yet (see below) |
| `backups\` | the automatic backups, and the copies made before a restore |

Night entry rewrites `pawnshop_night_draft.json` every time a loan is added or
removed. If the app closes, crashes or loses power before **Save**, the list
comes back the next time it opens. The file is deleted when the list is saved.

### Keeping tests and experiments away from the real data

Setting `PAWNSHOP_DATA_DIR` makes the app and the scripts use another folder
instead. The tests always set it to a temporary folder. On top of that, a guard
(`tests/guard.py`) makes a test fail at once, before anything happens, if
anything would write, create, move or delete a file in the real data folder, or
open a database there. It sees every way Python does this (plain files, Excel
files, the log, copies, backups, temporary files, database links such as
`file:///C:/Users/...` on Windows), on Windows and the Mac.
`tests/test_paths.py` tries each way. The real data folder is the app's own
folder and also the folder `PAWNSHOP_DATA_DIR` named before the tests started
(the shop laptop's `D:\PawnShop\Data`), in the test run and in the processes the
tests start.

To try something by hand without touching any real data:

- Mac: `PAWNSHOP_DATA_DIR=/tmp/pawnshop-try venv/bin/python -m pawnshop.app --sample`
- Windows: `set PAWNSHOP_DATA_DIR=C:\Temp\pawnshop-try` then the usual command,
  in the same Command Prompt.

When it is set, the log says so. Never set it on the shop PC for normal use.
(Changing `HOME` does **not** do this on the Mac: Qt finds Application Support
without looking at `HOME`.)

## Sample data

This creates a separate sample database of test loans (password 1234), made for
showing the app (**DEMO.md**, the 15-minute order). It never touches the real
database, and running it again replaces the old sample. Its customers have Burmese
names and addresses. There are loans past and near their 1-year date, two redeemed
today, three receipts waiting for the boss (one an Add money, where he gives the
money), and one lost-receipt case due back today. There are no phones, and the change
log is empty. The loans the demo uses were all pawned on the same day last month, each
with its own amount; the script prints that date and the amounts. Make it again on
the morning of a demo, so that "today" in it is right; then add the boss's phone
again in Admin (Boss OK → About this phone → **Set this phone up again** first).

- Mac: `venv/bin/python scripts/seed_sample_data.py`
- Windows: `venv\Scripts\python scripts\seed_sample_data.py`

On the shop PC, the built app can open it too: make a second shortcut to
`PawnShop.exe` and add ` --sample` after the target in its Properties. It shows
SAMPLE DATA at the top, and About says it is licensed to "Sample Pawn Shop".

## About and licence

The app was made by **Thant Thu Aung (Teddy)** and is not open source:
[LICENSE](LICENSE) says that no one may copy, change or sell it without written
permission, and that the shop named in About may use it for its own business.
Parts made by others (the Inter font, Qt for Python, openpyxl, Python) keep
their own licences.

Where the authorship shows:

- **About** (the ⓘ button at the top right): the small crystal A, the app's name, version 1.0,
  "Made by Thant Thu Aung (Teddy)", "© 2026 Thant Thu Aung. All rights
  reserved." and "Licensed to:" the shop. Set the shop's name in **Admin → Shop
  name** (it is logged in the change log).
- **The start-up intro**: the Axora brand animation, drawn by the app itself
  (`pawnshop/ui/intro.py`, from the reference in `design/axora/`), with the
  version in the bottom-right corner.
- **PawnShop.exe**: right-click it → Properties → Details shows the product
  name, version, author and copyright, from `version_info.txt` (keep it the same
  as `pawnshop/about.py`; a test checks).
- **Every source file** starts with the copyright, and **every Excel sheet**
  ends with the credit line.
- **The database** keeps the author and the year (2026) in its settings.

## The boss's phones

The boss approves boss-only actions in our own Android app, **Boss OK**, on his
phone, so staff never see the password typed (spec 6.12; the plan and the risks are
in **PHONE_APP_PLAN.md**). **Until a phone is added, nothing changes:** the password
is typed on the PC, as before. Boss OK needs Android 11 or newer, a screen lock and a
fingerprint. Nothing is set on the router, and no certificate goes into the phone's
settings.

**Using it.** Once a phone is added, wherever the password was asked, the PC shows
**Use your phone**: what is asking ("Open Admin"), a 60-second countdown,
**Stop asking**, and the link **Type the password here instead** (no QR code: QR codes
are only in Admin, to set a phone up). The boss opens Boss OK and presses **Approve**,
with his fingerprint or the phone's PIN; or **Use password**, or **Refuse**. The PC
goes on by itself. "Refused" or "No answer in 60 seconds" offer **Ask again**. The Boss
screen shows "Waiting for your OK on your phone", what is asked and the time left,
until it ends; the Customer screen shows nothing of it.

- It asks for: opening Night entry, Admin and History; Night entry's Change date;
  Reports' eyes and Export; the Counter's Special rate, Boss allows this payment,
  and Cancel on an Add money card; Lost receipts' Redeem without receipt and Close
  as not found; adding and removing a phone in Admin.
- **Type the password here instead** always works (the phone link not running, no
  phone at hand). Five wrong passwords in a row, on the PC or the phone, then a
  1-minute wait. Every wrong one is in the change log.
- **Every phone lost:** open Admin with the link, then Boss's phones → **Remove** on
  each phone, the link, and the password. With none left, the password is typed on
  the PC again, as before.
- **Changing the password:** in Boss OK, **Change the boss password**. Admin →
  Password has the PC's form behind the link.
- Every request is in **Admin → Change log**: approved (on which phone, and how),
  refused, no answer, cancelled. One about a loan is in that loan's History too.
  The switch **Boss's OKs only** above the change log shows just those.

**In Boss OK** (0.2.0, with 0.2.2's cleaner look: pages at the bottom, **Items** · **Approve** · **Look up** · **More**).

- **Setting a phone up:** Admin → Boss's phones → **Add a phone**; on the phone, Boss OK
  → **Scan the QR code** → the fingerprint.
- **Items to fetch** (the first page): instead of copying item numbers into a book. The
  moment the Counter redeems an item (Collect, Counted after Send to count, or Redeem
  without receipt in Lost receipts), its number and type show at the top of the list on
  every phone. A tap shows the customer, the item, what was paid and when; **Done** strikes
  it through (**Undo** if it was a mistake), on every phone, and in the change log. Each day
  starts empty, but an item not done yet stays at the top until it is.
- **Approve:** when the PC asks, a red bar on every page and a red dot on Approve; Approve
  shows what is asked and the time left, with **Approve** (fingerprint or the phone's PIN),
  **Use password** and **Refuse**.
- **Look up:** an item number (W-21, or 21 for this year) shows the loan as the Counter does,
  with today's total to redeem. Nothing is changed.
- **More:** **Recent OKs**, **Change the boss password**, the buzz and **About this phone**.
- **The laptop's address changed?** Boss OK finds it on the Wi-Fi by itself, and
  checks it is the same laptop (by its key's fingerprint, from the QR code).
- **The buzz:** the switch **Buzz when the PC asks** (off to start, in More). On, the phone
  buzzes when the PC asks, and briefly for each item to fetch ("Item to fetch · W-21 ·
  Normal"), even with the screen off, on the shop Wi-Fi; it keeps a
  quiet notification and uses a little battery. It needs the battery setting
  "Unrestricted" (WINDOWS_CHECKLIST.md, part 6, has each phone's menus). On the lock
  screen it says only the kind of request ("Turn on the special rate"), never a name
  or amount.

**Admin → Boss's phones.**

- Whether the phone link is running, and where Boss OK reaches this laptop.
- The phones, each with **Remove** (for a lost phone: the boss approves on his other
  phone, or the password). A removed phone opens nothing any more. With the last one
  removed, the phone link stops.
- **Add a phone:** the first with the boss password once; after that, the boss
  approves on a phone he already has. Then a QR code (works once, 5 minutes), scanned
  in Boss OK.
- **This laptop on the Wi-Fi:** its address now (for information only: Boss OK finds
  the laptop by itself), and the **Port** (8443). Change the port only if another
  program needs 8443: each phone must then be added again (it asks first).

**At the shop:** **WINDOWS_CHECKLIST.md, part 6** (the Wi-Fi and the firewall,
installing Boss OK from the laptop, Auto Blocker, one Boss OK icon only, the battery
settings, the shop test).

**Backups:** the phones, the laptop's key and the port are in the database, so every
backup has them. A restore keeps this computer's phones if it has any; a new laptop
with none takes the backup's, and the phones keep working.

**The upgrade that removed the web page (18 Nov 2026).** The phone web page, its
passkeys and the shop certificate are gone. A phone that was added on the web page is
removed when this version first opens the records (each is in the change log: "it
used the web page, which is gone: add it again in Boss OK"). A copy of the records is
saved first, as before every upgrade. A phone added in Boss OK keeps working.

### Building and installing Boss OK

**Building it (Mac).** The code is in `android/` (Kotlin). It needs the Android SDK in
`~/Library/Android/sdk` and Java 17 (`brew install openjdk@17`); no Android Studio.

    venv/bin/python scripts/build_boss_app.py

It runs the app's own tests, builds it, checks it is signed with Boss OK's key, and
puts it in `dist/Boss-OK-<version>.apk`.

**What it is built with** (`android/app/build.gradle.kts`, exact versions, each at least
two weeks old when chosen): AndroidX Activity, CameraX and SwipeRefreshLayout, and ZXing
for the QR code. For its tests on the Mac only (never in the app): JUnit, org.json, and
**sqlite-jdbc 3.54.1.0** (Boss OK 0.3.0: SQLite on the Mac, to check the phone's answers on
a copy of the records the PC made). In the app since Boss OK 0.3.0: **SQLCipher for Android
4.20.0** (with AndroidX SQLite 2.7.0), the encrypted database the phone keeps its copy of the
records in.

**The PC and the phone agree (Boss OK 0.3.0).** `tests/shared/` holds the cases both must
pass: the spec's section 4 tables, 10,000 random loans with the PC's figures, and a made-up
shop's copy with the PC's own answers on it. After a change to the PC's rules or to what it
answers the phone, `tests/test_shared_cases.py` fails until the files are made again:

    venv/bin/python scripts/make_shared_cases.py

then the app's own tests (`scripts/build_boss_app.py`) must pass against the new files.

**Putting it on a phone.** First turn on the phone's Developer options (Samsung:
Settings → About phone → Software information → tap **Build number** 7 times →
your PIN). If USB debugging is greyed out on a Samsung, turn off Settings → Security
and privacy → **Auto Blocker** while installing.

- **By USB cable:** Settings → Developer options → **USB debugging** on. Plug the phone
  in, then run `venv/bin/python scripts/install_boss_app.py`. On the phone: "Allow
  USB debugging?" → tick **Always allow from this computer** → **Allow**.
- **By Wi-Fi (no cable):** the phone on the same Wi-Fi. Settings → Developer options →
  **Wireless debugging** on → Allow. Tap the words **Wireless debugging** → **Pair
  device with pairing code**. Run `venv/bin/python scripts/install_boss_app.py
  --wireless` and type the address and code the phone shows.
- If Google Play Protect asks, choose **Install anyway** (or "Don't send").
- Installing a newer version over it keeps the app's data. It goes to the phone's own
  user only, not also into Samsung's Dual Apps or Secure Folder (where it would be a
  second, empty Boss OK). A phone paired before is found on the Wi-Fi by itself: press
  Enter when asked for the pairing address. Afterwards, turn USB debugging and Wireless
  debugging off again (the app stays).
- **Or send the file** `Boss-OK-<version>.apk` in Viber or Telegram and tap it on the
  phone (no Developer options): the steps for Samsung and Xiaomi are in
  `WINDOWS_CHECKLIST.md`, part 6. From 2027 that needs Google's free student/hobbyist
  developer account; the ways above keep working.

**The signing key.** Android only installs an update signed by the same key as the
app already on the phone, so the key is kept carefully and never in the project:

- **The key:** `~/PawnShopKeys/boss-ok-signing-key.p12` on the Mac, with `README.txt`
  beside it (its SHA-256, to check a copy).
- **Its password:** made by the computer, in the Mac's **Keychain** as
  `boss-ok-signing-key` (Keychain Access → search "boss-ok" → double-click → **Show
  password**). The build reads it from there.
- **Second copies:** the key file on a USB stick and in Google Drive (it is useless
  without the password). The password on paper at home, **not** with the USB stick
  and not in the same Google account as the Drive copy.
- **On a new Mac:** copy the key into `~/PawnShopKeys/`, then put the password back
  in the Keychain: `security add-generic-password -a pawnshop -s boss-ok-signing-key -w`
  (it asks for the password).
- **If both were lost:** each phone uninstalls Boss OK, installs one signed by a new
  key (`scripts/build_boss_app.py --new-key`), and is added again in Admin. No records
  are lost.

## Fonts

The app brings its own fonts, in `pawnshop/ui/fonts/` with their licences (SIL Open
Font License 1.1, which allows them to be shipped with the app): Inter for
everything, and Noto Sans Myanmar v2.107 (Regular and Bold, the same files as the
boss's phone app, Boss OK) for Burmese, as Inter has no Burmese letters. Every
widget names only these two (`FONT_FAMILIES` in `pawnshop/app.py`), so Burmese is
never drawn with a font of the PC's own: the shop laptop has Zawgyi-One and many
older Burmese fonts, and before 28 Nov 2026 its Burmese came out much wider than
here. The log says which font draws Burmese each time the app starts ("Burmese in
Noto Sans Myanmar"), and `tests/test_ui.py` checks every screen with it.
`pawnshop.spec` copies the fonts into the Windows build.

An Excel file can't bring a font with it: the export names Pyidaungsu, a Unicode
Burmese font installed on the shop laptop, for each cell with Burmese (`export.py`).

## Troubleshooting

### "Something went wrong"

The app shows this instead of a technical error and writes the details to
`pawnshop.log` (see [Where the data lives](#where-the-data-lives)). If it
happened while collecting money, check the loan again on the Counter before
collecting a second time.

### Mac: Qt cannot start

If you see `Could not find the Qt platform plugin "cocoa"` (or "offscreen"),
macOS has marked the library files as hidden, and Qt skips hidden files.
On this Mac it kept happening to everything inside folders whose name starts
with a dot, which is why the environment is `venv`, not `.venv`. To check and fix:

```
find venv -flags +hidden | wc -l      # should be 0
chflags -R nohidden venv
```

### Mac: Tab skips buttons

macOS normally lets Tab reach only text boxes. To test keyboard use on the
Mac, turn on System Settings → Keyboard → **Keyboard navigation**. Windows
needs no setting.

### Windows: the build fails or the app does not start

- `'py' is not recognized`: Python is not installed, or the installer's
  "Add python.exe to PATH" was not ticked. Run the installer again and choose
  **Modify**.
- An antivirus program removed `PawnShop.exe`: add `C:\PawnShop` to its
  exceptions and build again.
- The app does not open at all: run `C:\PawnShop\App\PawnShop.exe` once from
  Command Prompt and look at `%LOCALAPPDATA%\PawnShop\pawnshop.log`.
