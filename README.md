# Pawn Shop Counter App

Desktop app for the pawn shop counter. The full specification is in
[PAWN_SHOP_SPEC.md](PAWN_SHOP_SPEC.md).

Status: phase 2 (business rules in `pawnshop/calc.py`, database in
`pawnshop/db.py` and `pawnshop/repo.py`, and their tests). The full README,
with running the app, building the `.exe` and backups, comes in phase 7.

## Set up (once)

Python **3.12** is needed on both computers.

Mac:

```
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

Windows (Command Prompt, in this folder):

```
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
```

## Run the tests

Mac: `.venv/bin/python -m pytest`

Windows: `.venv\Scripts\python -m pytest`

## Sample data

This creates a separate sample database full of test loans. It never touches
the real database, and running it again replaces the old sample.

Mac: `.venv/bin/python scripts/seed_sample_data.py`

Windows: `.venv\Scripts\python scripts\seed_sample_data.py`

The databases live in:

- Mac: `~/Library/Application Support/PawnShop/`
- Windows: `%LOCALAPPDATA%\PawnShop\`

`pawnshop.db` is the real one and `pawnshop_sample.db` is the sample.
