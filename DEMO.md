# Showing the app to the boss (Friday 20 Nov 2026, about 16 minutes)

Everything here uses the sample data (password **1234**). The loans named below come
from `scripts/seed_sample_data.py`. The Counter finds each by its first line: the pawn
date **20 Oct 2026** (the same day last month) and the amount.

Your phone has **Boss OK 0.2.3**: pages at the bottom (**Items** · **Approve** · **Look up**
· **More**). If 0.2.3 misbehaves, fall back to the tag `demo-2026-11-20-v2`: the exact commands
are at the end, "Falling back to v2" (about 3 minutes); Boss OK 0.2.3 stays on the phone. The
last resort is the tag `demo-2026-11-20` with Boss OK 0.1.1 (skip the steps marked *0.2.0*).
Whichever you use, make the sample data with that version (step 1 below).

## Before the demo (Friday morning, about 10 minutes)

1. **Fresh sample data, for today.** Close the app if it is open. In Terminal:
   `cd ~/Projects/shwe-tha-min && venv/bin/python scripts/seed_sample_data.py`.
   It must print "the date 20 Oct 2026". This makes "today" in the sample Friday, and empties
   the change log and the items to fetch.
2. **Start the sample app:** `venv/bin/python -m pawnshop.app --sample`.
3. **Add your phone again** (the fresh sample has a new laptop key, so Boss OK must be set
   up again):
   - On the phone: Boss OK → **More** → **About this phone** → **Set this phone up again**.
   - On the Mac: **Admin** → `1234` → **Boss's phones** → **Add a phone** → `1234`.
   - On the phone: **Scan the QR code** → fingerprint. It says "Added: …" on the **Items** page.
4. **Buzz on:** Boss OK → **More** → **Buzz when the PC asks → On** (if Android asks to let it
   run in the background, tap **Allow**: More then says "Battery: allowed to run in the background").
5. **Phone charged.** The Mac and the phone on the same Wi-Fi (not a guest network). Mac
   plugged in, and the Wi-Fi checked at the place beforehand.
6. On the Mac, press **Lock**, then go to the **Counter**. Leave Boss OK open on the phone, on
   **Items** (empty: "Nothing to fetch yet today").

From now on, every locked place asks your phone. Boss OK shows a **red bar** at the top, "The
PC asks for your OK", and a red dot on **Approve**: tap the bar, then **Approve** → fingerprint.
**Type the password here instead** → `1234` always works if the phone is not at hand.

## The demo

**1. The Counter, at a glance (0:00–1:00).** Point at SAMPLE DATA, the tabs, and "3 receipts for the boss".
- Say: "This is what the counter staff see all day. Everything here is sample data, with sample customers."

**2. Night entry (1:00–3:00).** Click **Night entry**; approve on the phone (the red bar). Type two loans: name,
address, amount (650,000 and 1,200,000), item, then Enter after each. Then **Save**.
- Say: "At night we type in the day's new loans. The app gives each item its number, W-21 and on, and saves them together."

**3. Renew (3:00–4:00).** **Counter**: date `20 Oct 2026`, amount `455,000` → **Search** → ဦးအောင်ကျော် (W-8) →
**Renew** → **Collect 13,500 Ks and renew** → **Yes, money collected**.
- Say: "The app works out the interest and rounds it the shop's way, so nobody has to calculate. The receipt goes to the boss to write the new line."

**4. Redeem, and Items to fetch (4:00–5:30).** Date `20 Oct 2026`, amount `300,000` → ဒေါ်ခင်မာ (W-9) → **Redeem** →
**Collect 309,000 Ks and release item** → **Yes, money collected**. *0.2.0:* show the phone: tap **Items** at the bottom
(it stays on Approve after an OK): **W-9 · Normal** is there at once, with a green **Paid** tag. Tap it: the customer, the item, what was paid and when. **Back to the list** → **Done**: it
is struck through.
- Say: "No more copying item numbers into a book: the item to fetch is on the boss's phone the moment it's paid. Done when it's handed over."

**5. Add money (5:30–6:30).** Date `20 Oct 2026`, amount `600,000` → ဦးကျော်မင်း (W-10) → **Add money** → `200,000` →
**Pay later** → **Save: add 200,000 Ks** → **Yes, save it**.
- Say: "More money on the same item. The boss writes the new line and gives the 200,000 himself."

**6. Send to count, and the Customer screen (6:30–8:00).** Date `20 Oct 2026`, amount `1,500,000` → ကိုအောင်အောင်
(W-11) → **Redeem** → **Send to count** (not Collect). Open the **Customer screen** (header, people
icon): "Please wait while we count your money", the name and 1,545,000 Ks. Then press **Counted ✓**
on its card in the **Money to count** strip, and close the Customer screen with the same button.
*0.2.0:* show the phone's Items: **W-11** is there the moment it is sent, with an amber
**Counting** tag; when Counted ✓ is pressed, the same line turns green **Paid**, in the same place.
- Say: "For big amounts, a second person counts the money while we serve the next customer. The customer sees only their own name and amount. The boss can fetch the item while it is counted; if the count is cancelled, the phone says to put it back."

**7. The Boss screen (8:00–9:00).** **Boss screen** (header, screen icon): every receipt waiting to be written,
numbered, the newest in yellow, and "Give 200,000 Ks" on the Add money. Back on the Counter, open the
receipts (**Show**) and press **Given back** → **Yes, given back** on one.
- Say: "The boss sees every receipt waiting for him, on his own screen, and writes exactly the line it shows."

**8. Reports and the eye (9:00–10:00).** **Reports** (no lock): the totals, with some figures as dots. Press an
**eye**; approve on the phone; the figures show.
- Say: "Staff see the day's totals. The interest and the shop's own figures show only after the boss's OK."

**9. Lost receipts (10:00–11:30).** **Lost receipts** (it shows **1**: a customer due back today) → ဦးမြ's case
(W-6) → **Redeem without receipt** → tick **Proof checked on paper** → **Collect 482,500 Ks and release item** →
approve on the phone. *0.2.0:* tap **Items** on the phone: **W-6** has joined the list.
- Say: "When a customer loses the receipt, the shop checks the proof on paper. The boss approves, and the old receipt is no longer valid."

**10. History (11:30–12:30).** **History**; approve on the phone. Today's diary shows every payment of the demo.
Click ဦးအောင်ကျော် (W-8): its whole story, pawned on 20 Oct and renewed today.
- Say: "Every loan's whole story, day by day. Nothing can be changed here."

**11. Look up on the phone (12:30–13:30).** *0.2.0:* Boss OK → **Look up** → tap the date → `20 Oct 2026` → **OK**;
amount `800,000` → **Look up**: one card, W-12 ဒေါ်နှင်းဝေ, **Active**. Tap it: its amount and rate, the 1-year date,
and today's total to redeem. (Without an amount, every loan of 20 Oct shows; **By item number** → `12` also finds it.)
- Say: "The boss can look up any loan from his phone, as the Counter does, by the first line of the receipt: the same figures as the Counter. Nothing is changed."

**12. Boss OK and the buzz (13:30–15:00).** Put the phone down with its **screen off**. **Counter**: date
`20 Oct 2026`, amount `800,000` → ဒေါ်နှင်းဝေ (W-12) → the **Special rate** switch. The Boss screen says
"Waiting for your OK on your phone". The phone **buzzes**: its notification says only "Turn on the
special rate", with no name or amount. Tap it: it opens **Approve** → **Approve** → fingerprint: the switch turns on.
- Say: "The boss approves from his phone with his fingerprint, so staff never see the password. The lock screen never shows a name or an amount."

**13. The record (15:00–16:00).** **Admin** (approve) → **Change log** → **Boss's OKs only**: every approval of
the demo, with the phone and the time. Then **Lock**.
- Say: "Every OK is recorded, and every item marked done. If the phone is lost or not at hand, 'Type the password here instead' still works on the PC."

## If something goes wrong

- **The phone doesn't react:** **Type the password here instead** → `1234`, and carry on.
  Check later: same Wi-Fi? The app open on the Mac?
- **Items stays empty after a redeem:** check the phone is on the shop's Wi-Fi (the green
  dot beside the page's title says "Connected"; an amber bar under it means the
  laptop can't be reached). The item numbers are also on the Counter, as before.
- **A loan isn't found:** check the date says **20 Oct 2026**. If the sample was made on
  another day, use the date it printed.
- **Start again:** close the app, run step 1 of "Before the demo" again, then steps 2–6.

## Falling back to v2 (about 3 minutes)

Only if 0.2.3 misbehaves. **Print this part, or keep it open on GitHub:** after the switch,
the DEMO.md in the folder is v2's own, without it.

Boss OK 0.2.3 stays on the phone (don't install 0.2.2: Android won't put an older version over
a newer one without deleting it). With v2 it works as before, except: Look up by the first line
says to switch on **By item number** (step 11: switch it on, type `12`, **Look up**), and Send to
count shows on Items only when Counted ✓ is pressed (step 6), with no Counting or Paid tag.

1. Close the app on the Mac.
2. In Terminal:

   ```
   cd ~/Projects/shwe-tha-min
   git switch --detach demo-2026-11-20-v2
   venv/bin/python scripts/seed_sample_data.py
   venv/bin/python -m pawnshop.app --sample
   ```

   The switch and the sample data take about a second each; it must print "the date 20 Oct
   2026". The sample must be made again with v2: the v2 app can't open a sample that 0.2.3 has
   opened. The app opens in about 10 seconds (its start-up picture; a click skips it).
3. Set the phone up again and turn the buzz on: "Before the demo" steps 3 and 4 (1–2 minutes),
   then step 6.

Back to 0.2.3 after the demo: close the app, then `git switch main`.
