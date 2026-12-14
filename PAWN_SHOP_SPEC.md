# Pawn Shop Counter App: Build Instructions

You are helping me build a desktop app for a small pawn shop in Myanmar. This file is the full specification. Read all of it before writing any code.

## 0. How to work with me

- I am a student developer. I write code on a **Mac in VS Code**, but the app will run on a **Windows PC** in the shop. Everything must work on both.
- Build in the **phases in section 9**. After each phase: run the tests, show me the results, explain in plain English what you built and how I can try it, then **stop and wait** for me before starting the next phase.
- The business rules in section 3 come from the shop owner. **Do not change or "improve" them.** If a rule is unclear, or two rules conflict, ask me instead of guessing.
- Keep it simple: no web server, no internet, no user accounts, no cloud. One desktop program and one database file.
- Put all money calculations in one pure Python module with no Qt imports, so they can be tested on their own.

## 1. What the shop does today

1. A customer brings gold. Staff weigh it and agree on a loan amount.
2. Staff hand-write a paper receipt: item description with weight, date and amount. The customer's name and address are taken for checking but are **not** written on the receipt.
3. At night, staff type the day's loans into the system.
4. When the customer comes back with the receipt, staff look the loan up by the date and amount on the receipt, ask for the name and address to confirm, and calculate what to collect.
5. The customer can **redeem** (pay everything and take the item), **renew** (pay interest only) or make a **partial payment** (pay interest plus part of the loan).
6. **Only the boss may write on the paper receipt.** Staff never write on it.

## 2. Tech stack

- Python 3.12 (same version on Mac and Windows).
- **PySide6** (Qt Widgets) for the interface, styled with one Qt stylesheet (`theme.qss`).
- **SQLite** through the standard `sqlite3` module. One database file.
- `decimal.Decimal` for every money calculation. Never use float for money.
- `openpyxl` for Excel export.
- `pytest` for tests.
- `pathlib` for every file path. Never hard-code `/` or `\`.
- PyInstaller for the Windows `.exe`. This must be built **on Windows**, not on the Mac.

Suggested layout:

```
pawnshop/
  app.py              # entry point
  calc.py             # all business rules, pure functions, no Qt
  db.py               # connection, schema, migrations
  repo.py             # read/write loans, transactions, write jobs, audit log, lost-receipt cases
  lost.py             # lost receipts: the possible matches (3.10)
  backup.py
  export.py           # Excel
  security.py         # password hashing
  ui/
    theme.qss
    main_window.py
    counter.py
    boss_screen.py
    night_entry.py
    reports.py
    admin.py
    lost_receipts.py  # the Lost receipts tab (6.7)
    widgets.py        # money input, status chips, cards, confirm panel
tests/
  test_calc.py
  test_repo.py
scripts/
  seed_sample_data.py
requirements.txt
README.md
```

## 3. Business rules (exact)

### 3.1 Money and rates

- Currency is kyat (Ks). Show amounts with thousands separators, e.g. `455,000`.
- Monthly interest rate depends on the loan's **current amount**:
  - amount **≤ 2,000,000** → **3%** per month
  - amount **> 2,000,000** → **2.5%** per month
  - Exactly 2,000,000 is 3%.
- The two rates and the 2,000,000 threshold are settings the owner can change in Admin.
- Each loan stores the rate it was given. Changing the settings only affects new loans and new partial payments, never past transactions.
- After a partial payment, the rate is picked again from the new amount. Example: 2,400,000 at 2.5% pays off 500,000 → 1,900,000 at 3%.
- The boss can give a loan the **special rate**: the lower rate whatever the amount (3.13).

### 3.2 Counting time

Time is counted from the loan's **start date**:
- the pawn date for a new loan,
- the new date after a renewal (see 3.5),
- today after a partial payment.

Months follow the calendar.
- `add_months(start, n)` keeps the same day of the month, moved back to the last day of the month if that month is shorter.
- Always count from the start date itself, not by chaining months: 31 Jan + 1 = 28/29 Feb, 31 Jan + 2 = 31 Mar.

To work out the months owed on date `today`:
1. If `today < start` (paid ahead, see 3.7): months owed = **0**.
2. `m` = the largest whole number of months with `add_months(start, m) <= today`.
3. `leftover` = days from `add_months(start, m)` to `today`.
4. If `m == 0` (including the same day): months owed = **1**. The first month is always charged in full.
5. Otherwise, add to `m`:
   - leftover 0–1 days → **0** (free)
   - leftover 2–10 days → **0.5**
   - leftover 11 or more days → **1**

The screen shows the reason in words, e.g. "Leftover 11 or more days count as a full month."

### 3.3 Interest and rounding

- Exact interest = current amount × rate% × months.
- Collected interest is the exact interest **rounded to the nearest 500 Ks**. Take the part below 1,000:
  - under 250 → round down to the thousand
  - 250 up to under 500 → round up to 500
  - 500 up to under 750 → round down to 500
  - 750 and up → round up to the next thousand
- Only the interest is rounded. The loan amount is not.
- The screen must always show the exact interest, the rounded interest, and the difference, e.g. "Rounded up 200" or "Rounded down 150". All three are saved with the transaction.

### 3.4 Redeem

- Collect current amount + rounded interest.
- The loan becomes **Done**, with done date = today.
- Show the item code and type very large (`W-1234 · Small box`) so staff can fetch the item.
- Staff keep the receipt. Nothing is written on paper, so staff can do this alone.

### 3.5 Renew

- The customer pays interest only. The loan amount stays the same.
- The customer may renew for **all** the months owed, or for **only some whole months** (1, 2, 3…, never 1½). Offer:
  - one button for each whole month from 1 up to (months owed − anything less than a full month), and
  - an **All** option.
  - If months owed is a whole number, the last whole month is the "All" option.
  - Example: 2 months owed → buttons "1 month" and "2 months · all". 1½ months owed → "1 month" and "All 1½ months".
- **New start date:**
  - When the months paid are whole (including "All" when months owed is whole) → `add_months(old start, months paid)`. This can be later than today.
  - When the months paid include a half month ("All 1½") → **today**.
- The first-month-full rule applies again from the new date.
- The receipt now needs a new line, written by the boss (3.9).

### 3.6 Partial payment

- The customer pays the full rounded interest owed plus some of the loan (more than 0, less than the current amount; for the whole amount, use Redeem).
- New amount = current amount − amount paid off. The rate is picked again (3.1), unless the loan has the special rate (3.13).
- New start date = **today**.
- The receipt now needs a new line, written by the boss (3.9).

### 3.7 Paid ahead

A renewal can move the start date into the future. While `today < start date`:
- Interest owed is **0**. Redeem collects the loan amount only.
- Renew is disabled, with the message "Already paid until {start date}."
- Partial payment: interest 0, and the start date stays the paid-ahead date (see section 10).

From the start date on, the normal rules apply again.

### 3.8 Forfeit

- The forfeit date is **one year** after the loan's current start date: `add_months(start, 12)`. The item can be forfeited from the **day after** it (see 10.5).
- Renewals and partial payments move the start date, so they also move the forfeit date.
- Forfeiting is **never automatic**. Reports and Admin list loans close to or past their forfeit date, and the boss marks them Forfeited in Admin.

### 3.9 The paper receipt and the boss

- The first line on the receipt (original date + original amount) **never changes**. It is how a loan is found.
- After every renewal or partial payment, a new line must be added to the paper: **new start date · current amount**. Examples: `10 Nov 2026 · 455,000` after a renewal, `21 Oct 2026 · 115,000` after a partial payment.
- Staff never write on the paper. The flow is:
  1. Staff collect the money. The system saves the new date and amount **immediately** and creates a **write job**.
  2. Staff put the receipt in the boss's tray. The screen says "Put the receipt in the boss's tray: No. {n}".
  3. The write job appears in the "Receipts for the boss to write" list at the top of the Counter screen **and** on the boss's second monitor. Each job shows:
     - its number
     - customer name and item code
     - type (Renew, Partial payment or Add money)
     - the first line on the paper, to help pick the right receipt
     - the line to write, in large text
     - for Add money, the money the boss gives the customer with the line (3.14)
  4. The boss reads the screen and writes on the receipts. The boss never needs to touch the computer.
  5. When the boss gives a receipt back, staff check the paper and press **Given back**. The app asks "Does the paper now end with {line}?" (for Add money: "Does the paper now end with {line}, and did the customer get the {money} Ks?"):
     - **Yes, given back** closes the job.
     - **No, back to boss** keeps it open.
- Job numbers are stable and never renumbered. Use a running number per day; a number is never given twice in a day, not even one of an Add money the boss cancelled (3.14). Jobs from earlier days stay in the list, with their date shown, until given back.
- While a loan has an open job, it shows the status chip "Receipt with boss", and its newest receipt line shows as "Waiting for the boss to write".
- While a loan has an open job (the receipt is still with the boss):
  - **Redeem** shows the warning "This receipt is still with the boss — get it back from the tray first", then is allowed. Saving the redeem closes the loan's open jobs automatically, so they disappear from the boss's list and the Counter strip, and records why in `write_jobs.close_reason`. On the receipt check, that line shows as "Not written".
  - **Renew**, **Partial payment** and **Add money** are blocked, with the message "Receipt No. {n} is still with the boss. Press Given back first."

### 3.10 Lost receipts

A customer who lost the paper receipt can't be served at the Counter. The app helps staff **find the loan**; a **case** is kept only when the shop wants to follow the customer. Changed 16 Nov 2026: the shop checks the proof on paper itself, so the app no longer records it. The screen is in 6.7.

- **Find a loan without the receipt (staff, no password):** the tab opens on this search. Staff type what the customer says, every detail optional: name, address, **What item is it?** (e.g. "gold chain"), and what they remember: original date, original amount, renew date, new amount (after a partial payment).
- **Possible loans**, updated as staff type (once typing pauses), from every loan (active, done or forfeited). A loan matches on each detail that fits:
  - name: any word of it, except titles (U, Daw, Ko, Ma, Maung, ဦး, ဒေါ်, ကို, မောင်); address: any word of 3 letters or more, except words like Road, Street, No., လမ်း, အမှတ်
  - item: every word of 2 letters or more is in the loan's description, whatever the capitals, so "gold chain" finds "Gold chain, 2 kyattha" but not "Silver chain"
  - amount: the original amount, or the new amount equal to the current amount or a later line's amount
  - date: the original date within 31 days of the first line, or the renew date within 31 days of a later line (renewal or partial payment)
  - **Every** match is shown, most matching details first (then active loans, then the newest), each with ticks for the details that matched (✓ name, ✓ address, ✓ item, ✓ amount, ✓ date). It stays quick: every loan is read once when the search opens, and the cards are made 10 at a time as the list is scrolled (a match card is tall: about three fit on screen).
- **Finding a loan changes nothing.** Without a case, nothing is blocked: the Counter serves the loan as usual.
- **Start a case (staff, no password), only when the shop wants to follow it:** **Start a case** on a match (only an active loan that is not in another open case), or **Start a case without a loan**. The case takes the name and address typed in the search (both required), the item and what they remember, a phone (optional), and "Come back on": today + 7 days by default, can be changed, not before today. Case numbers run **LR-1, LR-2, …** and are never given twice or restarted. A case without a loan is "Looking for the loan": its possible matches show on it, with **This is the loan**.
- **While a loan is linked to an open case**, its status chip is "Receipt reported lost (LR-12)" and the Counter takes no money for it. Instead of Collect it shows a red box: "This receipt was reported lost. Reported lost on {date} by {name} (case LR-12). The case is still open, so this receipt can't be used at the counter. **Don't collect money. Keep the receipt and call the boss.**" Redeem, Renew and Partial payment are refused, by the repository too. A loan is in one open case at most.
- **Visits (staff):** each visit adds a dated note (required) and a new come-back date (today + 7 by default). A case is **due back** when it is open and its come-back date is today or earlier; the tab's badge counts them.
- **Edit (staff, while the case is open):** the name, address, phone, item, what they remember, and the come-back date (not before today, if it is changed). Each save that changes something is a step of the case, with each change before and after: "Case edited: name U Mya → U Mya Thein; come back 21 Oct 2026 → 28 Oct 2026." The "Case opened" step keeps what was said when the case was opened. A closed case can't be edited.
- **Cancel lost receipt (with the boss's OK; changed 24 Nov 2026, was "Receipt found" by staff):** the customer found the receipt after all. Only while the case is open. Staff check that the found receipt's first line matches the loan (a tick, with the line shown), say why (filled in as "Receipt found"), and the boss says OK on his phone (the password while no phone is added): the block on the Counter also protects a receipt that was stolen, not lost, and its first line matches too. The case closes as Receipt found, with the reason in its steps; the loan itself never changed, so it is exactly as before, and the Counter works normally again. History keeps both the lost report and the cancel. A case whose item was given out without the receipt can't be cancelled: it says so, and any correction is made in Admin.
- **Redeem without receipt (password, once the loan is linked):** the shop checks the proof on paper. A tick, **Proof checked on paper**, is required, and a note is optional (e.g. "Village head letter and ID card seen"). Then the normal redeem calculation (3.4) and screen. It is saved as a redeem linked to the case; the loan becomes Done and the case "Redeemed without receipt". Open receipt jobs for the boss are closed as with a normal redeem (3.9). Always a redeem: never a renewal or partial payment without the receipt. Afterwards the screen says "If the customer wants to keep the gold pawned, make a new pawn with today's date and a new receipt, and enter it at Night entry tonight." and "Keep the proof papers with the paper book, marked LR-12."
- **If the old receipt shows up later**, the Counter shows a red box instead of "Nothing to collect": "Redeemed without the receipt on {date}. Case LR-12 · Proof checked on paper. **This receipt is no longer valid. Keep it and tell the boss.**"
- **Not found (password):** closes a case that has no linked loan.
- **History:** every step (opened, loan linked, visit, edited, redeemed, closed) is its own row, of the type "Lost receipt"; the redeem's says "Redeemed without receipt; proof checked on paper. Collected 482,500 Ks. Item W-19 · Normal released. Note: …". The redeem's own row (with the money) says "Without the receipt · case LR-12".
- **Cases from before 16 Nov 2026** recorded the proof on screen: the name and number on the ID card, the village head and village, the letter's date, and the signature in the paper book. They keep it, read-only, and nothing records a new one:
  - their status is "Proof recorded · ready to redeem" until redeemed as above (with the tick); History shows the proof step, and the Counter's old-receipt box shows the proof ("Case LR-12 · ID: {name}, {ID number} · Village head letter from {village head}, {village}, dated {date} · Signed in the paper book.")
  - **ID numbers are never in an Excel export.** On screens without a password (the Counter and the Lost receipts tab) they are partly hidden: the last number keeps only its last two digits, e.g. 12/KaMaYa(N)••••56. History (behind the password) shows them in full.
- This replaces Admin's "Lost receipt" mark. Database migration 4 turns each loan marked lost into a closed case ("Marked lost in Admin") with its note and the time it was marked, and removes the two old columns. Nothing is blocked for those loans.

### 3.11 Item numbers and item types

Changed 7 Nov 2026. This replaces the old box codes that staff typed in, and the old rule that the codes of done or forfeited loans can be used again.

**Item numbers**
- An item number is a yearly letter and a running number: `W-1`, `W-2` … `W-1234`. Each year has its own letter (2024 Z, 2025 B, 2026 W; a letter belongs to one year only), and the number starts again at 1 every year.
- Night entry gives the number by itself; staff can't type over it.
- Numbers are continuous: no gaps, no repeats, and a saved number is never used again, whatever happens to the loan later.
- The letter comes from the year of the entry's **pawn date**, not today's date. Lines for 31 December typed after midnight still get the old letter.
- A number is fixed once its line is in tonight's list, because it may already be written on the item:
  - Only the **last** line can be removed (so no gap can open).
  - To fix an earlier line, edit it. It keeps its number, so its date must stay in the same year.
  - Numbers in tonight's list count as given: the next number follows them. The database counter moves on when the list is saved.
- A year with no letter can't give numbers. From 1 January, if the new year has no letter yet, a message box says "Set the letter for 2027 in Admin" when the app starts and when Night entry opens.
- Loans already in the app keep their codes, and those codes count as used: a number already on a loan is skipped.
- A restore from an older backup never takes the next number backwards: the items numbered since that backup still have their numbers on them.

**Item types**
- Each new item has a type: **Normal** (the default), **Small box** or **Package**. Loans from before this change are Normal.
- All types share one number series. The type is a label shown with the code everywhere: `W-1234 · Small box`.
- History and exports show the type as it was at the time, like the name and code.

### 3.12 Counting the money while serving the next customer

Added 7 Nov 2026. The amounts are large and counted by hand. With the paper book, the staff member writing gave the item number to a second staff member, who counted the money while the first carried on with the next customer. The app allows the same. **Collect still works as before**; this is a second way to take a payment.

- **Send to count**, next to the Collect button, saves no payment. It makes a **counting job** with its own number, "Count 1, 2, 3…": a running number per day that is never given twice in a day and is separate from the boss's receipt numbers. The job holds the action (Redeem, Renew or Partial payment), the customer, the item code and type, and the exact amount to collect. The Counter then clears for the next customer.
- It is available whenever Collect is: a Redeem while the receipt is with the boss is allowed (and warned about) as with Collect; Renew and Partial payment wait for the receipt (3.9).
- The waiting jobs show in the **Money to count** strip (6.2). Each job has two buttons:
  - **Counted ✓** saves the payment exactly as Collect would have, with the figures fixed when it was sent. It is one press, with no Yes/No question: the amount is on the card, and the staff member has just counted it. Its business day is the day it was sent, even if it is counted after midnight. A partial payment uses the rate picked when it was sent, even if the rate settings changed since.
  - **Cancel** drops the job. Nothing is saved, and the loan can be paid again at the figures of that moment. A cancelled job's number is not given again that day.
- For Renew and Partial payment, the boss's receipt job (3.9) is made when the money is counted, not when it is sent. Until then nothing changes on the receipt.
- **While a loan is waiting to be counted**, its status chip is "Waiting to be counted: Count 3" and it can't be paid again: the Counter shows that in Collect's place, and the repository refuses a payment. So that the figures can't change under the job, the repository also refuses, until the job is counted or cancelled: the Special rate switch (3.13), Admin's Edit a loan, forfeiting it, and linking it to a lost-receipt case. A loan has one waiting job at most.
- The **Customer screen** (6.10) shows the waiting lines to customers: only the name and the amount.
- Only counted payments go into totals, Reports, History and the night checks: until then there is no transaction at all.
- Waiting jobs are kept in the database, so they survive closing the app. **Closing the app with jobs still waiting asks first.** Jobs from earlier days stay in the strip, with their date, until counted or cancelled.

### 3.13 Special rate

Added 7 Nov 2026. Some special customers get the lower rate even when the amount is 2,000,000 or less.

- The boss turns it on or off with the **Special rate** switch on the Counter (6.2), which needs the password every time. Night entry, already behind the password, has the same switch for new loans (6.4).
- While it is on, the loan uses the **lower of the two rate settings** (2.5% today) whatever the amount. It applies to the payment being made now and to every payment after it: the whole of the interest owed is worked out at the new rate.
- It stays on for that loan. Renewals keep the rate, and a partial payment takes the lower rate setting of that day (3.1, 10.3) instead of picking from the new amount. Example: 1,900,000 with the special rate, paying off 500,000 → 1,400,000, still at 2.5%.
- Turning it off picks the rate again from the current amount and the settings of that day (3.1).
- As with every loan, the rate is stored on the loan: changing the rate settings later changes a special loan's rate only at its next partial payment.
- Staff see a "Special 2.5%" chip on the loan, with the loan's own rate, but can't change it.
- Every switch on or off goes in the change log, including a new loan saved at Night entry with it on; a change of the rate is its own row. Payments keep the rate actually used, as for every loan.
- Admin's Edit a loan does not have the switch. A new current amount typed there fills in the special rate, and the boss can still change the rate by hand.

### 3.14 Add money on the same item

Added 17 Nov 2026. Some customers pawn a valuable item for a small amount, then come back days later and take more money on the same item.

- On the Counter, a fourth action: **Add money**. Staff type how much more, and choose, with the customer, how the interest is handled (neither is chosen at first):
  - **Pay interest now**: the customer pays the interest owed so far on the current amount, by the normal rules and rounding (3.2, 3.3). The new line is **today's date · the new amount**, and it counts from today. Example: 1,000,000 from 1 Oct, 500,000 more on 20 Oct: the customer pays 30,000 (the first month in full), and the new line is `20 Oct 2026 · 1,500,000`.
  - **Pay later**: nothing is paid now. The new line keeps **the last line's date · the new amount**, and the whole new amount counts from that date. Example: the new line is `1 Oct 2026 · 1,500,000`.
  - Not allowed: taking the interest out of the money given, or counting the two amounts from different dates.
- The rate is picked again from the new amount and the rate settings of that day, unless the loan has the special rate (3.13), as for a partial payment (3.6).
- **Staff don't hand out the money: the boss gives it to the customer when he writes the new line.** The receipt goes to the boss's tray as after a renewal (3.9), with "Add money" on its card and the money to give.
- The search still uses the first line (the original date and amount); every calculation uses the latest line. The 1-year date follows the latest line: Pay interest now moves it to today + 1 year; Pay later leaves it.
- If the new amount is more than Admin's large amount (6.4), the Counter asks first, as Night entry does.
- Not while the loan is paid ahead (3.7): "Paid until {date}. No money can be added before then." Not while the receipt is with the boss (it waits for Given back, like a renewal), while the receipt is reported lost (3.10), or while the loan is waiting to be counted (3.12). Past the 1-year date it needs the boss's OK, for either choice (6.2).
- **Send to count** is not offered for Add money.
- **Cancel (the boss, with the password):** until the line is given back, the boss can cancel an Add money from its card in the Counter's list. It is removed completely, as if it never happened: the payment and its receipt job are gone, and the loan is as it was before. If interest was collected (Pay interest now), the card says to give it back ("Give the 30,000 Ks interest back to U Mya"), until OK. One change-log row records the cancel ("Add money cancelled: 500,000 Ks · interest 30,000 Ks given back", reason "Cancelled by the boss before writing the new line"). Not once the loan has changed since (another payment, Admin's Edit, the special rate switch). A cancelled Add money's receipt number is never given again that day, the same as Count numbers (3.12): it is kept in `cancelled_receipt_numbers`.
- Reports, History and Excel show the money given out (6.5, 6.8).

### 3.15 A payment on the wrong loan, cancelled

Added 24 Nov 2026. A customer with two receipts hands over the wrong one: staff redeem B (take the money, the item comes out), then notice she wanted A. Item B goes back in its box, B's redeem is cancelled, and A is redeemed normally.

- **What can be cancelled:** a **redeem, renewal or partial payment of today**, the loan's newest payment, while nothing else changed on the loan since. Not a redeem without the receipt (a lost-receipt case: Admin), not one taken before this version (Admin), not the next day. Add money keeps its own Cancel (3.14).
- **On the Counter**, the loan shows today's payment ("Redeemed today at 10:15 AM · 1,545,000 Ks") with **Cancel this redeem…** (renewal, partial payment). Staff say why, and **the boss says OK on his phone** (the password while no phone is added): a cancel could hide money taken or an item missing. Once cancelled, the Counter clears as for the next customer, keeping only a green box with what to do now, so the loan (active again) isn't left open, ready to be collected by mistake.
- **The loan is exactly as it was before** (Active, the same date, amount and rate, and 1-year date; each payment keeps what it changed, `undo`). A redeem's receipt jobs that it closed are open again. A renewal's or partial payment's receipt job closes if the boss hadn't written its line (the receipt goes back unchanged); if he had, he crosses the line out (the Counter's receipt shows it crossed out). The Counter then says what to do: "Give back 1,545,000 Ks, or use it for the customer's other loan. Give receipt W-21 back to the customer.", and for a redeem, "Item W-21 goes back in its box: the boss presses Put back on his phone."
- **The money:** today's Total collected goes down by the payment. **Never hidden:** Reports, History (Diary and Table) and the Excel files keep the payment, crossed out, with "Cancelled at 10:32 AM · reason", and it is in no total or count. One change-log row: "Payment cancelled (wrong loan): Redeem of 1,545,000 Ks cancelled: given back to the customer; the item goes back in its box".
- **Boss OK:** a redeem's item line turns red, "Cancelled · put it back", with **Put back** (as a cancelled count, 0.2.3); until he presses it, the closing summary counts it as not done. The closing summary and the Today page follow Reports; the phones' copies follow, and their own totals leave it out (the rules' version 2).
- The same mistake with Add money after the boss gave the money would need the money back from the customer: an Admin correction.

### 3.16 Payments taken on paper while the PC was off

Added 25 Nov 2026 (Boss OK 0.3.0, stage 6). While the PC is off (broken, stolen, being restored), staff take payments on a paper sheet, with each customer's total from Look up on the shop's backup phone: the date, the item number, Redeem, Renew (the months paid) or Partial payment (the loan paid off), and the amount collected. When the PC works again, they are entered from the sheet:

- **On the Counter:** "Enter payments taken on paper…" under the start card opens the page in place of a loan. First the **day on the sheet** (never after today), and **the boss's OK for that day** on his phone ("Enter payments taken on paper on 20 Nov 2026"; the password while no phone is added). The OK lasts while the page is open: leaving it (Back to the Counter, another tab, Lock) ends it, and **Change day** asks again.
- **Each payment:** its item number, what it was, the months or the loan paid off, and **the amount written on the sheet**. The app works it out with **that day's rules** (the interest to that day, its 1-year date: past it that day, it needs the boss's OK for the payment too, as at the Counter) and saves it only if it is **the amount written**; else: "This doesn't match W-12's total on 20 Nov. Nothing was saved. Check the item number, the type and the amount on the sheet." **The right total is never shown on the PC** (25 Nov 2026: else a wrong amount typed once would give it, and hide a real difference between the sheet and the money). Every mismatch is in the change log and History with what was typed ("Paper payment didn't match: Redeem of 20 Nov 2026 · typed 1,500,000 Ks"), never the total. **After 3 mismatches for the same item in a day, each further try needs the boss's OK**: his phone shows him the difference ("Another try at W-12's paper payment · Redeem of 20 Nov · the sheet: 1,500,000 Ks · the total that day: 1,545,000 Ks · 3 didn't match"); the PC's screen says only "Another try at W-12's paper payment (3 didn't match)". One OK, one try; logged. With no phone added, the password (the PC shows no amounts).
- **Saved on that day:** that day's Reports, closing figures and the phones' totals include it; a redeem's loan is done on that day; a renewal's or partial payment's new line is from that day. **A paper redeem adds no line to Items to fetch and no buzz** (the item was given out that day). **A paper renewal or partial payment sends no receipt to the boss** (he wrote its line by hand that day: the receipt shows it as written).
- **In date order for each loan:** never before the loan's newest saved payment: "Enter the older paper payments for W-12 first. It already has a payment saved on 21 Nov 2026, after 20 Nov 2026." The same day is in order.
- **After each one, the day's paper total**, to check against the sheet: "Paper payments for 20 Nov: 5 · total 2,345,000 Ks", with each one under it.
- **Marked "Entered later from paper"** in Reports (a "From paper" chip, and under the name "Entered later from paper · 24 Nov 2026 · 2:14 PM · the boss's OK: on Boss's Samsung (Boss OK app)"), History (on that day, "On paper" in place of the time, with the same line; on the day it was entered, the change-log rows: the boss's OK for the day, and each payment: "Entered later from paper: Redeem of 20 Nov 2026 · 1,545,000 Ks"), the History table ("Redeem · From paper") and the Excel files (a grey line under it).
- **A mistake:** a paper payment can be cancelled as in 3.15 **on the day it was entered** (it is then the loan's newest payment); the boss crosses out the line he wrote by hand.
- **A paper partial payment's new rate is from the rate settings in force on its day** (25 Nov 2026), rebuilt from the change log (each rate change keeps its old value): "The rates changed on 22 Nov 2026: this partial payment uses the rates of 20 Nov 2026 (from the change log)." If the change log doesn't say an old value, today's rates, with a warning to check the new rate on the receipt.

### 3.17 A note on a payment

Added 11 Dec 2026. In 3 · Collect, for Redeem, Renew, Partial payment and Add money, an optional **Note** box (the list's "Note (optional)", in Burmese: မှတ်ချက်(optional)): one short line, 120 letters at most, Burmese or English, saved with the payment. A payment sent to be counted keeps its note until Counted ✓ saves it. Payments taken on paper have the box too (3.16); Night entry doesn't.
- **It shows wherever the payment shows:** History (a "Note: …" line in the Diary and on the loan's page; a Note column in the Table, shown but not sorted by), Reports (a line under the name), the Excel files (Reports' payments, History's day, History's table), the receipts for the boss (one line under the first line, the whole note on hover) and the Boss screen (the whole note). **Never on the Customer screen**, nor on Boss OK.
- **Staff can't change it once saved.** Admin → Edit a loan lists the loan's payments with their notes and **Change note**, with the reason: in the change log (`payment_note`, before → after). A forfeit's note is its reason, and is not changed there.

## 4. Test cases (must pass in `tests/test_calc.py`)

Rates:

| Amount | Rate |
|---|---|
| 199,999 | 3% |
| 2,000,000 | 3% |
| 2,000,001 | 2.5% |
| 2,400,000 | 2.5% |

Months owed:

| Start | Today | Months owed |
|---|---|---|
| 1 Oct 2026 | 1 Oct 2026 | 1 |
| 1 Oct 2026 | 20 Oct 2026 | 1 |
| 1 Oct 2026 | 1 Nov 2026 | 1 |
| 1 Oct 2026 | 2 Nov 2026 | 1 |
| 1 Oct 2026 | 3 Nov 2026 | 1.5 |
| 1 Oct 2026 | 11 Nov 2026 | 1.5 |
| 1 Oct 2026 | 12 Nov 2026 | 2 |
| 10 Sep 2026 | 21 Oct 2026 | 2 |
| 31 Jan 2027 | 28 Feb 2027 | 1 |
| 31 Jan 2027 | 31 Mar 2027 | 2 |
| 10 Nov 2026 | 1 Nov 2026 | 0 (paid ahead) |

Rounding (exact → collected, difference):

| Exact | Collected | Difference |
|---|---|---|
| 27,300 | 27,500 | +200 |
| 13,650 | 13,500 | −150 |
| 6,450 | 6,500 | +50 |
| 6,150 | 6,000 | −150 |
| 15,000 | 15,000 | 0 |
| 17,062.50 | 17,000 | −62.50 |
| 1,249 | 1,000 | |
| 1,250 | 1,500 | |
| 1,749 | 1,500 | |
| 1,750 | 2,000 | |
| 0 | 0 | |

Full scenarios (today = 21 Oct 2026 unless stated):

1. **Redeem:** loan 455,000, start 10 Sep 2026 → 2 months, 3%, exact 27,300, interest 27,500, **total 482,500**.
2. **Renew all:** same loan → pay 27,500. New start **10 Nov 2026**. Paper line `10 Nov 2026 · 455,000`.
3. **Renew 1 month:** same loan → exact 13,650, pay 13,500. New start **10 Oct 2026**.
4. **Renew with a half month:** loan 300,000, start 1 Oct 2026, today 5 Nov 2026 → 1½ months owed.
   - "1 month": pay 9,000, new start 1 Nov 2026.
   - "All 1½": pay 13,500, new start 5 Nov 2026 (today).
5. **Partial payment:** loan 215,000, start 25 Sep 2026 → 1 month, exact 6,450, interest 6,500. Pays off 100,000 → **total 106,500**. New amount 115,000 at 3%, new start 21 Oct 2026, paper line `21 Oct 2026 · 115,000`.
6. **Partial payment crossing the threshold:** loan 2,400,000 at 2.5%, start 1 Oct 2026 → 1 month, interest 60,000. Pays off 500,000 → total 560,000. New amount 1,900,000 at **3%**.
7. **Paid ahead:** loan 455,000, start 10 Nov 2026, today 1 Nov 2026.
   - Redeem total 455,000 (interest 0). Renew disabled.
   - On 12 Nov 2026: 1 month, exact 13,650, interest 13,500.
8. **Forfeit date:** start 10 Nov 2026 → forfeit date 10 Nov 2027.

## 5. Data (SQLite)

Use simple migrations: a `schema_version` setting and numbered upgrade steps. Store dates as ISO text (`YYYY-MM-DD`). Store kyat amounts as INTEGER. Store exact interest and rounding difference as INTEGER hundredths of a kyat (`*_x100`), because they can have decimals.

Exact interest can need more than two decimal places (e.g. 2,000,001 × 2.5% = 50,000.025). Save the exact interest and the rounding difference **rounded to the nearest hundredth** (half up). The collected interest is always calculated from the full exact value, so the money collected is never affected; only the saved and displayed exact figure is rounded.

**loans**: one row per pawned item

| Column | Notes |
|---|---|
| id | |
| item_code | the item number, e.g. `W-1234` (3.11); uppercase text. Loans from before 3.11 keep their old codes |
| item_type | `normal` / `small_box` / `package` (3.11) |
| pawn_date | never changes |
| original_amount | never changes |
| customer_name | |
| address | |
| description | including weight |
| current_amount | |
| current_rate | |
| special_rate | 1 while the boss's Special rate switch is on (3.13), otherwise 0 |
| current_start_date | |
| forfeit_from_date | the 1-year forfeit clock counts from here (see 10.1) |
| status | `active` / `done` / `forfeited` |
| done_date | |
| created_at, updated_at | |

Indexes on `(pawn_date, original_amount)` and `item_code`.

**transactions**: one row per event

| Column | Notes |
|---|---|
| id | |
| loan_id | |
| type | `pawn` / `renew` / `partial` / `redeem` / `forfeit` |
| business_date | |
| created_at | |
| months_owed | |
| months_paid | |
| rate_used | |
| interest_exact_x100 | |
| interest_collected | |
| rounding_diff_x100 | |
| principal_paid | |
| total_paid | |
| new_amount | |
| new_start_date | |
| note | |
| snap_customer_name, snap_address, snap_item_code, snap_item_type, snap_first_line_date, snap_first_line_amount | the loan as it was at that moment |
| snap_special_rate | 0 / 1: whether the loan had the special rate at that moment (added 14 Nov 2026, schema 9). On the `pawn` row, with `rate_used`, it is the rate on the pawn day for the Entry report (6.5). Rows saved before it was added get it from the change log (the value before the first special-rate change after them, else the loan's) |
| past_year_ok | the boss's OK (its `audit_log` row) for a payment past the 1-year date (6.2); NULL otherwise. Unique: an OK is on one payment at most (added 17 Nov 2026, schema 11) |
| money_given, new_rate, undo | Add money (3.14, schema 12): the money the boss gives; the loan's rate from then on; and the loan's amount, rate, start date and 1-year start before it (JSON), for the boss's Cancel. `type` is then `add_money`, `total_paid` the interest collected (0 when paid later), and `new_amount` / `new_start_date` the new line |

**write_jobs**: receipts waiting for the boss

| Column | Notes |
|---|---|
| id | |
| loan_id | |
| transaction_id | |
| job_date | |
| job_number | running number per day |
| line_date | |
| line_amount | |
| created_at | |
| given_back_at | NULL while open; the time the job was closed |
| close_reason | NULL when given back normally; why it was closed automatically (e.g. the loan was redeemed while the receipt was with the boss, see 3.9) |

**count_jobs**: payments sent to be counted (3.12)

| Column | Notes |
|---|---|
| id | |
| loan_id | |
| job_date | the business day: the payment is saved on this day, even if counted after midnight |
| job_number | "Count n": running number per day, unique with the day; cancelled jobs still count |
| type | `redeem` / `renew` / `partial` |
| months_paid | Renew only |
| principal_paid | Partial payment only |
| new_rate | Partial payment only: the rate picked when it was sent |
| total | the exact amount to collect |
| customer_name, item_code, item_type | as they were when it was sent |
| status | `waiting` / `counted` / `cancelled` |
| created_at | |
| closed_at | when it was counted or cancelled |
| transaction_id | the payment, once counted |
| past_year_ok | the boss's OK it was sent with, past the 1-year date (6.2); the payment saved when it is counted keeps it. Unique (schema 11) |

A unique index allows a loan one waiting job only.

**audit_log**: every Admin change, never edited or deleted

| Column | Notes |
|---|---|
| id | |
| at | |
| loan_id | nullable |
| what | the field or setting; `add_money_cancelled` when the boss cancels an Add money (3.14): old_value the money, new_value the interest given back; `late_entry` for a late receipt typed in at Night entry (6.4): old_value the day it was typed in, new_value its receipt date; `past_forfeit_payment` when the boss allows a payment past the 1-year date at the Counter (6.2): old_value the first day it was past, reason "Boss allowed a payment past the 1-year date" |
| old_value | |
| new_value | |
| reason | |

**lost_cases**: one row per lost-receipt case (3.10)

| Column | Notes |
|---|---|
| id | the case number: LR-{id}; AUTOINCREMENT, so never given twice |
| opened_at | |
| customer_name, address, phone | as the customer gave them; phone optional |
| told_original_date, told_original_amount, told_renew_date, told_new_amount | what they remember; each may be NULL |
| item_note | "What item is it?", as the customer said it; may be NULL (added 16 Nov 2026, schema 10) |
| come_back_on | |
| loan_id | NULL until the loan is found |
| status | `searching` / `found` / `proof` (open; `proof` only for cases from before 16 Nov 2026), `redeemed` / `receipt_found` / `not_found` / `marked` (closed) |
| proof_id_name, proof_id_number, proof_village_head, proof_village, proof_letter_date, proof_signed, proof_name_reason | the proof recorded by cases from before 16 Nov 2026 (the reason only when the ID name was not the loan's); NULL since, read-only |
| transaction_id | the redeem without the receipt |
| closed_at | |

A unique index allows a loan in one open case (`found` or `proof`) only.

**lost_case_steps**: every step of a case, never edited or deleted

| Column | Notes |
|---|---|
| id | |
| case_id | |
| at | |
| step | `opened` / `linked` / `visit` / `proof` (before 16 Nov 2026) / `edited` / `redeemed` / `receipt_found` / `not_found` / `marked` |
| note | a visit's note; the old Admin note for `marked`; for `opened` (since 16 Nov 2026) what was said then, as JSON: `{"told": {...}, "item": ...}`; for `edited` each changed column, before and after, as JSON: `{"customer_name": ["U Mya", "U Mya Thein"]}`; for `redeemed` the optional note |
| come_back_on | for `opened` and `visit`, and `edited` when it changed the come-back date |
| loan_id | the case's loan at that moment |

**cancelled_receipt_numbers** (migration 13, 17 Nov 2026): `job_date`, `job_number` of each Add money the boss cancelled (3.14), whose receipt job is gone, so its number is never given again that day.

Migration 12 (17 Nov 2026) makes `transactions` again with the type `add_money` allowed (SQLite can't change a CHECK): links between tables are off while it runs (SQLite's own way), every row is copied with its id, its indexes are made again, and it checks that nothing lost the payment it points to. History's Lent index counts an Add money's money given (6.8).

Migration 10 (16 Nov 2026) adds `item_note`, and makes `lost_case_steps` again with `edited` allowed (SQLite can't change a CHECK): every row is copied with its id, and the triggers that refuse changes and deletes are made again.

**item_series**: one row per year (3.11)

| Column | Notes |
|---|---|
| year | |
| letter | one capital A–Z; unique, so no letter is used for two years |
| next_number | the next number to give for that year; moves on when Night entry is saved |

Migration 6 starts it with 2024 Z, 2025 B and 2026 W. A number already on a loan's code counts as used.

**settings**: key/value

`rate_low` (3), `rate_high` (2.5), `rate_threshold` (2000000), `password_hash`, `password_salt`, `backup_folder`, `partial_resets_forfeit` (1), `schema_version`, `go_live_date`, `shop_name` (About's "Licensed to" and the empty Customer screen, set in Admin), `boss_screen_on` and `customer_screen_on` (which screen shows them), `customer_screen_open` (1 while it is open), `app_size` (`fit`, `100`, `90`, `80`, `75` or `67`; fit when not set, 6.11), `words` (`burmese` or `english`; Burmese when not set, 6.13), `large_amount` (Night entry's check, 20000000 when not set), and the authorship record `author` ("Thant Thu Aung (Teddy)") and `created_year` (2026), which nothing in the app can change. The five screen settings (with `words`) are about this computer: they are not in the change log, and a restore keeps them.

The boss's phones (6.12, 17 Nov 2026) are kept here too, so every backup carries them: `phone_settings` (JSON: the port), `phones` (JSON: each phone's name, when it was added and last used, a hash of its token, and the Boss OK app's public key), and the laptop's key and certificate (`phone_laptop_key`, `phone_laptop`, PEM). Admin's plain settings can't change them. What happens is in the change log as `what = phone` rows (old_value: approved, refused, expired, cancelled, check_failed, wrong_password, waiting, added, add_failed, removed, port; new_value: its details as JSON; loan_id: the loan a request was about). Rows from before migration 14 may also say name, address or options (the web page's settings), and passkey approvals; they stay, and read as before.

**Migration 14 (18 Nov 2026, B5: the web page goes):** phones added on the web page (no app key) are removed, each with a change-log row (`removed`, `{"phone": …, "way": "web page"}`, reason "App upgrade: the phone web page is gone"); the phones that stay keep only what the app uses; `phone_settings` keeps only the port; the shop certificate authority and its key (`phone_ca`, `phone_ca_key`) and the laptop's old certificate are deleted. The laptop's key stays, so a phone added in the app keeps working; the app makes the laptop's certificate again with it. The copy before the upgrade (8) is saved first, as for every upgrade.

**Migration 15 (19 Nov 2026): Boss OK's Items to fetch (6.12).** A table `fetch_items`: one row per redeemed item the boss fetches (the redeem's `transaction_id`, unique; its `business_date`; `came_out_at`, when the Counter showed "Fetch the item"; `done_at` and `done_by`, the phone, while it is done). The item number, type, customer and amounts are the redeem's own (its snapshot), the description the loan's. Done and undone are change-log rows `what = fetch` (old_value `done` or `not_done`; new_value JSON: the item number, its type and the phone; loan_id: the loan).

**Migration 16 (19 Nov 2026): items while they are counted (6.12, Boss OK 0.2.3).** `fetch_items` is made again: a row is a redeem's (`transaction_id`) or, from Send to count until it is counted, its count job's (`count_job_id`, unique; at least one of the two). `state`: `counting`, `paid` or `cancelled`; `paid_at` and `cancelled_at`, when; `came_out_at` is when it showed (Collect, or Send to count). `buzz`: the order the phones are buzzed in (unique): a new row, and a cancelled count, take the next number; turning paid does not. Counted, the same row gets the redeem and turns paid; cancelled, it turns cancelled and is not done any more. While counting, the figures are the count job's (and the loan's amount, which can't change while it waits). The rows so far become paid, buzzed in their order, done or not as they were. Put back (done, while cancelled) is a change-log row `what = fetch`, old_value `put_back`.

**Migration 17 (20 Nov 2026): the closing summary (6.12, Boss OK 0.2.4).** `closing_summaries`: one row for each summary made, with its day (`business_date`), when (`made_at`), why (`closing_time`, or `app_closing`: the app closed before closing time) and what it said (`collected`, `items_out`, `with_boss`, `not_done`, `open_counts`). `closing_summary_phones`: which phone has it and since when (one row for each phone and summary). The closing time is the setting `closing_time` ("HH:MM"; 6:00 PM until it is set), set in Admin → Boss's phones and logged. Each summary a phone got is a change-log row `what = closing_summary`, old_value `sent`, new_value its figures as JSON with the phone's name; History shows it.

**Migration 18 (20 Nov 2026): the boss's phones' live copy (6.12, Boss OK 0.3.0).** `copy_changes`: a running change number (`seq`, never given twice) for every row written in any copied table, with the table, the row's id and when. Triggers (`copy_<table>_insert/update/delete`) make them, whatever wrote the row (the Counter, Night entry, an Admin correction, a restore); they are made again after every upgrade, so a table added later is numbered too, and a REPLACE that deletes a row is numbered too (recursive triggers on). Every table is copied except SQLite's own and the copy's bookkeeping; settings that stay on the PC are never numbered or sent: the password, the phones and their tokens, the laptop's key and certificate, the port, and this computer's own folders, screens and app size. `copy_phones`: how far each phone's copy is (its change number, when it last caught up, its last full check and whether it agreed, its last full copy), for Admin; not copied. The setting `copy_generation` (not copied) changes after every upgrade and restore: each phone then takes a fresh full copy. Change numbers older than 30 days are cleared when the app starts. Change-log rows `what = copy`: `full` (a fresh full copy went to a phone, with why) and `differed` (a phone's check didn't agree).

**Migration 21 (11 Dec 2026): a note on a payment (3.17).** `count_jobs.note`: a payment sent to be counted keeps staff's note until Counted ✓; the payment keeps it in `transactions.note` (there from version 1, a forfeit's reason). Change-log rows `what = payment_note` (Admin corrected a note: old and new). As after any upgrade, a copy is saved first, and the phones take a fresh full copy (Boss OK needs no update: its copy has the PC's columns).

**Migration 20 (25 Nov 2026): payments taken on paper (3.16, Boss OK 0.3.0 stage 6).** `transactions.paper_entered_at` (when it was entered), `paper_ok` (the change-log row of the boss's OK for its day) and `paper_ok_by` (on which phone, or the password on the PC). Change-log rows `what = paper_day` (old_value the day; new_value JSON: who gave the OK), `what = paper_payment` (old_value the payment's type; new_value JSON: its day, total, payment and OK), `what = paper_mismatch` (old_value the type; new_value JSON: the day and what was typed, never the total) and `what = paper_retry` (the boss's OK for one more try after 3 mismatches: the day, who).

**Migration 19 (24 Nov 2026): a payment on the wrong loan, cancelled (3.15).** `transactions.cancelled_at` and `cancel_reason`: a cancelled redeem, renewal or partial payment stays, crossed out, in no total. Redeems, renewals and partial payments keep what they changed on the loan in `undo` (as Add money already did), so a cancel puts it back exactly. Change-log rows `what = payment_cancelled` (old_value the payment's type; new_value JSON: the payment, the money given back, a line crossed out, an item put back).

**Indexes for History's table (migration 5):** each column the table sorts by has an index in exactly its sort order: the column, then the status (loans) or type (payments) and the date, which also break ties, so a page is read straight from an index and a date or status filter is tested in the index. The date indexes hold the status or type, and the name index the codes, status, date (and a payment's loan), so the counts and the search read one index alone. Migration 6 adds the item type: `(item_type, status, date)` and `(date, status, item_type, name, code)` indexes (the same for payments, with the snapshot's type and the loan), and the name indexes hold the type too. The counts and a search read one index alone: the dates' with dates, the names' for a search without dates, or else the item type's. Migration 7 adds a partial index for the Special rate filter: the date, status, item type, name, code and the flag, holding only the special loans, so its count and search read just those. Migration 8 adds the item codes' sort order (6.8) as an index on an expression: the pawn year and number, or the code itself if it is not in the new form, then the status or type and the date. The plain code indexes stay, for finding a code.

Wrap every money action in a single database transaction. For example, a renewal updates the loan, inserts the transaction and inserts the write job all together, or not at all.

## 6. Screens

One main window with tabs: **Counter** | **Night entry** 🔒 | **Reports** | **Admin** 🔒 | **History** 🔒 | **Lost receipts**, plus a separate **Boss screen** window. Show today's date in the header so staff notice if the PC clock is wrong. At the right of the header: **Lock** (on an unlocked tab, and on Reports while its hidden figures show), **Boss screen** and **About** (6.9).

### 6.1 Password
- **One password** unlocks Night entry, Admin and History. Reports opens without it, but shows some figures only after it (6.5, changed 15 Nov 2026). Counter, Lost receipts and the Boss screen need no password; in Lost receipts, redeeming without the receipt and closing as not found ask for it in place (3.10), and so do the Counter's Special rate switch, every time (3.13), and a payment past the 1-year date (6.2).
- On first run, ask the owner to set the password.
- Store it hashed (`hashlib.pbkdf2_hmac` with a random salt), never in plain text.
- A tab locks again when the user leaves it or presses **Lock**.
- The password can be changed in Admin. Log the change, but never the password itself.
- **Once the boss has added a phone** (6.12), every place that asks for the password asks his phone instead ("Use your phone"), so staff never see it typed. The password on the PC stays behind "Type the password here instead". Until a phone is added, nothing changes.

### 6.2 Counter (main screen)

**Top strip: "Receipts for the boss to write (n)"**
- Shows the open write-job cards from 3.9, oldest first.
- Each card has a **Given back** button with the inline Yes/No check.
  - In a short window (the slim-bar size, under 900 high), the question takes the place of the "First line on the paper" row and the "Boss writes" box while it is asked, so the card hardly grows and **No** and **Yes** stay in view. The question already shows that line. Back to boss shows them again. Tall windows keep the whole card (14 Nov 2026).
- When the strip is empty: "Nothing waiting. The tray is empty."

**Strip under it: "Money to count (n)"** (3.12)
- One row of cards, oldest first, at every window size; more than fit scroll sideways, with "+n more". It shows only while there is something in it, so it costs no height the rest of the time.
- Each card: "Count 3", the customer, the action, the amount, and **Counted ✓** and **Cancel**. Jobs from earlier days show their date. **The item number** (`W-12 · Small box`) shows from Send to count (11 Dec 2026; from 24 Nov to 11 Dec only after Counted ✓). The boss's phone has it from Send to count, as before.
- The Tab key reaches the two buttons, but a mouse click on them does not take the cursor away from what the other staff member is typing.
- After either button, the card stays in its place for a few seconds saying what happened ("Saved. Put the receipt in the boss's tray: No. 4", "Saved. Loan marked Done.", "Cancelled. Nothing was saved."), so the other cards don't move under the mouse, and a double-click can't press the next card's button.

**Left column**
1. **Find the loan**
   - Inputs: original date (date input, format `d MMM yyyy`) and original amount (formats with commas while typing).
   - Search button; Enter also searches. Enter in the date box with the amount box still empty goes on to the amount box, as before.
   - Searches for an exact match on `pawn_date` + `original_amount`, any status.
   - **The date alone** (14 Nov 2026): with the amount box empty, Search (or Enter in the empty amount box) lists every loan whose first line has that date, any status, in the order entered, so staff can pick the customer by name and address. Each card then shows its own amount before the description ("500,000 · Gold necklace"). It says "12 loans match 10 Sep 2026 · any amount", or "No loan found for 10 Sep 2026. Check the date on the first line of the receipt." It stays quick on a busy day: the loans are read through the date's index, and the cards are made a batch at a time.
2. **Pick the customer**
   - Matching loans as large clickable cards: name, address, description/weight, and a status chip (Active, Receipt with boss, "Waiting to be counted: Count 3", Done, Forfeited, "Receipt reported lost (LR-12)", "Done · no receipt"), and "Special 2.5%" on an active loan with the special rate. An active loan past its 1-year date has a red chip, "ရက်လွန်နေပါသည်။" ("Overdue" in English), in Active's place or beside the others, from the day after "Forfeits after …" (11 Dec 2026; also on the loan's page in History and Admin, 6.13).
   - Hint: "Ask the customer's name and address first, then choose."
   - No match: "No loan found for {date} and {amount}. Check the date and amount on the first line of the receipt."

**Right column**, once a loan is picked
- **Loan summary:**
  - the item code and type, big (`W-1234 · Small box`), **as soon as the customer's loan is picked**, in every action (Redeem, Renew, Partial payment, Add money), and in the boss's OK asked on the screen, as his phone says it (Thant, 11 Dec 2026; from 7 Nov it showed as soon as a loan was chosen, and from 24 Nov to 11 Dec only once the money was collected). After a Redeem the result shows "Fetch the item" big; a closed loan shows it as "Item". The Money to count strip's card shows it from Send to count (3.12). The Customer screen and Boss OK don't change.
  - name, address, description
  - status chip and forfeit date
  - four tiles: Original (date · amount), Current amount, Rate (with its band, or "Special rate"), Counting from.
  - on an active loan, the **Special rate** switch (3.13). Pressing it asks for the password in place, then turns it on or off, and the figures below follow at once. It can't be pressed while the loan is waiting to be counted.
- **Check the receipt:**
  - Every line that should be on the paper, oldest first: pawn, then each renewal or partial payment.
  - The last written line is green and labelled "Last line on the paper".
  - A line still with the boss has an orange dashed border and the label "Waiting for the boss to write".
- **Collect**
  - A segmented control: **Redeem | Renew | Partial payment**.
  - Breakdown rows:
    - Counting from
    - Today
    - Time passed (e.g. "1 month 11 days")
    - Months owed, with the reason
    - **Renew for** month buttons (Renew only)
    - Interest (exact), with the formula, e.g. `455,000 × 3% × 2`
    - Interest to collect, with a rounding chip: "Rounded up 200" (orange), "Rounded down 150" (blue) or "No rounding needed" (grey)
    - For Redeem: Loan amount
    - For Renew: New date on the receipt, with the reason, e.g. "2 months from 10 Sep 2026, not today."
    - For Partial payment: a "Paying off the loan" input, New loan amount with its rate, and New date (today). If the rate changes, show a warning.
    - For Renew and Partial payment, a note: "The boss writes on the receipt, not you."
  - A highlighted **Total to collect** box:
    - the total in very large text (about 46px)
    - the rounding chip
    - one sentence on what happens next
    - a main button such as "Collect 482,500 Ks and release item", and next to it **Send to count** (3.12)
  - The main button opens an inline confirm: "Collect {total} Ks from {name}?" with **Go back** and **Yes, money collected**. No pop-up dialogs.
  - **Send to count** makes the counting job at once and clears the Counter for the next customer.
- **Waiting to be counted (3.12):** a notice takes Collect's place: "Waiting to be counted: Count 3. Press Counted ✓ or Cancel in Money to count first."
- **Lost receipts (3.10):** for a loan in an open case, a red box takes Collect's place (and Total to collect's, so it stays in view), with **Open case LR-12**. For a loan redeemed without the receipt, a red box takes "Nothing to collect"'s place.
- **Add money (3.14, 17 Nov 2026):** the fourth action, **Redeem | Renew | Partial payment | Add money**. Rows: Counting from, Today, Time passed, Months owed; **Add how much** (an amount box); **Interest: Pay interest now | Pay later** (neither chosen at first: the button waits); for Pay interest now the interest rows, for Pay later "Interest to collect: Nothing now · Paid later, on the whole amount from {date}"; **New loan amount** with its rate (and the rate warning if it changes); **New line on the receipt** with why ("Today's date: the interest is paid up to today." or "The last line's date: all 1,500,000 Ks counts from 1 Oct 2026."); and the note "The boss writes the new line and gives the customer the money, not you."
  - The total box shows the interest to collect (0 when paid later, "Nothing to collect now") and, under it, "The boss gives U Mya 500,000 Ks". The button: "Collect 30,000 Ks interest" or "Save: additional 500,000 Ks" ("add" until 11 Dec 2026). No Send to count. The confirm: "Collect 30,000 Ks interest from U Mya?" (or "Add 500,000 Ks to U Mya's loan?", **Yes, save it**), with "The loan becomes 1,500,000 Ks at 3%. The boss gives 500,000 Ks when he writes 20 Oct 2026 · 1,500,000."
  - A very large new amount: a warning above the rows, and the confirm starts on **Go back**, as Night entry asks.
  - After saving: "The boss gives U Mya 500,000 Ks when he writes the new line.", the tray number and the line the boss writes, and "Don't write on the receipt…".
  - In the list at the top, an Add money's card says "Boss writes · gives 500,000 Ks" and has **🔒 Cancel** (3.14): the password in place, in one line and one row, so the card is no taller than the others in a short window.
  - The Collect card sits beside the summary only when the right side is at least 1240 wide, so the four actions fit.
- **Past its 1-year date (16 Nov 2026):** when the chosen loan is active and past its 1-year date (from the day after the date "Forfeits after …" shows, as 10.5 counts it), a red warning at the top of the loan: "This item is past its 1-year date (since 13 Sep 2027). Tell the boss before taking money." with **Boss allows this payment**.
  - The figures show as usual, but Collect and Send to count are greyed ("Past its 1-year date: the boss allows the payment first.") until the boss types the password in place (Cancel | Allow).
  - The OK is for this loan and this payment only: choosing a loan again (this one or another), Next customer, or the payment saved or sent to count ends it, and the next payment asks again.
  - It goes in the change log when given ("Payment past the 1-year date · Allowed · past since 13 Sep 2027", reason "Boss allowed a payment past the 1-year date") and in History ("Boss allowed a payment past the 1-year date (since 13 Sep 2027)"). The warning turns orange: "… The boss allowed this payment."
  - Loans already marked Forfeited stay as they are ("Nothing to collect"). A lost receipt's red box and Waiting to be counted come first.
  - The repository refuses these payments too (17 Nov 2026), as it does for an open lost-receipt case, unless the payment carries the boss's OK for that loan, and no other payment has used that OK. The payment keeps it (`past_year_ok`). A payment sent to be counted takes its OK with it, and Counted ✓ saves the payment with that OK without asking again; a cancelled count has used its OK up. Redeem without the receipt (3.10) asks for the boss's password itself and needs no OK.
- **After saving**
  - Redeem: "Fetch the item **W-1234 · Small box**" in very large text, plus a reminder to check the item against the description.
  - Renew / Partial payment: "Put the receipt in the boss's tray: **No. {n}** in the list", the line the boss will write, and "Don't write on the receipt."
  - A **Next customer** button clears the screen.

### 6.3 Boss screen (second monitor)

- A separate top-level window, read-only. If a second screen is connected (`QGuiApplication.screens()`), open it full screen on that screen: the one picked in Admin → Screens (6.6), or else the first one that is free. F11 toggles full screen. It can also be opened from a menu or button.
- Dark background (#0F1828) with large white cards readable from a distance:
  - header: "Receipts to write" and a count pill ("3 waiting" / "All done")
  - each card: big number, name (about 32px), item code and item type, type chip, first line on the paper, and "Write this line" in very large text (about 50px); an Add money's card also says "Give 500,000 Ks" in large text under it (3.14)
  - the newest card has a yellow border
- Same data as the Counter strip. Update it instantly through a Qt signal when a job is created or given back (same process, no polling).
- Empty state: "Nothing to write right now."
- **The boss's OK on his phone** (6.12, 18 Nov 2026): while the PC waits for it, a banner above the cards says "Waiting for your OK on your phone", what is asked ("Open History") and the time left ("0:45 left"). No QR code. It goes when the request is approved, refused, stopped (Stop asking, or the place left) or runs out. The Boss screen looks every quarter second while it is shown. The Customer screen shows nothing of it.

### 6.4 Night entry (🔒)

- Form fields:
  - **date on the receipt** (changed 14 Nov 2026): filled in by the app and locked, greyed like Next number; staff can't type in it. It is today, or yesterday when Night entry is opened between midnight and 6:00 AM (the receipts are from the evening before). With lines in tonight's list the date stays as it was, so a list typed across midnight keeps one date; once the list is saved (or empty when Night entry is opened) it is the app's date for now again.
  - **Change date**, next to it, for **late receipts** (from an earlier day, typed in late). It asks for the boss's password in place, every time, with the date of the late receipts; then the next lines get that date.
    - The rules stay: not after today, not after tonight's own date (between midnight and 6:00 AM that is yesterday's), not before the go-live date (10.6), and the item number's letter follows the date's year (3.11). Tonight's own date is simply today again.
    - While the changed date is in use, it shows in orange in the box, and an orange note beside the form's title says "Late items: 10 Nov 2026 (date changed by the boss)", with **Back to today**. It stays for the next lines (late receipts usually come together) and goes back to today by itself when tonight's list is saved, when Night entry locks (the tab is left, or Lock is pressed), and when the app closes.
    - Every line added with a changed date is marked **Late** under its date in tonight's list (kept in the unsaved list's file too). After saving, the change log has a row for each ("Late item: receipt date 10 Nov 2026, entered on 14 Nov 2026", reason "Date changed by the boss at Night entry"), and the Entry report for that date shows a **Late** chip under its item number (6.5).
    - A line being edited keeps its date and its Late mark (its number may already be on the item); Change date waits until it is saved or cancelled.
  - **Next number** (3.11): the number the next loan will get, for the date's year, greyed and smaller, so it doesn't read as one to write. It can't be typed in. While a line is being edited, the box is captioned "Item number" and shows that line's own number. A year with no letter shows "Set the letter for 2027 in Admin" and **Add** is refused.
  - item type: three buttons beside the number, Normal, Small box and Package, with Normal chosen by default (and again after each line)
  - the **Special rate** switch (3.13), off by default (and again after each line). No second password: Night entry is already behind it.
  - name
  - address
  - amount
  - description and weight
- The rate chip updates as the amount is typed ("2.5% · Special rate" with the switch on). Tonight's list shows "Special 2.5%" in the Rate column for such a line.
- **Tab** moves through the fields and **Enter** adds the loan to tonight's list. The cursor returns to the first useful field: the name.
- After adding a line, its own highlighted box **above the form** says what to write: "✓ Added. Write on the item: **W-1234** Small box (U Kyaw Min · Gold chain 8 pè)", with the code big, its type beside it a little smaller (11 Dec 2026: in Burmese, at the code's size, the box was too tall for 1366 × 690), and the customer's name and item description beside them.
  - It stays until the next line is added, then shows that one: through Save, Clear boxes and editing another line.
  - Editing the line it shows changes what it says. Removing that line hides it, because its number goes to the next loan.
- The newest line in tonight's list is highlighted in the same colour.
- The form, Add loan, this box and Save all fit without scrolling at 1366 × 768.
- Validation: all fields are required and the amount must be > 0.
- **A very large amount** (above the limit in Admin → Large amounts, 20,000,000 Ks at first) is checked before the line is added: "This amount is very large: 109,200,000 Ks. Is it right?" with **Yes, add it** and **No, change it**, in the form, not a pop-up. The cursor starts on No, so pressing Enter twice can't add it by mistake. Yes adds the line; No goes back to the amount box, with the amount selected. Saving an edited line asks too when its amount changed to above the limit.
- "Tonight's entries" table, with a count and total lent:
  - Only the last line has a remove button. **Delete** removes it too, and **Enter** does nothing on this list.
  - Clicking a line, or choosing it and pressing **F2**, loads it into the form to edit it. It keeps its number, and its date must stay in the same year. **Save line** puts it back; **Cancel** leaves it as it was.
- **Save n loans** writes them all in one database transaction. Each loan gets a `pawn` transaction. It checks each number is the next one in its series; if not, nothing is saved.
- From 1 January, if the year has no letter yet, opening Night entry shows the message box (3.11).
- Same-day redemptions are never entered.
- **A list left unsaved** (the app closed, crashed or lost power) is kept in a file next to the database and comes back on the next start. The app opens on Night entry, locked, with a notice above the lock: "Restored 1 unsaved entry from last night. Unlock Night entry to check it and save it." Night entry itself says "It is not saved yet. Check it, then press Save." "Them" is only for more than one entry (14 Nov 2026). A file that can't be read is kept aside, and the notice says where.
- The notice above the lock grows to fit its text: at least as wide as the lock card under it, the title and the line under it one under the other. When a long notice needs the room, the space above it shrinks, so the password box stays in view.

### 6.5 Reports

For a chosen date (default today). Changed 14 Nov 2026: split into a Counter report and an Entry report. From top to bottom (the note that the totals only include loans in the app, 10.6, comes first):
- **No day summary** (removed 15 Nov 2026 from the screen, and 16 Nov 2026 from the Excel file).
- **Money given out and Net cash** (17 Nov 2026, for the cash drawer, shown to everyone): a **Money given out** tile beside Total collected (the day's Add money, 3.14, "Add money · 2"), and under the tiles a **Net cash** line: "Total collected 512,500 Ks − money given out 700,000 Ks". The payments table has Add money rows, an "Add money (n)" filter button, and a **Given out** column shown to everyone (with its total). The Excel Counter report has the same: Money given out and Net cash under the summary, and a Given out column.
- **Open to everyone** (changed 15 Nov 2026: it was behind the password). Some details stay hidden until the boss shows them:
  - Counter report: of the tiles, only **Total collected** shows; Interest collected and Loan money returned are hidden. The payments table shows for everyone (changed 16 Nov 2026): Type, Customer, Item code and Total for each payment, and the Redeem / Renew / Partial filter buttons with their counts. Its Interest, Rounding and Loan paid columns show dots, and so do those figures in the totals row; only the Total column's total shows. Its eye is beside the filter buttons.
  - Entry report: **Money lent** and the table of loans with that pawn date (with its type buttons and totals row) show. New loans, Item types and Special rate are hidden.
  - A hidden part keeps its title (a hidden column, its heading), shows dots instead of numbers (the numbers are not on screen at all), and has an eye button.
  - Pressing any eye asks for the boss's password, in place at the top of the page; the page goes back to where it was afterwards. Then everything hidden on the page shows, with a note that says so, until Reports is left, **Lock** is pressed (it shows in the header meanwhile), or 5 minutes pass. Then it hides again by itself.
  - **Export to Excel** asks for the password too, because the file has everything (not again while the figures are showing: it was just typed for them). Exporting doesn't show the hidden figures on screen.
  - The Forfeits lists stay as they are.
  - It fits at 1366 × 768 and on the laptop at 93% (6.11), hidden or shown.
- **Counter report:**
  - Tiles: Interest collected, with the net rounding below it; Loan money returned; Total collected.
  - Payments table:
    - columns: Type, Customer, Item code (with its type), Interest, Rounding (+200 / −150 / –), Loan paid, Total
    - a totals row
    - filter buttons All / Redeem / Renew / Partial, each with its count
- **Entry report** (new), for the loans with that pawn date:
  - Tiles: New loans (the count); Money lent; Item types (how many Normal, Small box and Package); Special rate (how many have it).
  - A table: Item number · type, Customer, Amount, Rate ("Special 2.5%" for a loan with the special rate), Description. Sorted by item number (6.8), with a totals row and filter buttons All / Normal / Small box / Package, each with its count. A receipt typed in late at Night entry (6.4) has a **Late** chip under its item number (from its change log row).
  - Changed 14 Nov 2026: the Rate column and the Special rate tile show each loan's rate and special rate **as they were on the pawn day**, saved with the loan's pawn row when it was entered (`rate_used` and `snap_special_rate`, section 5). A later partial payment, the special rate switch, or a change of the rate settings never changes a past day's Entry report. Admin's corrections to the loan's number, type, customer, amount, description or pawn date do show, as everywhere.
- **Forfeits**, under that heading: the two lists "Forfeit in the next 30 days" and "Past the 1-year date", the latter with a link to Admin, as before. **Hidden until the boss shows them** (11 Dec 2026: staff shouldn't see which items now belong to the shop): their titles stay, with "Hidden until the boss shows them: the eye asks for his OK." and an eye; no names, amounts or count. They show with the other hidden figures, until Reports is left, Lock is pressed or 5 minutes pass. Elsewhere staff see a forfeit only for one loan they find: the Counter (the Forfeited chip, "Forfeited on …", the red label of one past its 1-year date) and Lost receipts (a match that can't have a case: "Forfeited"); Admin's Forfeit items and History are behind the password, and the Excel file needs the boss's OK.
- It fits well at 1366 × 768: the page scrolls, but nothing is cut off or squashed and nothing scrolls sideways.
- **Export to Excel**, one file:
  - "Counter report": the Counter's figures, and the payments with their totals.
  - "Entry report": the Entry report's figures, and its loans with their totals. A late receipt is marked as on screen: "Late" under its item number in the same cell, bold and orange (15 Nov 2026).
  - "Forfeits": the two lists.
  - "All loans": every loan, as before.
- Every Excel export (here, History's diary and table) shows the item type with the code in one cell, `W-1234 · Small box`, and ends with the credit line: "Made with Pawn Shop Counter 1.0 by Thant Thu Aung (Teddy) · © 2026 Thant Thu Aung. All rights reserved." No export ever contains an ID card number.

### 6.6 Admin (🔒)

A left menu with these sections:
- **Edit a loan:**
  - Search by name, address or item code.
  - Edit any field, including status and item type. Changed fields are highlighted.
  - An item code can't be changed to one another loan has (of any status), or to a number the series hasn't given yet.
  - A reason is required to save. Undo my edits.
  - Every changed field becomes one audit-log row.
- **Forfeit items:** loans past the 1-year date, with checkboxes. "Mark n items as forfeited" sets the status, adds a `forfeit` transaction and logs it.
- **Item numbers (3.11):**
  - Yearly letters: a table of year, letter and next number, and a form to set a year's letter. A letter already used for another year is refused, and a year's letter can't change once a number has been given.
  - The next number for the current year, so at go-live the app carries on from the paper book (book at W-3456 → next is W-3457). It can't be set to a number already used.
  - Neither can change while tonight's list has lines in that series: their numbers may already be on the items.
  - Both are logged in the change log.
- **Rates:** the two rates and the threshold, plus a note: "New rates apply to new loans only." Shows the rounding rule as text. Logs changes.
- **Password:** change it.
- **Boss's phones** (6.12): the phones, Add an approval phone and Add the shop's backup phone (a QR code for the Boss OK app; 24 Nov 2026), each phone's kind and Make it …, Remove, and this laptop on the Wi-Fi (its address now, for information, and the port).
- **Large amounts:** the amount above which Night entry asks before adding a line (6.4). 20,000,000 Ks at first. Logged.
- **Shop name:** the shop this copy is licensed to, shown in About and on the empty Customer screen (6.10). Logged.
- **Screens:** which screen shows the Boss screen and which shows the Customer screen (6.10). The choices are "A normal window" and each screen other than the main one, which stays with the Counter. Picking the screen the other window is on swaps them. An open window moves at once. This computer remembers it (not in the change log; a restore keeps it).
  - **App size** (6.11): Fit to screen, 100%, 90%, 80%, 75% or 67%, with what each looks like on this screen. Remembered the same way. The app starts again by itself to change it (6.11).
  - **Words** (6.13, 11 Dec 2026): Burmese (the default) or English everywhere, for help from abroad. Remembered the same way; it applies the next time the app starts, and the section says so ("Now Burmese. English from the next start.").
- **Backup:**
  - Shows the last backup time and file, and the backup folder.
  - **Back up now** copies the database with the `sqlite3` backup API to `pawnshop_YYYY-MM-DD_HHMM.db`.
  - **Change folder**, e.g. a USB drive.
  - **Restore from backup** is styled as dangerous. It asks for confirmation and makes an automatic backup of the current database first.
- **Change log:** read-only table, newest first: When, Loan, What changed, Before → after, Reason. The When column is wide enough for the widest time ("10 May 2026 · 12:00 AM"), and History's time columns too; a test measures it (18 Nov 2026: a two-digit hour was cut off).

### 6.7 Lost receipts (no password)

The rules are in 3.10; the look follows `design/mockup/lost_receipts.html` (Find a loan, added 16 Nov 2026, has the look of its New case page).
- The tab has a badge with the number of cases **due back today** (overdue ones too).
- **Find a loan without the receipt** (the tab opens on it): at the top right, **Cases · 2 due back today** (or just **Cases**) opens the cases.
  - On the left, the search: name and address, What item is it?, then what they remember (original date and amount, renew date and new amount), and **Clear**. Under it, once **Start a case** is pressed, the case's box: "Start case LR-n", which loan it is for (or none), phone, Come back on, and **Cancel | Save case LR-n**. After saving, the case opens and the search is cleared for the next customer.
  - On the right, **Possible loans**: "12 loans match" and **Start a case without a loan**, then a card for every match: name and item code, address, first line, the amount now (once the paper has more lines), the description, the ticks, and **Start a case** (or why it can't be: Already done, Forfeited, In case LR-3). Before anything is typed: "Type the name, address, item or amount to see the possible loans."
- **The cases:** "← Find a loan", "Due back today (n) | Open (n) | Closed (n)", a search by name, address, item or case number, and a card for each case: number, status chip, name, address, the item, the loan (or "Loan not found yet"), when it was opened, and "Come back: today" / "Overdue since …" in red, or the come-back date.
  - Status chips: Looking for the loan · Loan found · Proof recorded · ready to redeem (cases from before 16 Nov 2026) · Redeemed without receipt · Receipt found · Not found · Marked lost in Admin.
- **One case:** on the left, what the customer told us (name, address, phone, what they remember, the item) with **Edit** while it is open, the loan (with the note that the Counter blocks its receipt) or the possible matches, and the visits. On the right, the next step: **Redeem without receipt** (the tick, the optional note and the password in place), **Record a visit**, and **Other** (Cancel lost receipt, with the boss's OK; Close as not found while no loan is linked). Edit shows its form there, with Cancel | Save changes. A closed case shows how it ended.

### 6.8 History (🔒)

Read-only: nothing here can change or delete a record. **Diary | Table** next to the title switches between the two views.
- **Add money** (3.14) has its own type in the Diary ("Add money (n)"), with the interest (or "Interest paid later, from 1 Oct 2026"), "The boss gives 500,000 Ks · now 1,500,000 at 3% from 20 Oct 2026" and the receipt number; Collected is the interest, or – when paid later. In Excel, an Add money's money given is in the Lent column, with the new amount and date.
- **Diary:** everything that happened on one day, in time order (payments and forfeits on their business day, Night entry saves, receipts given back, Admin changes and lost-receipt steps when they were done), with type buttons and a search; **All days** searches every day. Names, codes, item types and first lines are as they were at the time. Clicking a row (or a loan in a Night entry save) opens that loan's whole history. Its back button ("Back to 21 Oct 2026", or "Back to the search" for All days) returns to the diary as it was, with the row it came from chosen. Export to Excel writes the day (or what All days found).
- **Table:** every record in one long table.
  - **Loans | Payments**: every loan; or every pawn, redeem, renew, partial payment, Add money and forfeit (names, codes and item types as they were then). **Lent** is a pawn's loan or an Add money's money given (3.14).
  - Filters: a **From / To** date range (a loan's pawn date, a payment's business day), the **Status** of loans or the **Type** of payments (buttons with counts), for Loans **All rates | Special rate** (also with counts; loans with the switch on now, 3.13), and **name or item code** (part of either; a payment also by the corrected name of a loan edited in Admin). No Item type filter (removed 14 Nov 2026): each row shows the item type with its code (`W-12 · Small box`).
  - Clicking a column heading sorts by it (dates and amounts newest or largest first, text A to Z); a second click turns the order round. Ties go by status (or type), date, then id.
  - **Item codes** sort by the loan's pawn year, then by the number, so W-2 comes before W-10. They never sort by the letter, because the letters are not in alphabetical order (2024 Z, 2025 B, 2026 W). Codes not in the new form (a capital letter, a dash and only digits) go after them, in text order. A second click turns all of it round, so those then come first. For a payment, the pawn year is its snapshot's first line.
  - It must stay fast with millions of rows: the database filters and sorts, and the table reads 200 rows at a time, the next 200 when scrolled to the bottom, never all at once. Each page starts just after the last row of the one before (its sort values and id), so a page deep down costs the same as the first. Every sort order has an index (section 5); when many rows match, the list is read in its order and tested row by row, and when few match, they are found through an index first and then sorted.
  - Double-click (or Enter, on Windows and the Mac) on a row opens that loan's history, with **Back to the table**. Back returns to the table as it was: the same list (Loans or Payments), filters, sort, scroll position, and the row still chosen.
  - **Drawn as the Diary draws its rows**, so Burmese looks the same in both (14 Nov 2026): the same fonts (Inter, with the bundled Noto Sans Myanmar for Burmese, 28 Nov 2026), never the font Windows or the Mac gives tables, whose Burmese falls back to another font; names and codes in bold; the Diary's chips. Rows are tall enough for the marks above and below Burmese letters. Text too long for its column ends with "…" after a whole letter: in Burmese, a whole syllable (a consonant with its marks, a consonant stacked under it with ္, and a final consonant with ်), so လမ်း is never cut to လ.
  - **Export to Excel** writes what the filters show, in the order shown, with the filters in words under the title. More than 1,000,000 rows (about what one Excel sheet holds): it asks for a shorter date range instead. It writes a row at a time, shows its progress, and can be cancelled (no file is left). No ID card numbers.

### 6.9 About and authorship

Author: **Thant Thu Aung (Teddy)**. The app is proprietary.
- **About** (an ⓘ button in the header): the small crystal A, then the app's name (Pawn Shop Counter), "Version 1.0", "Made by Thant Thu Aung (Teddy)", "© 2026 Thant Thu Aung. All rights reserved.", and "Licensed to: {shop name}" (Admin → Shop name; "not set yet" until then).
- **Start-up intro** (replaces the start-up screen; 25 Oct 2026): the Axora brand animation (Navy), as in `design/axora/` (`axora-intro.html` is the reference, with its README and target frames).
  - Drawn with QPainter (no web engine, no video, no new packages), using the reference's own colours (`THEME`, `:root`), keyframes, paths and timing: 8.8 s in four phases, Gather 0–2 s (220 particles, three orbit rings), Form 2–3.8 s (the crystal A turns in, a beam and a flash), Emerge 3.8–6.8 s (AXORA un-blurs, the tagline "Beyond the ordinary."), Arrive from 6.8 s (the logo and the corner labels blur away and fade). When the logo has gone (7.74 s, 88% of the reference's 8.8 s) the intro ends and the Counter shows at once: no card, no fade (changed 3 Nov 2026: the reference's last second, the Counter fading up and rising 15 px, is left out).
  - It fills the main window, also on a 1366 × 768 screen. The corners carry the reference's labels; the bottom-right one is the app's version (V1.0).
  - A click or any key skips straight to the Counter (a modifier key on its own does not). Keys and clicks during the intro do nothing else.
  - It never delays the app: the database is opened (and upgraded, with its indexes) in a thread while the intro plays. The main window is built while the picture is still (before the intro starts moving, or on a skip). If loading isn't finished at 6.8 s, the finished logo holds until it is, then the ending plays.
  - At least 30 frames a second on an ordinary office PC. If it can't keep up, the blur gets simpler (then goes) before frames are dropped. `scripts/time_lists.py` prints the intro's frame rate.
- **Windows .exe file properties** from a PyInstaller version file (`version_info.txt`): ProductName, CompanyName, LegalCopyright, FileVersion (and FileDescription, ProductVersion).
- A copyright header at the top of every source file, and a `LICENSE` file: proprietary, all rights reserved, no copying, changing or selling without written permission.
- The credit line at the bottom of every Excel export (6.5).
- The database keeps `author` and `created_year` in its settings (section 5).

### 6.10 Customer screen

Added 7 Nov 2026. A separate read-only window for customers to read from a few metres away, like the Boss screen. It shows the Money to count list (3.12).

- **Opening it:** its own button in the header. Pressed again, it closes the window. F11 toggles full screen, and Esc leaves full screen.
- **What it shows:** a title, "Please wait while we count your money", then the waiting lines, oldest first: the customer's full name and the amount to collect, e.g. `U Kyaw Min    482,500 Ks`.
- **Nothing else, ever:** no item codes, ID numbers, addresses, descriptions, payment types or count numbers. The repository gives this window only the names and the amounts, so it can't show anything else.
- **Big text**, readable from a few metres away, on the Boss screen's dark background.
- **All its text is in `strings.py`**, so it can be changed to Burmese later.
- **It follows at once**, within a second, when a line is sent, counted or cancelled, whatever the main window shows. A counted or cancelled line simply disappears.
- **More lines than fit:** the oldest ones, and "+ 3 more". As many fit as the window's height allows.
- **Nothing waiting:** only the shop name from Admin. With no shop name set, an empty screen.
- **Which screen:**
  - It opens full screen on the screen picked in Admin → Screens (6.6).
  - With nothing picked, the Boss screen takes the first screen other than the main one and the Customer screen the next. So with three screens, each has its own.
  - With only two screens, the Boss screen has the second one and the Customer screen opens as a normal window, unless Admin says otherwise. With one screen, both are normal windows.
  - A picked screen that is not connected is remembered for when it is back; meanwhile the first free screen is used.
  - Two identical monitors are told apart by their serial number, or else by their place, left to right.
- **Next time:** if it was open when the app closed, even through a power cut, it opens again on start. If someone closed it, it stays closed.

### 6.11 App size (small screens)

Added 14 Nov 2026. The shop laptop is a Lenovo IdeaPad 1 15AMN7: 15.6 inch, 1920 × 1080 at 150% scale (corrected 11 Dec 2026: not 13 inch), so Windows gives programs 1280 × 720 of room, less the taskbar. The main window needs 1366 × 690 inside it (section 7), so its right side and its bottom were cut off: the Yes/No under "Does the paper now end with…", the Collect button's text. The owner keeps 150% for the other programs, so the app fits by itself.

- **The shop laptop** (11 Dec 2026): Lenovo IdeaPad 1 15AMN7, 15.6 inch, 1920 × 1080, AMD Ryzen 5 7520U, 8 GB of memory (5.7 GB usable), Windows 11 Home. Its USB-C port carries data only, no picture, so it shows **one external monitor**, on HDMI: two screens in all, the laptop's own and that monitor. With nothing picked in Admin → Screens, the Boss screen has the monitor and the Customer screen opens as a normal window (6.10).
- **Fit to screen** (the default): on start, the app measures the room on the main window's screen: its size after the taskbar, less a maximized window's title bar. If that is less than 1366 × 690, the main window is drawn smaller, at the largest whole percent at which 1366 × 690 fits. On the shop laptop that is 93%, which gives 1376 × 697 inside the window. With room enough it stays at 100%, never larger.
- **Drawn smaller, not shrunk like a picture:** Qt's own scaling for that screen does it, so text, lines and icons are drawn sharp at the smaller size. The intro, every tab, pop-ups and message boxes on that screen are smaller in the same way.
- **The Boss screen and the Customer screen keep their own size** on their own monitors; only the main window's screen changes. (Opened as a normal window on the main screen, they are smaller with it.)
- **Admin → Screens → App size:** Fit to screen, 100%, 90%, 80%, 75% and 67% (11 Dec 2026: 75 and 67, so a screen at 150% can look as at 100%). This computer remembers it (not in the change log; a restore keeps it). Under the choices, what each looks like on this screen: "Windows is at 125% on this screen. … 80%: looks like 100%." (and "too big for this screen" for one that doesn't fit), with the size in use now.
- **Windows at 125%** (11 Dec 2026): the owner keeps it for his other programs. The room is then 1536 × 785, which is enough, so Fit to screen stays at 100% and everything is a quarter bigger: every Admin section, Lost receipts' Find a loan and Night entry's large-amount question need scrolling, and the Counter's loan scrolls much further to its Collect. **80% looks as Windows at 100%** (125 × 0.8 = 100). Qt takes no screen factor of exactly 1 (it leaves the screen at Windows' own), so a size that comes to exactly 1, or less, is told to Qt for the whole app, with the other screens given the opposite (until 11 Dec 2026, 80% at 125% changed nothing).
- **The app starts again by itself** to change the size (11 Dec 2026: staff don't know to close it and open it again). Only once nothing is open: else "Not changed yet. Finish these first, then choose the size again:" and what is open (a customer at the Counter, a search typed, a receipt for the boss being answered, paper payments being entered, Night entry not saved or being typed, money still to count, anything typed in Lost receipts, Admin's Edit a loan not saved, a phone being added, the boss's phone being asked); the size stays. Then "The app starts again now at 80%. If the app doesn't open again by itself, open it from the desktop icon." Yes / No. It closes as usual (its backup), sends no closing summary to the boss's phones (it isn't closing for the day), and starts again exactly as it was started: the same program and arguments (the practice icon's `--sample` too) and the same environment, so the same records folder (`PAWNSHOP_DATA_DIR`); it is also told the records it had open, and opens no others ("The app started again with other records … Nothing was opened."). Started again: no intro, the same records, the Boss screen and the Customer screen open again if they were open, the boss's phones reconnect by themselves, and "Size changed to 80%" shows under the date for half a minute.
- **How:** Qt reads its scale factors when the app object is made. The app makes it, reads the choice and measures the main screen, and makes it again with the new factor only when the size changes. When the main screen's own factor allows it (above 1, as at 150%), only that screen's factor changes (`QT_SCREEN_SCALE_FACTORS`). Otherwise (90% or 80% on a screen at 100%, or the Mac), the whole app is scaled (`QT_SCALE_FACTOR`) and every other screen gets the opposite factor, so it keeps its size. If either variable is already set on the computer, the app leaves the size to it.
- **Tested** at 1280 × 720 (1920 × 1080 at 150%) and at 1366 × 768 at 100%: nothing is cut off on any tab, and the Counter's search, customer cards, Total to collect and Collect fit without scrolling. A test opens every tab and its main states and fails on anything cut off: outside its window, clipped where no scrolling reaches it, or text that doesn't fit its button, label or box. Since 11 Dec 2026 it also fails on a tab's name too wide for its tab in either weight it is drawn in (Qt measured tabs with the plain font, and the Mac cut the chosen "ကောင်တာ" to "ကောင်…"; each tab is now as wide as its widest name and names are never shortened), on Burmese letters cut at the top or the bottom (measured where Qt, or the app's own label, draws them; a test checks the check against the drawn pixels) and on a widget drawn over one beside it, in Burmese and in English.
- **Notices** (the coloured boxes with an icon, a bold line and a line under it) grow to fit their text, with the two lines one under the other. A test shows every notice in the app in its own place, with its longest text (a long export path, the unreadable Night entry file), at 1366 × 768 and on the laptop at 93%, and fails on any that is cut off or drawn over itself (14 Nov 2026). History's Table keeps at least two rows when a notice is above it.

### 6.12 The boss's phones

Added 17 Nov 2026. Since 18 Nov 2026 (B5, after the owner's home test) the boss approves only in our own Android app, **Boss OK** (`PHONE_APP_PLAN.md`): the phone web page, its passkeys, the shop certificate and its download are gone. Staff must never see the boss password being typed. **Until a phone is added, nothing changes:** the password is typed on the PC, as before (6.1).

**"Use your phone"** — once a phone is added, wherever a boss-only action needs the password the PC shows instead: what is asking ("Open Admin", "Allow a payment past the 1-year date · W-12 · U Mya"), a 60-second countdown, **Stop asking**, and the link **Type the password here instead**. Nothing to type on the PC. The Boss screen shows the request too (6.3).
- **No QR code** on these panels (18 Nov 2026): the boss opens Boss OK on his phone. QR codes are only in Admin, to set a phone up.
- **Stop asking**, not "Cancel" (18 Nov 2026): on an Add money card a second Cancel, where the boss had just pressed Cancel for the Add money, would mean the opposite.
- **Where:** opening Night entry, Admin and History (the tab then stays open until it is left or Lock is pressed, as now); Night entry's Change date; Reports' eye and Export; the Counter's Special rate switch, the boss's OK for a payment past the 1-year date, and Cancel on an Add money card; Lost receipts' Redeem without receipt and Close as not found; Admin's Add a phone (after the first) and Remove. The password is changed in Boss OK; Admin's form is behind the link.
- **On the phone:** the boss opens Boss OK (or, with the buzz on, the phone buzzes). The waiting request is there, with **Approve** (his fingerprint or the phone's PIN), **Use password** and **Refuse**. While it is open it shows new requests by itself.
- **How it ends:** approved, and the action goes ahead (once only); or "Refused on Samsung A54.", "No answer in 60 seconds." or "Asked somewhere else instead.", each with **Ask again**. **Stop asking**, or leaving the place (another tab, Lock), cancels it.
- **The locked tabs** ask as soon as the tab is opened. Locked again with Lock, or showing as the app starts, they show a **Use your phone** button instead, so nothing is asked that nobody is waiting for.
- **In each place** the password box gives way to the panel: the place's own button (Close as not found, Redeem…, Change date, the switch, an eye) asks the phone, and the step goes on when the boss approves. The phone shows the item code and name ("Turn on the special rate · B-14 · U Kyaw Min").
- **On an Add money card** there is room for one line and one row (a short window's strip), as for its password. The line: "Use your phone", the countdown and **Stop asking** (as a link); the row: the link **Type the password here instead**, then the password box. What went wrong takes the line's place, short ("Refused on phone.", "No answer in 60 s.", "Asked elsewhere.", "Phone link not running.", "Wrong password.", "5 wrong: wait 60 s."), with **Ask again** beside it; the change log has it in full.
- **Type the password here instead** always works: the phone link not running, no phone at hand, the 60 seconds over (it asks again by itself). Every use is logged, and every wrong try. Five wrong passwords in a row, then a 1-minute wait, counted together with the phones.
- **Every phone lost:** Admin opens behind the link, and each phone is removed there with **Remove**, then the link and the password (logged: approved with the password on the PC, then removed). With the last one gone, the password is typed on the PC again, as before any phone (a test checks it, 18 Nov 2026).

**The rules**
- A request is single-use, lasts 60 seconds, and unlocks only its one action.
- Approving needs **both** the phone's own token (which phone it is) **and** a signature with that phone's own key over that one request's challenge. The key is made by Boss OK in the phone's secure chip and works only after the fingerprint or the phone's PIN. Or the password, in Boss OK or on the PC. Or Refuse.
- Only added phones see anything; anything else gets "This phone is not added". Removing a phone ends its token at once.

**The phone link** (the laptop's side) — HTTPS on the shop Wi-Fi, no internet, served by the app while it is open: always once a phone is added, and while Admin adds a phone. It stops at once when the last phone is removed. Port 8443 (a setting).
- Only Boss OK's requests, under `/app/`, with its token in a header. A request from a web page (it carries an Origin) is refused. Anything else: "Not here".
- **The laptop's key:** made once and kept; a backup carries it to a new laptop. Boss OK trusts the laptop only by that key's fingerprint (the pin), carried in Admin's QR code: no certificate in the phone's settings, no shop name on the router, no certificate authority. The laptop's certificate is its own (self-signed), lasts 397 days and is made again with the same key 30 days before it ends, so Boss OK keeps trusting it.
- **Change the boss password** is in Boss OK: the current one, then the new one twice, with the app's own rules (6.1).

**Admin → Boss's phones**
- Whether the phone link is running, and where Boss OK finds this laptop now (its address on the Wi-Fi and the port), or why it could not start ("The password still works on the PC").
- The phones: name, the chip **Fingerprint or PIN**, when it was added and last used. **Remove**, with the boss's OK.
- **Add a phone:** the first with the boss password once on the PC; after that with his OK on a phone. Then a QR code that works once, for 5 minutes, scanned in Boss OK. It holds the one-time code, this laptop's addresses, the port and the laptop key's pin. The QR goes when the phone is added, when hidden, after 5 minutes, or when the section is left.
- **This laptop on the Wi-Fi:** its address now, for information (Boss OK finds the laptop by itself when it changes, so a fixed address on the router is not needed), and the **Port**. A new port while there are phones means each phone is added again: asked first.

**Boss OK, the laptop's side** (B1, 18 Nov 2026):
- **Adding:** Boss OK makes its own key and proves it by signing the one-time code. The same app (the same key) can't be added twice.
- **Approving:** see the rules. The same limits: 60 seconds, single use, 5 wrong passwords then a wait, everything logged ("approved in the Boss OK app on Boss's Samsung").
- **Recent OKs:** Boss OK shows the last 20 boss's OKs (when, what, approved, refused, no answer or cancelled, and on which phone), from the change log.
- **The kind of request** (0.1.1): the laptop sends each request's kind too, the action up to its first " · " ("Turn on the special rate"), with no name or amount, for the phone's lock screen.

**The Boss OK app itself** (B2 and B3, 18 Nov 2026; `android/`, `PHONE_APP_PLAN.md`):
- **Setting up:** the boss's name for the phone, then **Scan the QR code** (the camera, once). The app makes its key in the phone's secure chip (StrongBox when the phone has one), usable only after the fingerprint or the phone's PIN; a new fingerprint on the phone voids it (the phone is set up again). It finds the laptop at the QR code's addresses, else anywhere on the Wi-Fi, and only a laptop whose key has the QR code's pin counts.
- **Home:** the request the PC is waiting for: what is asked, on which PC, the time left, and big buttons **Approve** (the fingerprint or the phone's PIN), **Use password** and **Refuse**; else "Nothing to approve now". It asks the laptop every 1.5 seconds while it is open. A line says whether the laptop answers.
- **Recent OKs** (the newest 20), **Change the boss password** (with the app's own rules, from the laptop), **About this phone** (its version, the phone, Android, fingerprint and screen lock, the secure chip, the laptop, and the key that signed the app), and **Set this phone up again**.
- **The laptop moved** (a new router, a power cut): the app looks for it on the Wi-Fi (its own /24, nearest addresses first) and checks it by the pin; then it remembers the new address. A fixed address on the router is nice to have, not required.
- **The traffic stays on the Wi-Fi** even when the Wi-Fi has no internet and mobile data is on.
- **Removed on the PC:** the app says so and goes back to setting up.
- **The buzz** (B3): the switch **Buzz when the PC asks**, off to start. While it is on, a background service with a quiet notification waits on the laptop (`/app/wait`: the laptop answers the moment the PC asks, or after 25 seconds), and the phone buzzes with what is asked; a tap opens it. It asks for notifications and to run in the background, starts again after a restart or an update, and away from the shop tries less and less often (every 5 minutes at most, looking over the Wi-Fi at most once an hour).
- **Burmese names** (0.1.1): every text in the app is drawn with its own **Noto Sans Myanmar** (bundled, SIL Open Font License 1.1, its text in the app), so Unicode Burmese shows right even on a phone whose system font is Zawgyi.
- **Nothing private outside the app** (0.1.1): the buzz's notification says only the **kind** of request ("Turn on the special rate", "Cancel the Add money"), never a customer's name or an amount. It is marked private: on a locked phone that hides private details, Android shows only "The PC asks for your OK · Unlock the phone and open Boss OK." Android's own fingerprint box says "Approve: <the kind>" too (it is drawn in the phone's own font). The full action shows inside the app.
- Built and tested on the Mac (Kotlin tests, and the virtual phone against the PC side on a copy of the sample data); installed with adb (`scripts/install_boss_app.py`), for the phone's own user only.

**Boss OK 0.2.0** (19 Nov 2026, before the demo; the version shown on 20 Nov without it is the tag `demo-2026-11-20`):
- **Pages:** a bottom bar, **Items** (the first page) · **Approve** · **Look up** · **More**. While the PC asks for an OK, Approve has a red badge and every page a red bar at the top, "The PC asks for your OK", which opens Approve. Tapping the OK buzz opens Approve. **More** holds Recent OKs, Change the boss password, the Buzz switch and About this phone.
- **Items to fetch** replaces copying the item number into a book. A line is added the moment the Counter shows "Fetch the item": a Redeem collected at the Counter, a Redeem sent to count when Counted ✓ is pressed, and a Redeem without the receipt in Lost receipts. Only while a phone is added: with none, nothing is recorded and nothing changes.
  - Newest on top. Each line shows only the item number (big) and its type, and a **Done** button. A done line is struck through and stays in the list, with **Undo** in Done's place, in case of a mistake. Done and undo show on every phone at once, and each is in the change log ("Item to fetch: W-21 · Normal: done on Boss's Samsung").
  - Tapping a line shows everything: the item number and type, the description and weight, the customer's name and address, what was paid (the total, the loan and the interest) and when it came out; with Done or Undo, and Back to the list where it was.
  - A new day starts with an empty list, but a line not done yet stays, above today's under "Not done from before", until it is done.
  - Always up to date: the list asks the laptop every 1.5 seconds while it shows, so new lines and Done from another phone appear by themselves.
  - With the buzz on, a new item gives a short buzz. The notification says only "Item to fetch · W-21 · Normal", on the lock screen too: no name or amount.
  - No fingerprint for the list or Done: the phone's own lock protects it. Nothing new on the PC's screens.
- **Look up a loan:** an item number (W-21, or 21 for this year's letter) gives the customer's name and address, the item and its type, the pawn date and the first line's amount, the current amount, the rate, the status (with "Receipt with boss", "Waiting to be counted", "Receipt reported lost" when so), the 1-year date, and today's total to redeem with its interest, worked out by the same rules as the Counter. Read-only: nothing is saved on the phone or logged. No fingerprint.
- **Boss OK 0.2.1** (19 Nov 2026, the look only; nothing about how it works):
  - A smaller header on every page: the title on one line, a status dot beside it (green "Connected", amber "Looking for the laptop…") and the date small; the laptop's name only in More → About this phone. When the laptop can't be reached, an amber bar under the header says why.
  - The bottom bar is an Android bar: an icon and a label for each page, the chosen one highlighted (a navy pill behind its icon), the red badge on Approve. The phone's own status bar is the header's navy.
  - Item lines are cards: the number big, the type as a small coloured tag (Normal, Small box, Package), when it came out (small, beside the tag, or under it when they don't fit side by side), and a clear Done button. A done line shows a green tick, struck through, greyed but readable. The empty page has a simple icon.
  - Short, gentle movements, about 200 ms: switching pages fades and slides a little; an item's details slide in from the right and Back slides them out to the same place in the list; a new item slides in at the top; Done draws the strike-through across and greys the line, with a small vibration tick (Undo reverses it); an approval request slides up, and after Approve a green tick shows for a moment, then clears. With Android's "Remove animations" on, there are none.
  - The laptop adds two things to each line it sends: when the item came out (`time`) and its type's key (`type_key`: normal, small_box, package), for the tag's colour.
  - Checked at Android's largest font size and on a small screen, with Burmese names.
- **Boss OK 0.2.2** (19 Nov 2026, the look only; nothing about how it works):
  - The header and the bottom bar stay where they are; only the page under them changes, over the light grey (no white flash): between pages a quick fade with a slight slide, about 200 ms; an item's details (and Recent OKs, Change the boss password, About this phone, the password page) slide in from the right, and Back slides them out to the same place. Each page comes back where it was scrolled to.
  - The bottom bar floats: a rounded pill above the page, with space at the sides and below and a soft shadow. On Android 12 and newer it is frosted glass (the page under it, blurred, behind a strong white veil); on older phones solid white. The chosen page's highlight is a pill that slides there with a little spring; the red badge stays on Approve. The last card scrolls fully above it. It steps aside while the keyboard is up (it would cover the page), and its labels get smaller together at a large font size so none is cut short.
  - Rounder: cards with big rounded corners, buttons and item tags as full pills, rounded input boxes and bars, the navy header with rounded bottom corners. Buttons shrink slightly while pressed and spring back.
  - Readable first: no words sit on the glass except the bar's own icons and labels. With Android's "Remove animations" on, nothing moves.
  - The green "Added: … The PC shows it in Boss's phones." note on Items goes away by itself after 5 seconds (it fades).
- **Boss OK 0.2.3** (19 Nov 2026, before the demo; the fallback is the tag `demo-2026-11-20-v2`):
  - **Look up finds a loan as the Counter does:** by the receipt's first line, the date (a calendar, in navy, with **Today**; no day after today) and the amount (the number keys, commas put in as it is typed). The amount is optional: the date alone lists every loan from that day. The loans found are short cards, as the Counter's Pick the customer, in the order entered: the item number and its type, the customer's name, the first line's amount and the status as a coloured tag. A tap shows that loan; **Back to the results** returns to the same results, where they were. With none, it says why, in the Counter's words ("No loan found for 20 Oct 2026 and 455,000." and what to check), or that the receipt is from before the app started.
  - **By item number** stays, as a second way, behind a small switch on the same page, for when the boss knows the number.
  - Read-only as before: nothing is saved or logged.
  - **A tidier loan** (smaller and tighter, so most of it fits on one screen): the item number and the customer side by side at the top, with the status as a coloured tag in the card's top corner (Active green, Receipt with boss amber, Counting amber, Done grey, Forfeited red, Receipt reported lost red); the type and the address small under them; then two neat columns: the pawn date and the first line's amount, the current amount and rate, the 1-year date, the item (and when it closed, for a done loan); what the tag leaves out in red ("Lost-receipt case LR-1", "Waiting to be counted: Count 3", past the 1-year date); and today's total to redeem highlighted at the bottom, white on navy, with its interest. Everything scrolls clear of the floating bar.
  - **Items to fetch at Send to count:** when staff press Send to count on a Redeem, the item shows at once with an amber **Counting** tag. When Counted ✓ is pressed, the same line turns to a green **Paid** tag, in the same place: the order never changes. A Redeem collected straight away (and a Redeem without the receipt) shows as Paid. If the count is cancelled, the line turns red, **Cancelled · put it back**, and its button becomes **Put back**, in case the item was already fetched: a line done while counting is not done any more. Put back is in the change log ("Item to fetch: W-21 · Normal: put back on Boss's Samsung (its count was cancelled)"). A renewal or part payment sent to count is not an item to fetch.
  - Done works in every state. An item's details show its state and when: "Counting since … · Count 3", "Paid at … (sent to count at …)", "The count was cancelled at …: put the item back"; what is (or was) to pay while counting or cancelled.
  - The buzz: when an item shows and when its count is cancelled, not when it turns Paid. The lock screen says only "Item to fetch · W-21 · Normal · Counting" (or "· Paid", "· Cancelled · put it back"): no name, no amount. A cancelled count's notification replaces the item's first one.
  - **Pull to refresh** on Items, Approve, the Look up results (and a loan found) and Recent OKs: pull the page down and a navy spinner shows until the laptop answers. The lists already update by themselves; this is for peace of mind, and if the laptop was lost, it looks for it on the Wi-Fi at once (not after the usual 30 seconds). With "Remove animations" on, it still refreshes.
- **Boss OK 0.2.4** (20 Nov 2026): **the closing summary.** At closing time the boss's phone buzzes with today's summary, so he can check the staff's sticky note against it without walking to the PC: "Today: collected 4,250,000 Ks · 12 items out · 2 receipts still with you".
  - **What it says.** Collected: Reports → Counter report → Total collected for today, worked out by the Reports screen's own code (never a second calculation; a test checks they always match). Items out: the items given back to customers today (every kind of Redeem: at once, counted, without the receipt). Receipts still with you: the boss's receipt jobs not given back yet. Only if there are any, a second line: items on Items to fetch not marked Done yet (today's and any earlier ones still on the list) and counts (Send to count) still open. A day with no payments says "Today: nothing collected yet". Only today's payments count, never yesterday's.
  - **When.** Once a day at the closing time set in Admin → Boss's phones → Closing summary (6:00 PM until set; typed as 6:30 PM or 18:30, logged). If the PC app is closed before then, it goes as it closes. If the app is opened again the same day and something changes, a new one goes at closing time; otherwise not again. After closing time nothing more is sent that day: the Today page shows what changed. The app opened after closing time with none made yet that day (a power cut) makes it then. Only while a phone is added, and only to a phone with the buzz on.
  - **Reaching the phone.** Over the same secure link as the other buzzes: nothing new on the internet. A phone that isn't connected at that moment gets it when it connects again that day, never on a later day. Each phone gets each summary once.
  - **History.** Each summary a phone got is a row with the time it got it and which phone (the phone's next request says it has it; a phone that went out of reach as it was sent is not logged as having it). As the app closes, one sent but not yet confirmed is logged at the time it went out.
  - **Privacy, as the other buzzes.** The lock screen shows only "Closing summary · tap to see": no amounts. The full line shows only while the phone is unlocked: the app puts it in when the phone is unlocked and takes it out when the screen goes off, whatever Android's own lock-screen setting is.
  - **Today page.** A tap on the buzz opens it; it is also in More (first). Read-only and live (it asks again every 10 seconds; pull to refresh): Collected today in the navy box, Items out and Receipts still with you, the not-done line in amber, and the summary: "The closing summary goes at 6:00 PM", "Closing summary sent at 6:00 PM", or, if money came in after it, the new total and "Changed after the summary at 6:00 PM" with what the summary said. Opening it clears the summary's notification. Checked at the largest font size and with "Remove animations" on.
  - Admin → Boss's phones also shows today's summary: not made yet, or made at what time and which phones have it.
  - The app closing now waits (up to a few seconds) for the phones' answers to go out before the link stops, so nothing reads the database after it closes (the harmless error message on closing since 0.2.0 is gone).
- **Boss OK 0.3.0** (20 Nov 2026, built in stages): **a live copy of the records on the boss's phones**, so nothing is lost if the laptop dies or is stolen, and he can look things up while it isn't connected. The PC stays the only place records change; a phone's copy is read-only, and nothing done on a phone changes the records.
  - **Stage 1, the PC (migration 18):** every row written gets a running change number. A phone asks for the changes after the number it has (`/app/copy/changes`) and gets each changed row by its id as it is now, or that it is gone: it replaces the row with that id, never adds a second, and a change it has already is ignored. A phone on another generation (the records were upgraded or restored), behind what is kept (30 days), or ahead of the PC takes a fresh full copy (`/app/copy/full`): every copied row, then how many and their fingerprint, so a copy cut short or changed on the way is refused. The fingerprint is a SHA-256 over every copied row in a fixed order and encoding (the phone works it out the same way); `/app/copy/fingerprint` gives the PC's and, with the phone's own at the same change number, whether they agree (a difference goes in History and the phone takes a fresh full copy). Once a batch reaches the newest change, it carries a quick check: each table's row count. The buzz's wait wakes the moment the change number moves on. Admin → Boss's phones shows each phone's change number next to the PC's, when it last caught up and its last check. A full copy is taken from a snapshot made a few pages at a time, so a save at the Counter never waits long (on three years of records, 30 loans and 25 payments a day: the copy is 2.3 MB compressed and takes about 2 seconds to make; saves meanwhile waited at most 14 ms).
  - **Stage 2, the same rules on the phone:** Boss OK has the PC's rules (`Calc.kt`, line for line with `pawnshop/calc.py`), its words (`Words.kt`, as `strings.py`) and its answers from a copy (`Answers.kt`, the PC's own SQL: Look up by item number and by the first line, a loan with today's total, Items to fetch, an item, Today), so it can answer from its copy while the laptop isn't connected. They can never disagree: `tests/shared/` holds section 4's tables (`section4.json`, checked against this section by a test, and run by both `test_calc.py` and Boss OK's `CalcTest`), 10,000 random loans with every figure the PC works out (months owed, interest, totals, renewals, partial payments, add money, the 1-year dates, how amounts are written) and a made-up shop's full copy with the PC's own answers on it on three days (every tag, every message, items in every state, Today before, after and changed after the summary): Boss OK's `AnswersTest` must give every answer word for word. A change to the PC's rules or answers fails `test_shared_cases.py` until `scripts/make_shared_cases.py` makes the files again, and then Boss OK's tests run against them.
  - **Stage 3, the copy on the phone:** Boss OK keeps the copy in its own encrypted database (SQLCipher), with a random key that the phone's secure chip keeps wrapped: only Boss OK on that phone can read it; it is never in the phone's backups. It is kept up to date in the background whenever the phone is set up, with or without the buzz (the buzz only decides whether it buzzes): the moment the PC saves a change, the waiting phone is told and fetches it (on the virtual phone, half a second). A phone that was away catches up by itself when it is back on the Wi-Fi (it tries at once when a Wi-Fi comes back; after Airplane mode, 13 payments and an Admin correction, five seconds). A fresh full copy is built in a separate file, checked (every row, the fingerprint, SQLite's integrity check), and only then takes the old one's place; the old one is kept as the **Copy before the refresh** (never replaced by an older one). The full check runs after every update of Boss OK or of the PC app, and every night at closing time; if the phone isn't on the shop Wi-Fi then, the next time it connects. Once it agrees, that night's copy is saved; the newest 7 are kept, one a day, sealed with the copy's key. Saved copies can be used for a restore like the live one (stage 5).
    - **Newer records on a phone:** a restore notes what it brought back (its generation and change number). A phone whose copy is newer (by change number if it is of that generation, else by the newest time on the records) is noted in History and on its line in Admin, "Boss's Samsung had newer records than this PC (change 18,500; this PC 18,200). Its copy was kept on the phone.", and the fresh copy it gets carries the same note for the phone to show (stage 4). Its old copy is its Copy before the refresh.
    - **Removed in Admin:** the phone deletes its copy, every saved one and their key the next time it reaches the laptop; what the PC knew of its copy goes too. (A phone removed while away, when it was the only one, hears it only when the phone link runs again, that is once another phone is added; until then the 90 days below still apply.)
    - **90 days without reaching the laptop:** the copy deletes itself (and every saved one); from 7 days before, the phone warns (stage 4 shows it). When it next reaches the laptop it says so, and History has "Boss's Samsung deleted its copy on 19 Jan 2027 (90 days without reaching the laptop)".
  - **Stage 4, the phone's pages from the copy:** every page says how fresh the copy is: **Up to date** (green) only while connected, with the PC's newest change number (heard by the background connection in the last 45 seconds: back from away, a page wakes it at once) and the last full check agreed; **Updating…** while it catches up; while the laptop isn't connected, a bar **"Laptop not connected · copy from 2:14 PM"** (the last time the phone knew its copy had everything the PC had: a quiet hour with no payments doesn't make it look older), amber, drawn again by itself, if the copy is older than 15 minutes between the shop's **opening time** (a new setting in Admin → Boss's phones, beside the closing time; 9:00 AM until set; logged) and its closing time, grey outside those hours; and from 7 days before the copy would delete itself, "This copy will be deleted on <date> unless this phone connects to the shop's laptop." With the laptop away, Look up (by the first line and by item number), a loan with today's total, Items to fetch, an item and Today answer from the copy, each marked **"From the copy · 2:14 PM"**; a loan's total and the Today page add **"Totals for Fri 20 Nov"**: worked out for the phone's own date. Approve says **Approving needs the laptop**; Done and Put back are greyed with **Done needs the laptop**. The phone's own totals are left out, with the reason where they would be: if the copy's rules are newer than this Boss OK's (**"Update Boss OK to see totals offline"**; the rules' version travels with the copy and with every answer of the buzz's wait, and is bumped on the PC and in Boss OK together), or if the phone's date is before the laptop's clock at its last answer (**"The phone's date looks wrong: the laptop's last time was …"**); finding a loan and its details still work. When the laptop answers again, the pages are the laptop's own once more. The PC's note about newer records shows on More (OK to put it away), and About this phone shows the copy: its change number, when it last caught up, its last check and the copies saved.
  - **Stage 5, a PC restored from the boss's phone:** Admin → Backup → **Restore from the boss's phone…** (a new or repaired PC, once its password is set) shows a QR code with a one-time code (10 minutes; leaving the page ends it) and the laptop key's pin. In Boss OK: More → **Restore a PC from this phone** → scan it → **Which copy?** (the newest, at the last time the phone knew it had everything; the copy before the last refresh; the nightly ones) → the fingerprint: the phone's key signs the PC's code and the copy's fingerprint. The phone trusts only the PC with that pin, and the PC takes a copy only from the phone that scanned its screen. The copy is built in a separate file in the backups folder, with this PC app's own tables (at the copy's version, then brought up to this one), and checked: every row there and none twice (its count and fingerprint), each fits the tables and their rules, no secret came with it, SQLite's integrity and links checks, a sample's copy never into the shop's records, and the phone's key signed it. Then the PC says what it is ("8 loans · last change 21 Nov 2026 · 2:14 PM · from Boss's Samsung (its newest copy, 21 Nov 2026 · 2:14 PM)"), and only **Yes, restore** replaces the records, as a backup file does: a copy of the current ones is kept first; this PC's own password, folders and phones stay; History has "Restored from the boss's phone: Boss's Samsung's newest copy, …". The phone that sent it is added to this PC and links to it by itself (already added: a new token); the other phones are added again (their keys never leave a PC). What was restored is noted (the copy's generation and change number), so a phone with newer records is told apart (stage 3), and every phone takes a fresh copy. Anything done on the old PC after the copy's time is not in it: enter any payments taken on paper (3.16), then back up.
    - **Older than this PC's records (24 Nov 2026):** if what is restored (a phone's copy or a backup file) is older than the records this PC has, it says so in red before Yes, restore: "This PC has records up to 21 Nov 2026 · 5:40 PM. Restoring this copy removes everything after 20 Nov 2026 · 6:00 PM."
    - **Before a backup file is restored**, its newest records are compared with each phone's copy (by change number when the file is of this PC's own generation, else by the newest time on the records). If a phone has newer ones: "Boss's Samsung has newer records (2:14 PM today). Restore from the phone instead?" (**Restore from the phone** / **Restore the file anyway** / **Go back**).
  - **Two kinds of phone (Thant, 24 Nov 2026).** Admin decides each phone's kind; the phone only hears it from the laptop (with every answer) and can't change it; the laptop holds every phone to it (anything else: "The shop's backup phone only looks up loans and keeps the copy of the records." or "An approval phone keeps no copy of the records.").
    - **Approval phones** (the boss's, his daughter's: phones that go out): approve, Items to fetch, Look up, Today and the closing summary, as before, and **keep no copy of the records**. Away from the laptop their pages say so ("Look up needs the laptop. This phone keeps no copy of the records."). Their background connection runs only while the buzz is on. A phone that becomes an approval phone deletes its copy, every saved one and their key the next time it reaches the laptop; what the PC knew of its copy goes at once. **An approval phone keeps nothing (26 Nov 2026):** what its pages show (the items, Today, a loan looked up, the request waiting) is only ever in memory, never saved to the phone; it goes as soon as Boss OK leaves the screen (Home, another app, the screen off, closed) and after 5 minutes without an answer from the laptop while it is open; each page then asks the laptop again, or says it needs it. Its buzz's item and request notifications go after 5 minutes away. Android keeps no picture of Boss OK's pages in its Recents list. **The closing summary is the one thing kept (27 Nov 2026)**, as it is meant to reach the boss after he leaves the shop, and holds no customer's name: its notification stays until he swipes it away himself, and goes at the next opening time at the latest (the PC sends that time with it); the lock screen still says only "Closing summary · tap to see". The phone keeps the summary it was sent (its totals and lines, and the time it was sent) until then: tapped away from the laptop, Today shows it ("Closing summary · sent at 6:00 PM", then "The laptop isn't connected: this is the closing summary sent to this phone. It goes at the next opening time, 9:00 AM.") instead of "Today needs the laptop".
    - **The shop's backup phone** (the Infinix, which never leaves the shop, on its charger): keeps the live copy all day (stages 3 and 4), looks up loans from it while the laptop is off, and can restore a PC (stage 5). It approves nothing, presses no Done or Put back and shows no money of the day: Boss OK shows only **Look up** and **More** (its copy, Restore a PC, About). It confirms Restore with its screen lock PIN (no fingerprint needed). A PC restored from a phone adds that phone back as the shop's backup phone.
    - **Admin → Boss's phones:** **Add an approval phone** and **Add the shop's backup phone** (the boss's OK on an approval phone; with none, the password, as for the first phone); each phone's line shows its kind, and **Make it the shop's backup phone** / **Make it an approval phone** changes it, with the boss's OK, logged ("Shop phone: now an approval phone (its copy of the records is deleted)"). Phones added before keep working as approval phones. No database change: the kind is in the phones' setting.
    - **Keys:** a key kept only in software is never used: a phone without a secure key store can't be set up, and keeps no copy. About this phone says where its keys are kept: the secure chip (StrongBox) or the phone's secure area (TEE).
    - **The restore code (Thant, 24 Nov 2026):** a second key, besides the backup phone's PIN, for Restore a PC from this phone, so that someone who knows the PIN can't send the shop's records to another laptop. The boss chooses it in Admin (at least 8 digits, typed twice; not one digit again and again or a straight run like 12345678) when he adds the shop's backup phone or makes a phone it, and can change it there (**Change restore code**, with his OK). It goes to the phone over the phone link (the phone takes it within 10 minutes, else Admin says to set it again); **the PC never keeps it**, only when the phone took it ("Restore code: set 24 Nov 2026 · 2:14 PM"; amber "not set" until then). The phone keeps only a keyed fingerprint of it (HMAC-SHA256 of a random salt and the code, with a key that never leaves the phone's secure hardware): copied off the phone, its files are no help to guess it. Restore asks for it before the copies and the phone's PIN; each try is counted before it is checked; 5 wrong tries lock Restore for an hour (by the time since the phone was turned on: changing the date doesn't open it, a restart locks it an hour from the start); a new code from Admin ends a lock. Each wrong try is told to the shop's laptop when the phone next reaches it: change log and History ("Shop phone: wrong restore code on 24 Nov 2026 · 2:14 PM, to restore the PC at 192.168.1.9 (4 more tries before it locks)"). A PC restored from the phone knows it has its code. Made an approval phone, the phone deletes its code too. Forgotten code with the laptop gone: Restore from the phone can't be used; the USB backup still can (write the code down and keep it at home with the USB drive).
  - **Stage 6, payments taken on paper (25 Nov 2026):** while the PC is off, staff take payments on a paper sheet with the totals from Look up on the backup phone; afterwards they enter them on the Counter, each worked out with its own day's rules, checked against the amount written and saved on that day, with the boss's OK for the day, marked "Entered later from paper" (3.16, migration 20).
    - **The USB backup:** Admin → Backup's Last backup tile is amber when the last USB backup is more than a day old (or there is none). The closing summary and Today end with "Last USB backup: yesterday 6:05 PM"; more than a day old, it is a warning: "…: more than a day ago. Take one tonight".
    - **The backup phone away:** the closing summary and Today say "Shop backup phone: up to date" or "Shop backup phone: away since 2:14 PM" (a warning). On the PC, under the date in the header, "Backup phone away since 2:14 PM" once it has been away 30 minutes in the shop's hours (opening to closing time); not after closing.
- **The laptop** keeps the list in its database (migration 15), so it survives a restart and is in every backup. The phone link answers `GET /app/items`, `GET /app/items/<id>`, `POST /app/items/done`, `GET /app/lookup?code=` and `/app/wait?items=<the newest seen>` (the buzz: it answers at once when a new item comes); from 0.2.3 also `GET /app/find?date=&amount=` and `GET /app/loans/<id>` (API 3); from 0.2.4 `/app/wait?summary=<the newest it has>` and `GET /app/today` (API 4); from 0.3.0 `/app/wait?copy=<its change number>`, `GET /app/copy/changes`, `/app/copy/full` and `/app/copy/fingerprint` (API 5) (`PHONE_APP_PLAN.md`). An older Boss OK keeps working; a Boss OK 0.2.0 against an older laptop app shows that its Items and Look up need the newer PC app.

**Change log → Boss's OKs only** (18 Nov 2026): a switch above the change log that shows only the boss's OKs: every request's end (approved, refused, no answer, cancelled, a failed fingerprint check), newest first.

**Backups and restore:** everything is in the database (section 5), so every backup carries it. A restore keeps this computer's phones if it has any, so a phone removed since the backup stays removed. A laptop with none (a new laptop) takes the backup's phones, the laptop's key and the port, so the phones keep working. A backup from before B5 is upgraded as it is restored (migration 14: its web-page phones are removed, and logged).

**The change log:** every request's end (approved, by which phone and how; refused; expired; cancelled; the app closing cancels what still waits), each failed fingerprint check, every wrong password and wait, each phone added or removed (by hand, or by the B5 upgrade), each change of the port, each closing summary a phone got (with the time and the phone), and each change of the closing time. Asking alone is not a row. A request about a loan is in that loan's History too, and every row of it (a wrong password, a failed check, how it ended) names the loan in the change log's Loan column, as other loan changes do (18 Nov 2026). A password changed on the phone is logged as a password change, "Changed on the boss's phone (Samsung A54)". Rows from before B5 (passkey approvals, the web page's name, address and options) stay and read as before.

**Windows:** the app must be allowed through the firewall on private networks, and the shop Wi-Fi must be a private network. The steps are in `WINDOWS_CHECKLIST.md`.

### 6.13 Burmese words (11 Dec 2026)

The shop's list, `design/burmese_words.txt` ("English : Burmese", with the owner's notes in { }), says which texts show in Burmese. Its Burmese is used exactly as written, without hidden characters (a zero-width non-joiner in "New amount (Ks)" was left out). A line with no Burmese stays in English.

- **Where:** a Burmese word takes its English's place wherever that text stands on its own, in the PC app's every screen (the Boss screen too): a tab, a title, a button, a chip, a filter button (with its count, "ရွေး (3)"; the filters' "Partial" too), a value in a table, or an item's type after its number ("W-12 · ဘူး"). "Forfeited" is Burmese everywhere, Admin's Edit a loan too. The Counter's own "Original date" stays English, as on the list (only Lost receipts' has Burmese). "1 · Find the loan" is "1 · ရှာပါ။": the step's number is kept.
- **What stays English:** words inside an English sentence (messages, questions, "Partial payment · paid 422,500"), Excel, the change log, and Boss OK on the phones (the item types, statuses and notes the laptop sends, and the boss's OK requests).
- **Changes from the list's notes:** "Save: add … Ks" says "Save: additional … Ks"; and a new red chip, "ရက်လွန်နေပါသည်။", for an active loan past its 1-year date that isn't forfeited yet (6.2), on the Counter and on the loan's page in History and Admin.
- **Admin → Screens → Words:** Burmese or English, from the next start (6.6). The app reads it before any window is made.
- **Burmese is taller than English:** its marks reach far above and below (Noto Sans Myanmar's line is 35 px for 16 px letters; an English line is 20). Qt gives a label with Burmese that whole line, so the app draws a line of Burmese itself, its letters centred, in a label only as tall as they are (about 24 px for 16 px letters) and never shorter than an English one; a chip's letters may use its padding. For room at 1366 × 690: the Night entry box shows the item's type beside its big number, a little smaller; a receipt card for the boss has the customer's name and the item on lines of their own; on a short window the Counter's Find card and the receipts strip have a little less space between their parts; and History's Table puts its Status or Type buttons under the dates when they don't fit beside them (in English the payments' seven types didn't, before too).
- **Tested:** every Burmese word is the list's own and shows where its English was (each on a screen it is on, in Burmese and in English, with nothing else changed); Excel, Boss OK, the change log and sentences stay English; the red chip's days; the switch; and nothing cut off on every tab at 1366 × 768 and on the laptop at 93%, in both. The deliberate-break checks are in `scripts/break_checks/` (`burmese_2026_12_11.py`).

## 7. Design

The interface must feel modern, calm and very easy to use at a busy counter.

- Light theme.
- Background #F3F4F6, white cards with 1px border #DDE2E8 and 16px corner radius, 24px padding.
- Accent (main buttons, selected states) #16233F.
- Text #141821, secondary text #566070.
- Status colours:
  - Active: bg #E3ECFB, text #1B4AA8
  - Done: bg #ECEEF1, text #3B4453
  - Receipt with boss / warnings: bg #FDF1E3, text #7A3A05
  - Success: bg #EAF5EF, text #145A3A
  - Danger: bg #FEF3F2, text #912018
- Font: "Segoe UI" on Windows (Inter is also fine), base size 16px, headings 20–28px. The app bundles Inter and uses it everywhere, on Windows and the Mac alike: the fonts are named in the style sheet for every widget, because the Mac (and, for tables, Windows) gives some kinds of widget a font of its own even after the app has set Inter (fixed for the Mac 14 Nov 2026: labels and buttons were in the Mac's system font).
- **Burmese in the app's own font** (28 Nov 2026): the app bundles **Noto Sans Myanmar** (Unicode, SIL Open Font License 1.1, Regular and Bold, the same files as Boss OK's) and names only Inter and it for every widget, so Burmese is never drawn with a font of the PC's own. The shop laptop has Zawgyi-One and many older Burmese fonts (Myanmar1, Myanmar3, Win fonts, Pyidaungsu, Padauk…, kept for other programs); with Myanmar Text named after Segoe UI (before), its Burmese came out much wider than in any Unicode font on the Mac, and names were cut short in History's Table. Every part of the app uses it: the Counter and the other tabs, the Boss screen, the Customer screen, History's Diary and Table (6.8). A line with Burmese is as tall as the Burmese font needs (its marks reach far above and below Latin letters), in the tables too, so no mark is cut off. Excel can't take a font with the file: the export names **Pyidaungsu** (installed on the shop laptop) for each cell with Burmese; a PC without it uses Excel's own Burmese font.
- Buttons and inputs are at least 44px tall. Numbers use tabular figures where possible.
- One job per step, plain-language messages, and a confirmation before every money action.
- Show amounts with commas everywhere.
- All UI text is in English for now. Keep the strings in one place so Burmese can be added later.
- The main window needs 1366 × 690 inside it: a 1366 × 768 screen at 100%, less the taskbar and a maximized window's title bar (changed 22 Oct 2026 from 1280×800). It opens maximized. A screen with less room draws it smaller (6.11). The layouts must resize properly.

## 8. Windows, Mac and data safety

- Keep the database in `QStandardPaths.AppLocalDataLocation` (on Windows, `%LOCALAPPDATA%\PawnShop`; on the Mac, `~/Library/Application Support/PawnShop`). Not `AppDataLocation`, which on Windows is the roaming `%APPDATA%` folder. Show the full path in Admin → Backup.
- Use UTF-8 everywhere. Burmese text must be **Unicode**, not Zawgyi.
- **One copy of the app at a time** (14 Dec 2026; on the boss's laptop, pressing the desktop icon while the app was open opened a second copy, and a third). Two copies on the same records broke things: only the first had the phones' link, so the boss's OK asked from the second never reached his phone, and once the first closed the backup phone heard nothing more that day; both shared Night entry's unsaved list (and its next item numbers); each sent the boss a closing summary as it closed. Now the first copy holds a lock in the records folder (`pawnshop_open.lock`) and a private line on the computer:
  - Pressing the icon again brings the open window to the front, back from the taskbar if it is minimized; the second start ends without a word.
  - **The practice app and the real one, one at a time** (so staff never type real payments into the practice app): "Pawn Shop (practice) is open. Close it first, then open Pawn Shop." (or the other way round), and the open one comes to the front to be closed.
  - **The open copy froze** (no answer within 10 seconds; the shop laptop can take a few seconds while it starts): "Pawn Shop is already open but isn't answering. Wait a minute; if it still doesn't answer, end it in Task Manager or restart the laptop." Nothing opens: never a second copy on top of one that may be in the middle of saving.
  - **A copy that crashed**, or the laptop switched off with it open, leaves nothing that stops the next start (the lock names its program, and a lock whose program is gone is cleared; one from another computer, in a records folder copied from it, too).
  - **The app starting again by itself** (App size, 6.11) lets go of the lock as it closes, and the new copy waits for it (up to 30 seconds) instead of bringing the old one forward.
  - The lock is the records folder's: another folder (`PAWNSHOP_DATA_DIR`, tests and checks) is another app.
- **A copy before every upgrade** (17 Nov 2026): when a new version of the app opens records from an older one, it first saves a copy of them in the backups folder next to the database (`pawnshop_before_upgrade_v11_2026-11-17_093005.db`, never deleted automatically). If the copy can't be saved, nothing is upgraded and the app says so: "This new version of the app must save a copy of the records before it updates them, and it could not. Nothing was changed. …"
- **The boss's phone app** (`PHONE_APP_PLAN.md`) is in `android/`: Kotlin, built and signed on the Mac from the command line (`scripts/build_boss_app.py`), installed on a phone with adb by USB or Wireless debugging (`scripts/install_boss_app.py`), never through the Play Store. Its signing key and password are never in the project folder or git: the key is in `~/PawnShopKeys/` with copies on a USB stick and in Google Drive, its password in the Mac's Keychain and on paper.
- `scripts/seed_sample_data.py` creates realistic test loans so I can try every screen. It must only ever write to a separate test database, never to the real one.
  - **For the boss's demo** (18 Nov 2026; `DEMO.md`): Burmese names and addresses; a few loans in each state (active, near the 1-year date, past it, redeemed today, one Add money in the tray, one lost-receipt case due back today); receipts waiting for the boss; no phones; an **empty change log** (the sample's password 1234 and shop name are set without a row). The loans the demo uses are all pawned on the same day one month before the day it runs, each with its own amount, so they are found by that date and the amount on any day it is made.
- The README explains, in simple steps:
  - how to run on Mac and on Windows
  - how to run the tests
  - how to build the Windows `.exe` with PyInstaller on the shop PC
  - how to back up and restore
- Log errors to a file next to the database. Show staff a friendly message, never a raw traceback.
  - **An error while drawing** (11 Dec 2026, after the shop laptop's History → Table → Payments opened the message again and again: its chips had no Add money, and each repaint failed again): the cell, chip or widget that can't be drawn is left empty and the rest of the screen is drawn and keeps working. The first time, the message shows once, after the drawing; the same error again (the same kind, in the same place) is only written to the log, until the app starts again. Every other error (collecting money, saving) still shows the message each time.
  - **Every table of names, chips or colours keyed by one of the app's lists** (payment types, statuses, item types, Diary events, case states, the phones' kinds, Boss OK's words) has every member of that list; a test finds these tables by itself and fails on a missing one, so a new choice can't be missed. A test draws every screen with a record of every kind, and any error while drawing fails the test it happened in.

## 9. Build phases (stop after each one)

1. **Project setup and `calc.py`.** All rules from section 3 as pure functions, plus every test in section 4. Show me the pytest output.
2. **Database and repository.** Schema, migrations, all reads and writes, the database transactions from section 5, the seed script, and tests for redeem / renew / partial / write jobs.
3. **Counter screen and Boss screen**, including the write-job flow and the theme.
4. **Night entry.**
5. **Reports and Excel export.**
6. **Admin, password, audit log, backup and restore.**
7. **Polish and packaging.** Check every screen at 1280×800, do keyboard-only testing, write the README, and add the PyInstaller spec with Windows build steps.

## 10. Decisions from the shop

The boss confirmed these on 22 Oct 2026 (5 changed, 6 is new). Build them exactly as written, but keep each one easy to change:

1. A partial payment also restarts the 1-year forfeit clock. This is controlled by the `partial_resets_forfeit` setting, which stays **on**.
   - Decided: the clock is stored in `loans.forfeit_from_date`, and the forfeit date is `add_months(forfeit_from_date, 12)`.
   - A new loan sets it to the pawn date. A renewal **always** moves it to the new start date. A partial payment moves it to the new start date **only when** `partial_resets_forfeit` is on.
   - With the setting on, `forfeit_from_date` always equals `current_start_date`, so 3.8 holds as written.
2. A partial payment made while paid ahead keeps the paid-ahead start date instead of moving it to today. Confirmed: keep.
3. After a partial payment, the rate is picked from the rate settings in force on that day.
4. Write-job (receipt) numbers restart at 1 each day. Confirmed: keep.
5. Changed: an item can be forfeited only from the **day after** its forfeit date. Example: start 10 Nov 2026, forfeit date 10 Nov 2027, it can be marked forfeited from 11 Nov 2027.
   - "Past the 1-year date" (Reports, and Admin → Forfeit items) lists the loans from that day on.
   - A loan whose forfeit date is today is in "Forfeit in the next 30 days" ("Tomorrow"). That list shows the 1-year date and the day it can be forfeited from.
   - (Before: on the forfeit date itself.)
6. New: the go-live date. The shop starts fresh: only new loans go into the app. The 1,000+ loans already in the paper book stay on paper until they finish.
   - Admin → Go-live date: the boss sets it on the first day. It is logged in the change log. It can't be after today, or after the pawn date of a loan already in the app.
   - Counter: if the searched date is before it, show "This receipt is from before the app started on {go-live date}. Use the paper book."
   - Night entry: receipt dates before it are blocked, with the message "This receipt is from before the app started. Keep it in the paper book." (the boss's changed date too, and Night entry's own date between midnight and 6:00 AM on the go-live day). Admin can't move a loan's pawn date before it either.
   - Reports (and its Excel file): a short note that the totals only include loans in the app.
7. New (23 Oct 2026): lost receipts, a full process in their own tab (3.10, 6.7). It replaces Admin's "Lost receipt" mark.
8. New (24 Oct 2026): History's Table view of every loan and payment (6.8), and the authorship marks (6.9).
9. New (24 Oct 2026): every list stays quick on a busy day. With 300 events, receipts, loans or changes, each list shows in under half a second (History's diary, the Counter's receipts and search results, the Boss screen, Night entry, Reports, Admin's Forfeit items and change log, Lost receipts). Tables are drawn as one widget rather than a widget for each cell; long lists of cards make 30 cards at once, and the next 30 as they are scrolled. `scripts/time_lists.py` prints each list's time; it is not part of the tests, so a slower PC never stops a build.
10. New (25 Oct 2026): the start-up intro, the Axora brand animation, replaces the start-up screen; About shows the crystal A (6.9).
11. Changed (3 Nov 2026): the intro no longer fades the Counter up at the end. It ends when the logo has blurred away (7.74 s) and the Counter is simply there (6.9).
12. Changed (7 Nov 2026): Night entry gives the item numbers (a yearly letter and a running number) and each item has a type (3.11, 6.4). This replaces the box codes typed in by hand, and the reuse of codes of done or forfeited loans.
13. New (7 Nov 2026): counting the money while serving the next customer: Send to count and the Money to count strip (3.12, 6.2); the item code and type show big as soon as a loan is chosen (changed 24 Nov 2026: only once the money is collected).
14. New (7 Nov 2026): the boss's Special rate for special customers: the lower rate whatever the amount (3.13).
15. New (7 Nov 2026): the Customer screen, showing customers the waiting names and amounts, and Admin → Screens for a shop with three screens (6.10, 6.6).
16. Changed (7 Nov 2026): item codes sort by pawn year and then number, not as text (6.8).
17. Changed (14 Nov 2026): Reports is a day summary, a Counter report and an Entry report, then the forfeit lists (6.5); Night entry asks before adding a very large amount (6.4, Admin → Large amounts).
18. Changed (14 Nov 2026): the Entry report shows each loan's rate and special rate as they were on the pawn day, so a past day's report never changes later (6.5, schema 9).
19. New (14 Nov 2026): App size: on a screen with too little room (the shop laptop at 150%), the main window is drawn smaller (6.11).
20. Changed (14 Nov 2026): History's Table draws Burmese as the Diary does, Back returns to where the loan was opened, and the Table has no Item type filter (6.8); the Counter can search by the date alone (6.2).
21. Changed (14 Nov 2026): Night entry's date is the app's and locked; the boss changes it for late receipts, which are marked Late (6.4). The app uses Inter everywhere on the Mac too (7).
22. Changed (15–16 Nov 2026): Reports opens without the password; some figures stay hidden until the boss shows them, and Export to Excel asks for it. No day summary, on screen or in Excel (6.5, 6.1).
23. Changed (16 Nov 2026): Reports' payments table shows for everyone, with dots for each payment's interest, rounding and loan paid until the boss shows them (6.5).
24. Changed (16 Nov 2026): Lost receipts opens on "Find a loan without the receipt", with a What item is it? box and every match; a case is started only when the shop wants to follow the customer, can be edited, and is redeemed with "Proof checked on paper" ticked: the shop checks the proof on paper, and the Proof section is gone (cases from before keep theirs, read-only) (3.10, 6.7, schema 10). The Counter waits for the boss's password before taking money for an item past its 1-year date, and the database refuses such a payment without that OK (6.2, schema 11, 17 Nov 2026).
25. New (17 Nov 2026): Add money on the same item, with the interest now or later; the boss writes the new line and gives the money, and can cancel it with the password until then; a cancelled one's receipt number is never given again that day (3.14, 6.2, 6.3, schema 12 and 13). Reports show the money given out and the Net cash (6.5). A copy of the records is saved before any upgrade (8).
26. New (17 Nov 2026): the boss approves on his phone, so staff never see the password typed; the password on the PC stays behind "Type the password here instead". Nothing changes until a phone is added (6.12, 6.1, Admin → Boss's phones). The name the phones open, the laptop's fixed address and the discoverable-passkey choice are settings, so the shop's phone test needs no new code.
27. Changed (18 Nov 2026): "Use your phone" has no QR code and says **Stop asking** instead of Cancel; the Boss screen shows the request waiting for the boss's OK, with the time left (6.12, 6.3).
28. Decided (18 Nov 2026): the boss approves in our own Android app, set up by scanning Admin's QR code once: no certificate in the phone's settings, no shop name on the router; it finds the laptop on the Wi-Fi if its address changes, keeps a list of recent requests, and can buzz (a switch, off to start). Built in stages B0–B5, stopping after each; the web page stays until the app passes the shop test (`PHONE_APP_PLAN.md`, 6.12, 8).
29. New (18 Nov 2026, B1): the laptop's side of the Boss OK app (6.12): the same Add a phone QR for the app or the web page, the phones list says which, the change log's "Boss's OKs only", and the phone page stops when the last phone is removed.
30. New (18 Nov 2026, B2 and B3): the Boss OK app itself, and its buzz (a switch, off to start) (6.12). The web page stays until the app passes the shop test (B5 removes it, only on the owner's word).
31. Changed (18 Nov 2026, B5, after the owner's home test passed on his Samsung): the Boss OK app is the only phone way; "Type the password here instead" on the PC stays the backup. The phone web page, passkeys, the shop certificate and its download, the name with Check, the laptop's fixed address and the two switches are gone; Admin shows this laptop's address for information, and the port. Phones added on the web page are removed at the upgrade, each logged, after the usual copy (6.12, 5, migration 14). The Stage 1a test program is gone, and so are the packages only the web page used (webauthn and its own needs).
32. New (18 Nov 2026, the last day of changes before the demo to the boss on Fri 20 Nov: fixes only, no new features): the sample data is made for the demo (8), and `DEMO.md` is the order to show it in. This version is tagged `demo-2026-11-20`.
33. Changed (19 Nov 2026, the owner's word, before the demo; `demo-2026-11-20` stays the fallback): Boss OK 0.2.0 with pages (Items, Approve, Look up, More), Items to fetch instead of copying item numbers into a book, and Look up a loan (6.12, migration 15).
