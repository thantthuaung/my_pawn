# Lost receipts: design update

Replace the files in design/mockup/ with these. What changed:

- **lost_receipts.html** (new): the Lost receipts tab. It has three views:
  - the case list (Due back today / Open / Closed)
  - a new case with live "possible matches"
  - one case, with its visits, recording proof (password), redeem without receipt (password), and the closed states
- **counter.html**:
  - a "Lost receipts" tab with a badge in the header
  - a red block when the searched loan has an open lost-receipt case (sample loan B-19, U Mya)
  - a red "redeemed without the receipt" notice when an old receipt shows up for a loan closed through a case (sample loan A-22, Ko Zaw Lin)
- **admin.html**: the old "Lost receipt" section is removed. Lost receipts now live in their own tab, which is not password-locked.
- **night_entry.html, reports.html**: the header now has the Lost receipts tab.

In the app, keep the History tab (it is not in these mockups) and put "Lost receipts" after it.
The sample names, ID numbers and dates are made up.
