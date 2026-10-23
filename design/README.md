# Design reference

The approved design mockups for the pawn shop app. They were made in a web design tool, so they are HTML, not Qt. Use them as the visual target: colours, font sizes, spacing, corner radius, card style, wording and layout.

| File | Screen |
|---|---|
| mockup/counter.html | Counter (with the boss's receipt strip at the top) |
| mockup/boss_screen.html | Boss screen on the second monitor |
| mockup/night_entry.html | Night entry |
| mockup/reports.html | Reports |
| mockup/admin.html | Admin |
| mockup/lost_receipts.html | Lost receipts: the list of cases, a new case, one case (see README_LOST_RECEIPTS.md) |
| screenshots/ | Pictures of the mockups (if added) |

How to read the HTML:
- Every element's look is in its inline `style="..."`: colours, sizes, padding, radius.
- `{{name}}` marks a value filled in by code. The `<script>` at the bottom of each file has sample data and the logic behind each value.
- `<sc-if>` shows a block only in some states. `<sc-for>` repeats a block for each item.
- The names, dates and amounts are sample data, not real rules. The business rules are in PAWN_SHOP_SPEC.md, and the spec wins wherever the two differ.

Changes made after these mockups, which the app should keep:
- Header and tabs in one row, with the date and the Boss screen button on the right. The app name is in the window title.
- Shorter receipt cards, with "Given back" on the top row, and the strip capped at one row with "+n more".
- Find the loan: date and amount side by side.
- At 1280×800, "Total to collect" and the Collect button always stay visible.
- Night entry, Reports and Admin share one password (added in Phase 6).
- The History tab (not in the mockups) sits after Admin, and Lost receipts after it.
- Six tabs at 1366 wide: the tabs are a little closer (14px padding, 4px apart), and below 1500 wide the Boss screen button shows only its icon.
- Counter: the red lost-receipt boxes take the place of Total to collect, so they stay in view on a short screen.
