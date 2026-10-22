# Pawn Shop Counter App

Desktop app for the pawn shop counter. The full specification is in
[PAWN_SHOP_SPEC.md](PAWN_SHOP_SPEC.md), and the approved look is in
[design/](design/README.md).

Status: phase 6 (Counter, Boss screen, Night entry, Reports and Admin, with
the password, backups and restore). Building the Windows `.exe` comes in
phase 7.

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

## The password

Night entry, Reports and Admin share **one password**. The Counter and the
Boss screen need none.

- The first time the app opens, it asks the owner to set the password (at
  least 4 letters or numbers).
- A tab locks again when you leave it or press **Lock** at the top right.
- Change it in **Admin → Password**. The change log notes every change, never
  the password itself.
- The sample database's password is **1234**.

### Forgotten password

There is no reset button in the app on purpose. On the shop PC, open Command
Prompt in this folder and run:

```
venv\Scripts\python scripts\reset_password.py
```

It asks for the new password twice (nothing shows while you type) and writes
"Password reset" in Admin → Change log. The app can stay open. On the Mac:
`venv/bin/python scripts/reset_password.py`. Add `--sample` to reset the
sample database's password instead.

## Backups

**Automatic:** the app copies the database every time Night entry is saved
and every time the app closes, into the `backups` folder next to the database
(see "Sample data" below for where that is). The newest 30 are kept; older ones
are deleted. **Admin → Backup** shows when the last one was made.

**Back up now** (Admin → Backup) copies the database to a folder you choose,
for example a USB drive, as `pawnshop_YYYY-MM-DD_HHMM.db`. The first time, it
asks for the folder; **Change folder** picks another. Do this regularly and
keep the USB drive away from the shop PC.

**Restore from a backup** (Admin → Backup → Choose backup file…) replaces all
the records with the ones in the backup file, after a check that asks first.
Before it does, it copies the current records to the `backups` folder as
`pawnshop_before_restore_….db`, so a restore can be undone by restoring that
file. The password and this computer's settings (backup folder, export folder)
stay as they were. A backup of the sample database can't be restored into the
real one.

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
are written to `pawnshop.log` (or `pawnshop_sample.log`) in the same folder,
and the automatic backups go in its `backups` folder. Admin → Backup shows the
full path of the database.

The tests never use this folder: they set `PAWNSHOP_DATA_DIR` to a temporary
folder, and a test fails at once if anything tries to write to the real one.
To try something by hand without touching your data, set it yourself first,
e.g. on the Mac `PAWNSHOP_DATA_DIR=/tmp/pawnshop-try venv/bin/python -m pawnshop.app --sample`.
(Changing `HOME` does not work for this on the Mac.)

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
