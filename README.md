# Pawn Shop Counter App

Desktop app for the pawn shop counter. The full specification is in
[PAWN_SHOP_SPEC.md](PAWN_SHOP_SPEC.md), and the approved look is in
[design/](design/README.md).

Status: phase 5 (Counter, Boss screen, Night entry and Reports). Night entry
and Reports are not locked yet; the password comes with Admin in phase 6. The
full README, with building the `.exe` and backups, comes in phase 7.

## Set up (once)

Python **3.12** is needed on both computers. The virtual environment folder is
called `venv` (no dot in front, see "Mac: Qt cannot start" below).

Mac:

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

With the sample data (safe to try anything):

- Mac: `venv/bin/python -m pawnshop.app --sample`
- Windows: `venv\Scripts\python -m pawnshop.app --sample`

With the real database: the same command without `--sample`.

The Boss screen opens full screen on a second monitor if one is connected.
Otherwise press **Boss screen** at the top right. **F11** switches it between
full screen and a window.

**Hide** folds the receipts for the boss into one slim bar, "3 receipts for
the boss · Show", and clicking the bar opens the list again. A short window
(less than about 970 pixels tall, e.g. 1280×800) starts with the bar, so the
search and the customer cards fit; a tall window starts with the full list.

## Reports and Excel

Reports shows today's figures; **Change date** shows another day. The two
forfeit lists always count from today. **Export to Excel** asks where to save
(the Documents folder at first, then the folder used last time) and writes one
file with two sheets:

- **Day report**: the day's figures, every payment with a totals row, the new
  loans and the two forfeit lists. It prints on one page width.
- **All loans**: every loan, with filters on the heading row.

Amounts and dates are real numbers and dates in Excel, so they can be added up
and sorted. If saving fails because the file is open in Excel, close it and
export again. A file from the sample database is named `pawnshop_SAMPLE_report_…`
and says SAMPLE DATA at the top.

## Fonts

The app uses the Inter font, bundled in `pawnshop/ui/fonts/` with its licence
(SIL Open Font License 1.1, which allows it to be shipped with the app).
`pawnshop.spec` copies the fonts into the Windows build. Inter has no Burmese
letters, so Burmese names use Myanmar Text on Windows and Myanmar Sangam MN on
the Mac.

## Run the tests

Mac: `venv/bin/python -m pytest`

Windows: `venv\Scripts\python -m pytest`

The screen tests draw the windows off screen, so no window opens.

## Sample data

This creates a separate sample database full of test loans. It never touches
the real database, and running it again replaces the old sample.

Mac: `venv/bin/python scripts/seed_sample_data.py`

Windows: `venv\Scripts\python scripts\seed_sample_data.py`

The databases live in:

- Mac: `~/Library/Application Support/PawnShop/`
- Windows: `%LOCALAPPDATA%\PawnShop\`

`pawnshop.db` is the real one and `pawnshop_sample.db` is the sample. Errors
are written to `pawnshop.log` (or `pawnshop_sample.log`) in the same folder.

Night entry keeps the list that is not saved yet in
`pawnshop_night_draft.json` in the same folder, rewritten every time a loan is
added or removed. If the app closes, crashes or loses power, the list comes back
the next time it opens. The file is deleted when the list is saved.

## Mac: Qt cannot start

If you see `Could not find the Qt platform plugin "cocoa"` (or "offscreen"),
macOS has marked the library files as hidden, and Qt skips hidden files.
On this Mac it kept happening to everything inside folders whose name starts
with a dot, which is why the environment is `venv`, not `.venv`. To check and fix:

```
find venv -flags +hidden | wc -l      # should be 0
chflags -R nohidden venv
```
