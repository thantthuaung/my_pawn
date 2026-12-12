#!/bin/zsh
# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright (c) 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
#
# Runs update_laptop.bat and go_back.bat on a pretend D:\PawnShop, on the Mac (12 Dec 2026): the
# whole update and going back, with a stand-in Python (acting as pytest, pip and PyInstaller),
# each way they stop, and once with real tests. Each case says ok or FAIL.
#
#   PWSH=/path/to/pwsh scripts/windows/check_on_mac.sh [the laptop's commit, default 4e5191b]
#
# Needs PowerShell 7 (pwsh) on the Mac; Windows has PowerShell 5.1, so this can't show
# everything (WINDOWS_CHECKLIST part 7 is the check on the laptop). The scripts come from the
# working folder, the new zip from HEAD. Nothing is written to the project folder or the shop's
# data: all of it is in a temporary folder, removed at the end.
setopt NO_NOMATCH  # a pattern that matches nothing stays as it is (so a test of it is false)
PROJECT=${0:A:h:h:h}
PWSH=${PWSH:-pwsh}
OLD=${1:-4e5191b}
WORK=$(mktemp -d -t pawnshop-update-check)
R=$WORK/PawnShop
FAILED=0
command -v $PWSH > /dev/null || { echo "No PowerShell 7 (pwsh): set PWSH=/path/to/pwsh"; exit 2; }

cat > $WORK/fake_python.sh <<EOF
#!/bin/zsh
# The venv's python.exe, standing in for pytest, PyInstaller and pip.
echo "\$@ | PYTHONPATH=\$PYTHONPATH" >> $WORK/calls.txt
if [[ "\$1" == "--version" ]]; then echo "Python 3.12.10"; exit 0; fi
if [[ "\$1 \$2" == "-m pytest" ]]; then
  if [[ -n "\$REAL_TESTS" ]]; then exec $PROJECT/venv/bin/python "\$@" tests/test_app_size.py tests/test_payment_note.py; fi
  echo "collected 6 items"
  for i in 1 2 3 4 5 6; do
    sleep 0.3
    if [[ \$i == 4 && -n "\$FAKE_TESTS_FAIL" ]]; then echo "tests/test_x.py::test_\$i FAILED   [ \$((i*100/6))%]"
    else echo "tests/test_x.py::test_\$i PASSED   [ \$((i*100/6))%]"; fi
  done
  if [[ -n "\$FAKE_TESTS_FAIL" ]]; then echo "===== 1 failed, 5 passed in 2.00s ====="; exit 1; fi
  echo "===== 6 passed in 2.00s ====="; exit 0
fi
if [[ "\$1 \$2" == "-m PyInstaller" ]]; then
  echo "INFO: building" >&2; sleep 1
  if [[ -n "\$FAKE_BUILD_FAIL" ]]; then echo "ERROR: the build failed" >&2; exit 1; fi
  mkdir -p dist/PawnShop/_internal; printf 'new exe' > dist/PawnShop/PawnShop.exe; printf 'new dll' > dist/PawnShop/_internal/new.dll
  echo "INFO: Build complete!" >&2; exit 0
fi
if [[ "\$1 \$2" == "-m pip" ]]; then
  if [[ -n "\$FAKE_PIP_FAIL" ]]; then echo "ERROR: no internet" >&2; exit 1; fi
  echo "Successfully installed"; exit 0
fi
echo "not known: \$@" >&2; exit 9
EOF
chmod +x $WORK/fake_python.sh

make_zip() {  # make_zip <zip> [top folder/]: HEAD, with the working folder's two scripts in place of the committed ones
  git -C $PROJECT archive --format=zip ${2:+--prefix=$2} -o $1 HEAD
  $PROJECT/venv/bin/python -I - $1 "$2" $PROJECT <<'PY'
import sys, zipfile
from pathlib import Path
path, prefix, project = sys.argv[1], sys.argv[2], Path(sys.argv[3])
mine = {prefix + "scripts/windows/" + n: (project / "scripts" / "windows" / n).read_bytes() for n in ("update_laptop.bat", "go_back.bat")}
with zipfile.ZipFile(path) as z:
    kept = [(info, z.read(info)) for info in z.infolist() if info.filename not in mine]
with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
    for info, data in kept:
        z.writestr(info, data)
    for name, data in mine.items():
        z.writestr(name, data)
PY
}

fresh() {  # the laptop as it is: the old code with its venv, Boss OK's file and adb, the old app, the records
  rm -rf $R; mkdir -p $R/Data/backups $WORK/tmp
  printf 'sample records' > $R/Data/pawnshop_sample.db
  printf 'the real records' > $R/Data/pawnshop.db
  printf 'an automatic backup' > $R/Data/backups/pawnshop_sample_2026-12-10.db
  mkdir -p $R/shwe-tha-min && git -C $PROJECT archive $OLD | tar -x -C $R/shwe-tha-min
  mkdir -p $R/shwe-tha-min/venv/Scripts $R/shwe-tha-min/dist $R/shwe-tha-min/tools/platform-tools
  cp $WORK/fake_python.sh $R/shwe-tha-min/venv/Scripts/python.exe
  printf 'apk' > $R/shwe-tha-min/dist/Boss-OK-0.3.0.apk
  printf 'adb' > $R/shwe-tha-min/tools/platform-tools/adb.exe
  mkdir -p $R/App/_internal $R/shwe-tha-min-old
  printf 'old exe' > $R/App/PawnShop.exe
  printf 'kept' > $R/shwe-tha-min-old/keep-me.txt
  make_zip $R/shwe-tha-min-test.zip shwe-tha-min/
  cp $PROJECT/scripts/windows/update_laptop.bat $R/update_laptop.bat
}

run() {  # run <update|go_back> [typed lines...]: as the .bat starts it; the output in $WORK/out.txt
  local bat=$R/update_laptop.bat; [[ $1 == go_back ]] && bat=$R/go_back.bat; shift
  local input=""; for line in "$@"; do input+="$line"$'\n'; done
  printf '%s' "$input" | PAWNSHOP_UPDATE_TEST_ROOT=$R TMPDIR=$WORK/tmp UPDATE_BAT=$bat PAWNSHOP_DATA_DIR=${DATA_DIR-$R/Data} \
    $PWSH -NoProfile -Command '& ([ScriptBlock]::Create([IO.File]::ReadAllText($env:UPDATE_BAT)))' > $WORK/out.txt 2>&1
  CODE=$?
}

expect() {  # expect "what" 'condition' (one string: it may have && in it)
  if eval "$2"; then echo "  ok    $1"; else echo "  FAIL  $1"; FAILED=$((FAILED + 1)); fi
}
said() { grep -qF -- "$1" $WORK/out.txt; }
app_is() { [[ "$(cat $R/App/PawnShop.exe 2>/dev/null)" == "$1" ]]; }
records_kept() { diff -r $R/Data $R/Backups/Data-before-update-* > /dev/null 2>&1; }
none() { [[ -z "$(ls -d $R/$1 2>/dev/null)" ]]; }

echo "== The whole update"
fresh; run update ""
expect "it ends with DONE" '[ $CODE -eq 0 ]'
expect "the new app is in App, the old one in App-old-<date-time>" 'app_is "new exe"'
expect "  ... the old app kept" '[ "$(cat $R/App-old-*/PawnShop.exe)" = "old exe" ]'
expect "the records copied, and not changed" 'records_kept'
expect "the venv moved over" '[ -x $R/shwe-tha-min/venv/Scripts/python.exe ]'
expect "the old code kept, renamed" '[ -f $R/shwe-tha-min-old-*/pawnshop/app.py ]'
expect "an older shwe-tha-min-old left as it is" '[ "$(cat $R/shwe-tha-min-old/keep-me.txt)" = "kept" ]'
expect "Boss OK's file and adb kept" '[ -f $R/shwe-tha-min/dist/Boss-OK-0.3.0.apk -a -f $R/shwe-tha-min/tools/platform-tools/adb.exe ]'
expect "go_back.bat put in D:\\PawnShop" '[ -f $R/go_back.bat ]'
expect "the tests run with exit_fast from the new folder" 'grep -q "pytest.*PYTHONPATH=$R/shwe-tha-min/scripts/break_checks" $WORK/calls.txt'
expect "a log of it all" '[ -n "$(grep -l '\''tests ended with exit code 0'\'' $R/Logs/update-*.txt)" ]'
expect "the checks by hand listed" 'said "Restart check"'

echo "== Going back after it"
run go_back y
expect "it ends with DONE" '[ $CODE -eq 0 ]'
expect "the old app back" 'app_is "old exe"'
expect "the old code back, with its venv" '[ -x $R/shwe-tha-min/venv/Scripts/python.exe ]'
expect "  ... the old code is $OLD" 'sh -c "git -C $PROJECT show ${OLD}:pawnshop/ui/strings.py | cmp -s - $R/shwe-tha-min/pawnshop/ui/strings.py"'
expect "the records not changed" 'records_kept'
expect "it says where the records' copy is" 'said "Their copy from before the update is"'

echo "== A test fails"
fresh; FAKE_TESTS_FAIL=1 run update ""
expect "it stops before building" 'said "the tests did not all pass"'
expect "the failed test is named" 'said "tests/test_x.py::test_4 FAILED"'
expect "the app not changed" 'app_is "old exe"'
expect "  ... and not renamed" 'none "App-old-*"'
run go_back y
expect "go_back puts the old code back, with its venv" '[ $CODE -eq 0 -a -x $R/shwe-tha-min/venv/Scripts/python.exe ]'
expect "  ... and leaves App as it is" 'said "stays as it is"'

echo "== The records setting"
fresh; DATA_DIR= run update ""
expect "missing: it stops, nothing done" 'said "PAWNSHOP_DATA_DIR is missing"'
expect "  ... no copy, nothing renamed" 'none "Backups"'
DATA_DIR=$WORK/elsewhere run update ""
expect "somewhere else: it stops" 'said "not $R/Data"'

if command -v cc > /dev/null; then
  echo "== Pawn Shop open"
  printf '#include <stdlib.h>\n#include <unistd.h>\nint main(int c, char **v) { sleep(c > 1 ? atoi(v[1]) : 6); return 0; }\n' > $WORK/wait.c
  mkdir -p $WORK/proc && cc -o $WORK/proc/PawnShop $WORK/wait.c && fresh && ($WORK/proc/PawnShop 5 &) && sleep 0.3 && run update ""
  expect "it waits until it is closed, then goes on" '[ $CODE -eq 0 ] && said "Waiting for it to close"'
fi

echo "== Several zips"
fresh; cp $R/shwe-tha-min-test.zip $R/shwe-tha-min-older.zip; touch -t 202612010900 $R/shwe-tha-min-older.zip; run update ""
expect "the newest is used, and it says which" 'said "using the newest, shwe-tha-min-test.zip"'

echo "== The package list changed"
fresh; echo "# changed" >> $R/shwe-tha-min/requirements.txt; run update ""
expect "pip installs, and it says so" '[ $CODE -eq 0 ] && said "The packages are installed"'
fresh; echo "# changed" >> $R/shwe-tha-min/requirements.txt; FAKE_PIP_FAIL=1 run update ""
expect "pip fails: it stops, the app not changed" 'said "installing the packages failed" && app_is "old exe"'

echo "== The build fails"
fresh; FAKE_BUILD_FAIL=1 run update ""
expect "it stops, the app not changed" 'said "the build failed" && app_is "old exe" && none "App-old-*"'

echo "== Other zips"
fresh; rm $R/shwe-tha-min-test.zip; make_zip $R/shwe-tha-min-flat.zip; run update ""
expect "no top folder inside: unpacked right" '[ $CODE -eq 0 -a -f $R/shwe-tha-min/pawnshop/app.py ]'
fresh; rm $R/shwe-tha-min-test.zip; (cd $WORK && echo hi > a.txt && zip -q $R/shwe-tha-min-other.zip a.txt); run update ""
expect "not the app's: it stops, nothing done" 'said "is not the app'\''s zip" && none "Backups"'
fresh; rm $R/shwe-tha-min-test.zip; head -c 5000 $PROJECT/LICENSE > $R/shwe-tha-min-broken.zip; run update ""
expect "broken: it stops, nothing done" 'said "can'\''t be read" && none "Backups"'

echo "== Other stops"
fresh; mkdir -p $WORK/Downloads; cp $R/update_laptop.bat $WORK/Downloads/
printf '' | PAWNSHOP_UPDATE_TEST_ROOT=$R TMPDIR=$WORK/tmp UPDATE_BAT=$WORK/Downloads/update_laptop.bat PAWNSHOP_DATA_DIR=$R/Data \
  $PWSH -NoProfile -Command '& ([ScriptBlock]::Create([IO.File]::ReadAllText($env:UPDATE_BAT)))' > $WORK/out.txt 2>&1
expect "the .bat not in D:\\PawnShop: it stops" 'said "Put update_laptop.bat and the zip in"'
fresh; rm -rf $R/shwe-tha-min/venv; run update ""
expect "no venv: it stops, nothing done" 'said "has no venv" && none "Backups"'
fresh; mv $R/shwe-tha-min $R/shwe-tha-min-old-2026-12-01_10-00-00; mkdir -p $R/shwe-tha-min; run update ""
expect "an earlier update stopped part way: go_back first" 'said "an earlier update stopped part way"'
fresh; chflags uchg $R/shwe-tha-min; run update "" "" "q"; chflags nouchg $R/shwe-tha-min
expect "a folder held open: Enter tries again, Q stops" 'said "could not be renamed" && [ $(grep -c "Can'\''t rename" $WORK/out.txt) -eq 2 ]'
expect "  ... the records' copy made, the records not changed" 'records_kept'
fresh; echo "old go back" > $R/go_back.bat; run update ""
expect "an older go_back.bat: renamed, and the zip's put there" '[ "$(cat $R/go_back-old-*.bat)" = "old go back" ] && cmp -s $R/go_back.bat $PROJECT/scripts/windows/go_back.bat'

echo "== go_back's own stops"
fresh; cp $PROJECT/scripts/windows/go_back.bat $R/; run go_back ""
expect "nothing to go back to: it stops" 'said "nothing to go back to"'
run update ""; run go_back ""
expect "answering No: nothing changed" 'said "nothing was changed" && app_is "new exe"'
printf '' | PAWNSHOP_UPDATE_TEST_ROOT=$R TMPDIR=$WORK/tmp UPDATE_BAT=$R/shwe-tha-min/scripts/windows/go_back.bat \
  $PWSH -NoProfile -Command '& ([ScriptBlock]::Create([IO.File]::ReadAllText($env:UPDATE_BAT)))' > $WORK/out.txt 2>&1
expect "run from inside shwe-tha-min: it stops" 'said "Copy go_back.bat into"'

echo "== With real tests (two files of them) from the zip"
fresh; REAL_TESTS=1 run update ""
expect "they pass, and it says how far all along" '[ $CODE -eq 0 ] && said "All the tests passed" && said " done (" && said " passed in "'

echo
if [[ $FAILED -eq 0 ]]; then echo "ALL OK"; rm -rf $WORK
else echo "$FAILED FAILED (the pretend laptop is kept in $WORK; the last output in $WORK/out.txt)"; fi
exit $FAILED
