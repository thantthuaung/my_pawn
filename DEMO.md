# Showing the app to the boss (Boss OK 0.3.0, about 20 minutes)

For when the demo is set again. Everything here uses the sample data (password **1234**). The
loans named below come from `scripts/seed_sample_data.py`. The Counter finds each by its first
line: the pawn date **the same day last month** (the sample prints it, for example "the date
26 Oct 2026"; below it is written *DAY*) and the amount.

Your Samsung has **Boss OK 0.3.0** as an **approval phone**: pages at the bottom (**Items** ·
**Approve** · **Look up** · **More**). It keeps no copy of the records. The shop's backup phone
(the Infinix) is not needed for the demo: step 15 shows where it is added. Don't use the old
demo tags with 0.3.0 on the phone (Android won't put an older Boss OK over a newer one).

## Before the demo (about 10 minutes)

1. **Fresh sample data, for today.** Close the app if it is open. In Terminal:
   `cd ~/Projects/shwe-tha-min && venv/bin/python scripts/seed_sample_data.py`.
   Note the date it prints (*DAY*). It empties the change log and the items to fetch.
2. **Start the sample app:** `venv/bin/python -m pawnshop.app --sample`.
3. **Add your phone again** (the fresh sample has a new laptop key, so Boss OK must be set
   up again):
   - On the phone: Boss OK → **More** → **About this phone** → **Set this phone up again**.
   - On the Mac: **Admin** → `1234` → **Boss's phones** → **Add an approval phone** → `1234`.
   - On the phone: **Scan the QR code** → fingerprint. It says "Added: …" on the **Items** page.
4. **Buzz on:** Boss OK → **More** → **Buzz when the PC asks → On** (if Android asks to let it
   run in the background, tap **Allow**).
5. **Closing time for the demo:** Admin → Boss's phones → **Closing summary** → set it to
   **about 25 minutes from now** (step 14 waits for it). Set it back to 6:00 PM afterwards.
6. **Phone charged.** The Mac and the phone on the same Wi-Fi (not a guest network). Mac
   plugged in.
7. On the Mac, press **Lock**, then go to the **Counter**. Leave Boss OK open on **Items**.

From now on, every locked place asks your phone: a **red bar** at the top, "The PC asks for your
OK", and a red dot on **Approve**: tap the bar, then **Approve** → fingerprint. **Type the
password here instead** → `1234` always works if the phone is not at hand.

## The demo

**1. The Counter, at a glance (0:00–1:00).** Point at SAMPLE DATA, the tabs, and "3 receipts for the boss".
- Say: "This is what the counter staff see all day. Everything here is sample data."

**2. Night entry (1:00–2:30).** **Night entry**; approve on the phone. Type one loan: name, address, amount
`650,000`, item, Enter. **Save**.
- Say: "At night we type in the day's new loans. The app gives each item its number."

**3. Renew (2:30–3:30).** **Counter**: date *DAY*, amount `455,000` → **Search** → ဦးအောင်ကျော် (W-8) →
**Renew** → **Collect 13,500 Ks and renew** → **Yes, money collected**.
- Say: "The app works out the interest and rounds it the shop's way. The receipt goes to the boss to write the new line."

**4. Redeem, and Items to fetch (3:30–5:00).** Date *DAY*, amount `300,000` → ဒေါ်ခင်မာ (W-9) → **Redeem** →
**Collect 309,000 Ks and release item** → **Yes, money collected**. The Counter shows the item number
only now, once the money is collected. On the phone, **Items**: **W-9 · Normal**, green **Paid**.
- Say: "The item to fetch is on the boss's phone the moment it's paid."

**5. The wrong loan, cancelled (5:00–6:30).** "She wanted her other loan." On the Counter, find W-9 again
(date *DAY*, `300,000`): "Redeemed today at …" → **Cancel this redeem…** → reason `Wrong receipt` → the
phone asks → **Approve** → fingerprint. The Counter says what to do now: give the 309,000 Ks back,
and the loan is Active again. On the phone, **Items**: W-9 is red, "Cancelled · put it back" →
**Put back**.
- Say: "A payment on the wrong loan is cancelled only with the boss's OK. It stays in Reports and History, crossed out, never hidden."

**6. Send to count, and the Customer screen (6:30–8:00).** Date *DAY*, amount `1,500,000` → ကိုအောင်အောင်
(W-11) → **Redeem** → **Send to count**. Open the **Customer screen** (header, people icon): the name and
1,545,000 Ks. The **Money to count** card shows the customer and the amount, but no item number. On
the phone, **Items**: W-11 at once, amber **Counting**. Press **Counted ✓**: the phone's line turns
green **Paid**. Close the Customer screen.
- Say: "A second person counts the money while we serve the next customer. Staff don't fetch items, so the PC shows the item number only once the money is confirmed; the boss has it on his phone."

**7. The Boss screen (8:00–8:45).** **Boss screen** (header, screen icon): every receipt waiting to be
written. Back on the Counter, **Show** the receipts and press **Given back** on one.
- Say: "The boss writes exactly the line it shows."

**8. Reports (8:45–9:30).** **Reports**: the totals, with some figures as dots. Press an **eye**; approve
on the phone. The cancelled W-9 is crossed out, in no total.
- Say: "Staff see the day's totals. The shop's own figures show only after the boss's OK."

**9. Payments taken on paper (9:30–11:30).** "The PC was off yesterday; we took one payment on paper."
**Counter** → **Enter payments taken on paper…** → the day: **yesterday** → **Enter this day's
payments** → approve on the phone. Item number `W-14` → **Redeem** → amount written `220,000` →
**Save**: "This doesn't match W-14's total on … Nothing was saved." Then `221,500` → **Save**: saved.
"Paper payments for …: 1 · total 221,500 Ks". Then **Reports** → yesterday: W-14 with **From paper**.
- Say: "Each paper payment is worked out with its own day's rules and saved on that day. The PC never shows the right total after a wrong amount, so a difference between the sheet and the money can't be hidden; after three tries the boss is asked, and his phone shows him the difference."

**10. Lost receipts (11:30–13:00).** "The customer found the receipt after all." **Lost receipts** →
ဦးမြ's case (W-6) → **Cancel lost receipt** → tick "The receipt's first line matches the loan" (the
reason says "Receipt found") → **Cancel lost receipt** again, under it → approve on the phone. The case is closed; W-6 can be paid
at the Counter as usual.
- Say: "If the receipt turns up, the case is cancelled with the boss's OK, and History keeps both."

**11. Look up on the phone (13:00–14:00).** Boss OK → **Look up** → the date *DAY*, amount `800,000` →
**Look up**: W-12 ဒေါ်နှင်းဝေ, **Active**: today's total to redeem, as the Counter. Then turn the
phone's **Wi-Fi off** and look it up again: "Look up needs the laptop. This phone keeps no copy of
the records." Wi-Fi back on.
- Say: "Your phone keeps nothing of the shop's records. The copy lives on the shop's backup phone, which never leaves the shop."

**12. The buzz (14:00–15:00).** Phone **screen off**. **Counter**: date *DAY*, `800,000` → W-12 → the
**Special rate** switch. The phone **buzzes**: "Turn on the special rate", no name or amount. Tap it →
**Approve** → fingerprint: the switch turns on.
- Say: "The lock screen never shows a name or an amount."

**13. History (15:00–16:00).** **History**; approve on the phone. Today: every payment of the demo, the
cancelled W-9 crossed out, the paper payment's OK and the lost receipt cancelled. Yesterday: W-14,
"On paper".
- Say: "Every loan's whole story. Nothing can be changed here."

**14. The closing summary (16:00–17:30).** At the closing time set in step 5, the phone buzzes: "Closing
summary · tap to see" → **Today**: collected, items out, receipts with you, and at the end "No USB
backup yet: take one tonight" (amber). On the Mac: **Admin** → **Backup**: the Last backup tile is
amber too; **Back up now** to a USB stick turns it white.
- Say: "Every evening the boss gets the day on his phone, with a reminder when the USB backup is more than a day old."

**15. The shop's backup phone, and the record (17:30–20:00).** **Admin** → **Boss's phones**: your phone,
"Approval phone". **Add the shop's backup phone** asks first for a **restore code** (8 digits or more,
twice): show it, then **Go back**. Then **Change log** → **Boss's OKs only**: every approval of the
demo. Then **Lock**.
- Say: "The backup phone stays in the shop on its charger with an encrypted copy of the records. If the laptop dies or is stolen, a new laptop is restored from it, but only with its PIN and the restore code only you know: copying the phone's files doesn't help anyone guess it. The PC keeps no copy of the code either."

## If something goes wrong

- **The phone doesn't react:** **Type the password here instead** → `1234`, and carry on.
  Check later: same Wi-Fi? The app open on the Mac?
- **Items stays empty after a redeem:** the phone must say **Connected** beside the title;
  an amber bar means it can't reach the laptop (pull the page down to look again).
- **A loan isn't found:** check the date is the one the sample printed (*DAY*).
- **The paper payment says "Enter the older paper payments … first":** that loan already
  has a payment after yesterday; use W-14 as written above.
- **Start again:** close the app, run step 1 of "Before the demo" again, then steps 2–7.
