# PyInstaller build file for the shop's Windows .exe. Build it on the Windows
# PC (spec section 2); the full steps come in phase 7. From this folder:
#
#     venv\Scripts\python -m pip install pyinstaller
#     venv\Scripts\python -m PyInstaller pawnshop.spec
#
# The app is then in dist\PawnShop\ (PawnShop.exe and its _internal folder).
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
        (str(UI / "fonts"), "pawnshop/ui/fonts"),  # Inter and its licence
    ],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="PawnShop", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="PawnShop")
