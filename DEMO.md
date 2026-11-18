# Showing the app to the boss (Friday 20 Nov 2026, about 15 minutes)

Everything here uses the sample data (password **1234**). The loans named below come
from `scripts/seed_sample_data.py`. The Counter finds each by its first line: the pawn
date **20 Oct 2026** (the same day last month) and the amount.

## Before the demo (Friday morning, about 10 minutes)

1. **Fresh sample data, for today.** Close the app if it is open. In Terminal:
   `cd ~/Projects/shwe-tha-min && venv/bin/python scripts/seed_sample_data.py`.
   It must print "the date 20 Oct 2026". This makes "today" in the sample Friday, and empties
   the change log.
2. **Start the sample app:** `venv/bin/python -m pawnshop.app --sample`.
3. **Add your phone again** (the fresh sample has a new laptop key, so Boss OK must be set
   up again):
   - On the phone: Boss OK → **About this phone** → **Set this phone up again**.
   - On the Mac: **Admin** → `1234` → **Boss's phones** → **Add a phone** → `1234`.
   - On the phone: **Scan the QR code** → fingerprint. It says "Added: …".
4. **Buzz on:** Boss OK → **Buzz when the PC asks → On**.
5. **Phone charged.** The Mac and the phone on the same Wi-Fi (not a guest network). Mac
   plugged in, and the Wi-Fi checked at the place beforehand.
6. On the Mac, press **Lock**, then go to the **Counter**. Leave Boss OK open on the phone.

From now on, every locked place asks your phone. Approve in Boss OK each time; the boss
sees it from the first step. **Type the password here instead** → `1234` always works if the
phone is not at hand.

## The demo

**1. The Counter, at a glance (0:00–1:00).** Point at SAMPLE DATA, the tabs, and "3 receipts for the boss".
- Say: "This is what the counter staff see all day. Everything here is sample data, with sample customers."

**2. Night entry (1:00–3:00).** Click **Night entry**; approve on the phone. Type two loans: name, address, amount
(650,000 and 1,200,000), item, then Enter after each. Then **Save**.
- Say: "At night we type in the day's new loans. The app gives each item its number, W-21 and on, and saves them together."

**3. Renew (3:00–4:00).** **Counter**: date `20 Oct 2026`, amount `455,000` → **Search** → ဦးအောင်ကျော် (W-8) →
**Renew** → **Collect 13,500 Ks and renew** → **Yes, money collected**.
- Say: "The app works out the interest and rounds it the shop's way, so nobody has to calculate. The receipt goes to the boss to write the new line."

**4. Redeem (4:00–5:00).** Date `20 Oct 2026`, amount `300,000` → ဒေါ်ခင်မာ (W-9) → **Redeem** →
**Collect 309,000 Ks and release item** → **Yes, money collected**.
- Say: "The customer pays and takes the item back. The loan is finished, and it stays in History."

**5. Add money (5:00–6:00).** Date `20 Oct 2026`, amount `600,000` → ဦးကျော်မင်း (W-10) → **Add money** → `200,000` →
**Pay later** → **Save: add 200,000 Ks** → **Yes, save it**.
- Say: "More money on the same item. The boss writes the new line and gives the 200,000 himself."

**6. Send to count, and the Customer screen (6:00–7:30).** Date `20 Oct 2026`, amount `1,500,000` → ကိုအောင်အောင်
(W-11) → **Redeem** → **Send to count** (not Collect). Open the **Customer screen** (header, people
icon): "Please wait while we count your money", the name and 1,545,000 Ks. Then press **Counted ✓**
on its card in the **Money to count** strip, and close the Customer screen with the same button.
- Say: "For big amounts, a second person counts the money while we serve the next customer. The customer sees only their own name and amount."

**7. The Boss screen (7:30–8:30).** **Boss screen** (header, screen icon): every receipt waiting to be written,
numbered, the newest in yellow, and "Give 200,000 Ks" on the Add money. Back on the Counter, open the
receipts (**Show**) and press **Given back** → **Yes, given back** on one.
- Say: "The boss sees every receipt waiting for him, on his own screen, and writes exactly the line it shows."

**8. Reports and the eye (8:30–9:30).** **Reports** (no lock): the totals, with some figures as dots. Press an
**eye**; approve on the phone; the figures show.
- Say: "Staff see the day's totals. The interest and the shop's own figures show only after the boss's OK."

**9. Lost receipts (9:30–11:00).** **Lost receipts** (it shows **1**: a customer due back today) → ဦးမြ's case
(W-6) → **Redeem without receipt** → tick **Proof checked on paper** → **Collect 482,500 Ks and release item** →
approve on the phone.
- Say: "When a customer loses the receipt, the shop checks the proof on paper. The boss approves, and the old receipt is no longer valid."

**10. History (11:00–12:00).** **History**; approve on the phone. Today's diary shows every payment of the demo.
Click ဦးအောင်ကျော် (W-8): its whole story, pawned on 20 Oct and renewed today.
- Say: "Every loan's whole story, day by day. Nothing can be changed here."

**11. Boss OK and the buzz (12:00–14:00).** Put the phone down with its **screen off**. **Counter**: date
`20 Oct 2026`, amount `800,000` → ဒေါ်နှင်းဝေ (W-12) → the **Special rate** switch. The Boss screen says
"Waiting for your OK on your phone". The phone **buzzes**: its notification says only "Turn on the
special rate", with no name or amount. Tap it, unlock → **Approve** → fingerprint: the switch turns on.
- Say: "The boss approves from his phone with his fingerprint, so staff never see the password. The lock screen never shows a name or an amount."

**12. The record (14:00–15:00).** **Admin** (approve) → **Change log** → **Boss's OKs only**: every approval of
the demo, with the phone and the time. Then **Lock**.
- Say: "Every OK is recorded. If the phone is lost or not at hand, 'Type the password here instead' still works on the PC."

## If something goes wrong

- **The phone doesn't react:** **Type the password here instead** → `1234`, and carry on.
  Check later: same Wi-Fi? The app open on the Mac?
- **A loan isn't found:** check the date says **20 Oct 2026**. If the sample was made on
  another day, use the date it printed.
- **Start again:** close the app, run step 1 of "Before the demo" again, then steps 2–6.
