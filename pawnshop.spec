# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright © 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
# PyInstaller build file for the shop's Windows app. Build it on the Windows PC
# (spec section 2): the step-by-step guide is in README.md, "Build the Windows
# app". In short, from this folder:
#
#     venv\Scripts\python -m pip install -r requirements-build.txt
#     venv\Scripts\python -m PyInstaller pawnshop.spec --noconfirm
#
# The app is then in dist\PawnShop\: PawnShop.exe and its _internal folder,
# which must stay together.
from pathlib import Path

ROOT = Path(SPECPATH)
UI = ROOT / "pawnshop" / "ui"

a = Analysis(
    [str(ROOT / "pawnshop" / "app.py")],
    pathex=[str(ROOT)],
    # Files the app reads at run time. pawnshop/app.py finds them next to the
    # pawnshop.ui package, so they keep the same folders inside the build.
    datas=[
        (str(UI / "theme.qss"), "pawnshop/ui"),
        (str(UI / "fonts"), "pawnshop/ui/fonts"),  # Inter and Noto Sans Myanmar, with their licences
    ],
    # Not used by the app: leaving them out makes the build smaller.
    excludes=["tkinter", "pytest", "_pytest", "pip", "setuptools"],
)
pyz = PYZ(a.pure)
# No UPX compression: compressed .exe files are often flagged by antivirus programs.
# version_info.txt: the .exe's file properties (name, version, author, copyright).
exe = EXE(
    pyz, a.scripts, [], exclude_binaries=True, name="PawnShop", console=False, upx=False,
    version=str(ROOT / "version_info.txt"),
)
coll = COLLECT(exe, a.binaries, a.datas, name="PawnShop", upx=False)
