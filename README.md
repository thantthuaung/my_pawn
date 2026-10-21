# Pawn Shop Counter App

Desktop app for the pawn shop counter. The full specification is in
[PAWN_SHOP_SPEC.md](PAWN_SHOP_SPEC.md).

Status: phase 1 (business rules in `pawnshop/calc.py` and their tests).
The full README, with running the app, building the `.exe` and backups,
comes in phase 7.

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
