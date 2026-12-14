<# : batch part
@echo off
setlocal
title Pawn Shop update
set "UPDATE_BAT=%~f0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command "& ([ScriptBlock]::Create([IO.File]::ReadAllText($env:UPDATE_BAT)))"
set "CODE=%ERRORLEVEL%"
echo.
pause
exit /b %CODE%
#>

# The lines above are for cmd: they start PowerShell, which reads this whole file and skips them.
#
# Pawn Shop Counter, made by Thant Thu Aung (Teddy).
# Copyright (c) 2026 Thant Thu Aung. All rights reserved. Proprietary: see LICENSE.
#
# Updates the shop laptop from a new zip (WINDOWS_CHECKLIST, "Update with update_laptop.bat").
# Put this file and the zip in D:\PawnShop and double-click it. No admin rights needed.
# It never deletes anything: old folders are renamed with the date and time, and the records
# (D:\PawnShop\Data) are only copied, never changed. It stops at the first problem and says why.
# Everything it does is written, with times, to D:\PawnShop\Logs\update-<date-time>.txt.
# Written for Windows PowerShell 5.1 (the one in Windows 11). Plain English letters only.

$ErrorActionPreference = 'Stop'
$OnWindows = [Environment]::OSVersion.Platform -eq 'Win32NT'

function P([string[]]$Parts) { [IO.Path]::Combine([string[]]$Parts) }

$Root = 'D:\PawnShop'
if ($env:PAWNSHOP_UPDATE_TEST_ROOT) { $Root = $env:PAWNSHOP_UPDATE_TEST_ROOT }  # a pretend D:\PawnShop, to test it on another computer
$Here = Split-Path -Parent $env:UPDATE_BAT
$Stamp = Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'
$Code = P $Root, 'shwe-tha-min'
$App = P $Root, 'App'
$Data = P $Root, 'Data'
$OldCodeName = "shwe-tha-min-old-$Stamp"
$OldCode = P $Root, $OldCodeName
$OldAppName = "App-old-$Stamp"
$OldApp = P $Root, $OldAppName
$Backup = P $Root, 'Backups', "Data-before-update-$Stamp"
$Log = P $Root, 'Logs', "update-$Stamp.txt"
$Work = P ([IO.Path]::GetTempPath()), "PawnShopUpdate-$Stamp"  # the long steps' output while they run
$Py = P $Code, 'venv', 'Scripts', 'python.exe'
$Shortcut = 'Pawn Shop (practice)'
$script:LogReady = $false
$script:Stage = 'checks'
$script:Started = Get-Date

# ------------------------------------------------------------------ saying and logging

function Add-LogLine([string]$Text) {
    if ($script:LogReady) { [IO.File]::AppendAllText($Log, $Text + [Environment]::NewLine) }
}

function Say([string]$Text = '', [string]$Color = 'Gray') {
    $line = '[' + (Get-Date -Format 'HH:mm:ss') + '] ' + $Text
    Write-Host $line -ForegroundColor $Color
    Add-LogLine $line
}

function Step([string]$Text) {
    Say ''
    Say "==== $Text" 'Cyan'
}

function Size([double]$Bytes) {
    if ($Bytes -ge 1GB) { return ('{0:N1} GB' -f ($Bytes / 1GB)) }
    if ($Bytes -ge 1MB) { return ('{0:N0} MB' -f ($Bytes / 1MB)) }
    return ('{0:N0} KB' -f ($Bytes / 1KB))
}

function Took([datetime]$From) {
    $s = [int]((Get-Date) - $From).TotalSeconds
    if ($s -lt 60) { return "$s s" }
    return ('{0} min {1} s' -f [math]::Floor($s / 60), ($s % 60))
}

function How-To-Go-Back {
    if ($script:Stage -eq 'checks') {
        return @("Nothing was changed: the app and its folders are as they were.",
                 "Fix the problem above, then double-click update_laptop.bat again.")
    }
    if ($script:Stage -eq 'backup') {
        return @("Nothing was changed, apart from a copy of the records in $Backup (it can stay).",
                 "Fix the problem above, then double-click update_laptop.bat again.")
    }
    if ($script:Stage -eq 'renamed') {
        return @("The app itself is not changed: the desktop icon opens the old app, as before.",
                 "To put the old code folder back too, double-click go_back.bat in $Root.")
    }
    return @("To go back to the old app, double-click go_back.bat in $Root.",
             "It puts the old folders back by renaming them, and leaves the records in $Data as they are.")
}

function Reason($Failure) {
    # the innermost message: "End of Central Directory record could not be found.", not the
    # 'Exception calling "OpenRead" with "1" argument(s): ...' around it
    $e = $Failure.Exception
    while ($e.InnerException) { $e = $e.InnerException }
    return $e.Message
}

function Stop-Update([string]$Why, [string[]]$Next = @()) {
    Say ''
    Say "STOPPED: $Why" 'Red'
    foreach ($line in $Next) { Say "  $line" 'Yellow' }
    foreach ($line in (How-To-Go-Back)) { Say "  $line" 'Yellow' }
    if ($script:LogReady) { Say "  Everything this script did is written in $Log" 'Yellow' }
    exit 1
}

# ------------------------------------------------------------------ helpers

function Same-Path([string]$A, [string]$B) {
    $x = $A.Trim().TrimEnd('\', '/')
    $y = $B.Trim().TrimEnd('\', '/')
    if ($OnWindows) { return $x -ieq $y }
    return $x -ceq $y
}

function Relative([string]$Base, [string]$Full) {
    return $Full.Substring($Base.Length).TrimStart('\', '/')
}

function Files-In([string]$Folder) {
    return @(Get-ChildItem -LiteralPath $Folder -Recurse -File -Force)
}

function Bytes-Of($Files) {
    $sum = ($Files | Measure-Object -Property Length -Sum).Sum
    if ($sum) { return [int64]$sum }
    return [int64]0
}

function Wait-Until-App-Closed {
    if (-not (Get-Process -Name 'PawnShop' -ErrorAction SilentlyContinue)) { return }
    Say 'Pawn Shop is open. Close it with its X (it saves a backup as it closes).' 'Yellow'
    Say 'Waiting for it to close...' 'Yellow'
    $since = Get-Date
    while (Get-Process -Name 'PawnShop' -ErrorAction SilentlyContinue) {
        Start-Sleep -Seconds 2
        if (((Get-Date) - $since).TotalSeconds -ge 30) { Say 'Still waiting for Pawn Shop to close...' 'Yellow'; $since = Get-Date }
    }
    Say 'Pawn Shop is closed.' 'Green'
}

function Move-Safely([string]$Path, [string]$To) {
    # A rename (or a move on the same drive), tried again for as long as something holds the
    # folder open. Never onto something that is there already: nothing is ever merged or replaced.
    if (Test-Path -LiteralPath $To) { Stop-Update "$To is there already, so $Path was not moved there." }
    while ($true) {
        try {
            Move-Item -LiteralPath $Path -Destination $To
            Say "Renamed $Path to $To" 'Green'
            return
        } catch {
            Say "Can't rename $Path yet: $(Reason $_)" 'Yellow'
            Say 'Close anything open in that folder (File Explorer, Command Prompt, VS Code, the app),' 'Yellow'
            Say 'then press Enter here to try again. Or type Q and press Enter to stop.' 'Yellow'
            $answer = Read-Host
            Add-LogLine "(typed: $answer)"
            if ($answer -match '^\s*[qQ]') { Stop-Update "$Path could not be renamed." }
        }
    }
}

function Rename-Safely([string]$Path, [string]$NewName) {
    Move-Safely $Path (P (Split-Path -Parent $Path), $NewName)
}

function Copy-Folder([string]$From, [string]$To, [string]$What) {
    $files = Files-In $From
    $total = Bytes-Of $files
    Say "Copying $What ($($files.Count) files, $(Size $total)) to $To"
    New-Item -ItemType Directory -Path $To -Force | Out-Null
    foreach ($folder in @(Get-ChildItem -LiteralPath $From -Recurse -Directory -Force)) {
        New-Item -ItemType Directory -Path (P $To, (Relative $From $folder.FullName)) -Force | Out-Null
    }
    $done = 0; $bytes = [int64]0; $last = Get-Date
    foreach ($file in $files) {
        [IO.File]::Copy($file.FullName, (P $To, (Relative $From $file.FullName)), $false)  # never over a file
        $done++; $bytes += $file.Length
        if (((Get-Date) - $last).TotalSeconds -ge 5) {
            Say "  ... $done of $($files.Count) files ($(Size $bytes) of $(Size $total))"
            $last = Get-Date
        }
    }
    $copied = Files-In $To
    if ($copied.Count -ne $files.Count -or (Bytes-Of $copied) -ne $total) {
        Stop-Update "the copy of $What in $To is not complete ($($copied.Count) of $($files.Count) files)."
    }
    Say "  Copied: $($files.Count) files, $(Size $total)." 'Green'
}

function Read-Shared([string]$Path) {
    # what a running program has written so far (the file is still open for writing)
    # If Windows ever refuses (the file held by the program), this time's progress line is skipped.
    try {
        if (-not (Test-Path -LiteralPath $Path)) { return '' }
        $stream = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite)
        try { return (New-Object IO.StreamReader($stream)).ReadToEnd() } finally { $stream.Dispose() }
    } catch { return '' }
}

function Last-Line([string]$Text) {
    $lines = @($Text -split "`r?`n" | Where-Object { $_.Trim() -ne '' })
    if ($lines.Count -eq 0) { return '' }
    $line = $lines[$lines.Count - 1].Trim()
    if ($line.Length -gt 110) { $line = $line.Substring(0, 110) + '...' }
    return $line
}

function Run-Long([string]$What, [string[]]$Arguments, [string]$Kind = 'other') {
    # Runs the venv's Python in the code folder and says how it is going every 15 seconds, so it
    # never looks stuck. Its whole output goes into the log when it ends. Returns its exit code.
    $out = P $Work, "$What-output.txt"
    $err = P $Work, "$What-errors.txt"
    Say "Running: python $($Arguments -join ' ')"
    $process = Start-Process -FilePath $Py -ArgumentList $Arguments -WorkingDirectory $Code -NoNewWindow -PassThru `
        -RedirectStandardOutput $out -RedirectStandardError $err
    $null = $process.Handle  # Windows PowerShell 5.1 keeps the exit code only with this
    $began = Get-Date; $lastSaid = Get-Date; $failedSeen = @()
    while (-not $process.HasExited) {
        Start-Sleep -Seconds 2
        $text = Read-Shared $out
        if ($Kind -eq 'tests') {
            foreach ($m in [regex]::Matches($text, '(?m)^(\S+::\S+) (FAILED|ERROR)\b')) {
                $name = $m.Groups[1].Value + ' ' + $m.Groups[2].Value
                if ($failedSeen -notcontains $name) { $failedSeen += $name; Say "  $name" 'Red' }
            }
        }
        if (((Get-Date) - $lastSaid).TotalSeconds -ge 15) {
            if ($Kind -eq 'tests') {
                $all = 0
                if ($text -match 'collected (\d+) item') { $all = [int]$Matches[1] }
                $done = [regex]::Matches($text, '(?m) (PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS) +\[ *\d+%\]').Count
                if ($all -eq 0) { Say "  Tests: finding them... ($(Took $began) so far)" }
                else {
                    $done = [math]::Min($done, $all)
                    Say ("  Tests: {0} of {1} done ({2}%), {3} failed, {4} so far" -f $done, $all, [math]::Floor(100 * $done / $all), $failedSeen.Count, (Took $began))
                }
            } else {
                $latest = Last-Line ((Read-Shared $err) + "`n" + $text)
                Say "  Still running ($(Took $began)): $latest"
            }
            $lastSaid = Get-Date
        }
    }
    $process.WaitForExit()
    $exitCode = $process.ExitCode
    Add-LogLine "---------- $What, its output ----------"
    Add-LogLine (Read-Shared $out)
    Add-LogLine "---------- $What, its messages ----------"
    Add-LogLine (Read-Shared $err)
    Add-LogLine "---------- $What ended with exit code $exitCode, after $(Took $began) ----------"
    if ($Kind -eq 'tests') {
        $summary = Last-Line ((Read-Shared $out) -split "`r?`n" | Where-Object { $_ -match '^=+ .* in [\d.]+s' } | Select-Object -Last 1)
        if ($summary) { Say "  $($summary.Trim('= '))" }
    }
    return $exitCode
}

# ------------------------------------------------------------------ a. checks

Write-Host ''
Write-Host 'Pawn Shop update' -ForegroundColor Cyan
Write-Host '================' -ForegroundColor Cyan

if (-not (Test-Path -LiteralPath $Root -PathType Container)) {
    Stop-Update "$Root is not there." @("This script updates the shop laptop, where the app is in $Root.")
}
if (-not (Same-Path $Here $Root)) {
    Stop-Update "update_laptop.bat is in $Here, not in $Root." @("Put update_laptop.bat and the zip in $Root, then double-click it there.")
}
New-Item -ItemType Directory -Path (Split-Path -Parent $Log) -Force | Out-Null
$script:LogReady = $true
Add-LogLine "Pawn Shop update, started $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') on $env:COMPUTERNAME by $env:USERNAME"
Add-LogLine "PowerShell $($PSVersionTable.PSVersion), $([Environment]::OSVersion.VersionString)"

try {
    Step 'a. Checks'

    $setting = $env:PAWNSHOP_DATA_DIR
    if (-not $setting) {
        $saved = $null
        if ($OnWindows) {
            $saved = [Environment]::GetEnvironmentVariable('PAWNSHOP_DATA_DIR', 'Machine')
            if (-not $saved) { $saved = [Environment]::GetEnvironmentVariable('PAWNSHOP_DATA_DIR', 'User') }
        }
        if ($saved) {
            Stop-Update "the records setting PAWNSHOP_DATA_DIR is set ($saved), but Windows hasn't passed it on yet." `
                @('Sign out of Windows and sign in again, then double-click update_laptop.bat again.')
        }
        Stop-Update 'the records setting PAWNSHOP_DATA_DIR is missing.' `
            @("It must say $Data (WINDOWS_CHECKLIST step 2), or the app would open other records.")
    }
    if (-not (Same-Path $setting $Data)) {
        Stop-Update "the records setting PAWNSHOP_DATA_DIR is $setting, not $Data." @('Check it with the shop before changing anything.')
    }
    if (-not (Test-Path -LiteralPath $Data -PathType Container)) { Stop-Update "the records folder $Data is not there." }
    Say "Records setting: PAWNSHOP_DATA_DIR = $setting (right)." 'Green'

    Wait-Until-App-Closed
    Say 'Pawn Shop is not open (right).' 'Green'

    $zips = @(Get-ChildItem -LiteralPath $Root -File | Where-Object { $_.Name -like 'shwe-tha-min*.zip' } | Sort-Object LastWriteTime -Descending)
    if ($zips.Count -eq 0) { Stop-Update "there is no shwe-tha-min zip in $Root." @("Copy the zip into $Root, next to update_laptop.bat.") }
    $zip = $zips[0]
    if ($zips.Count -gt 1) {
        Say "$($zips.Count) zips in $($Root): using the newest, $($zip.Name) ($($zip.LastWriteTime.ToString('d MMM yyyy HH:mm'))). Not used:" 'Yellow'
        foreach ($other in ($zips | Select-Object -Skip 1)) { Say "  $($other.Name) ($($other.LastWriteTime.ToString('d MMM yyyy HH:mm')))" 'Yellow' }
    } else {
        Say "The zip: $($zip.Name) ($(Size $zip.Length))."
    }
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    try { $archive = [IO.Compression.ZipFile]::OpenRead($zip.FullName) }
    catch { Stop-Update "the zip $($zip.Name) can't be read: $(Reason $_)" @('Copy it to the laptop again.') }
    try {
        $names = @($archive.Entries | ForEach-Object { $_.FullName -replace '\\', '/' })
        $appPy = $names | Where-Object { $_ -match '(^|/)pawnshop/app\.py$' } | Select-Object -First 1
        if (-not $appPy) { Stop-Update "$($zip.Name) is not the app's zip: it has no pawnshop/app.py." }
        $Prefix = $appPy.Substring(0, $appPy.Length - 'pawnshop/app.py'.Length)  # its top folder, or nothing
        foreach ($need in 'requirements.txt', 'requirements-build.txt', 'pawnshop.spec', 'tests/conftest.py', 'scripts/windows/go_back.bat') {
            if ($names -notcontains ($Prefix + $need)) { Stop-Update "$($zip.Name) has no $need." }
        }
        if ($names | Where-Object { ($_ -split '/') -contains '..' }) { Stop-Update "$($zip.Name) has a file outside its folder." }
        $unpacked = [int64]0
        foreach ($entry in $archive.Entries) { $unpacked += $entry.Length }
    } finally { $archive.Dispose() }
    if ($Prefix) { Say "Inside the zip, the app is in its folder $($Prefix.TrimEnd('/'))." }
    Say "The zip is the app's ($($names.Count) entries, $(Size $unpacked) unpacked)." 'Green'

    if (-not (Test-Path -LiteralPath $Code -PathType Container)) {
        Stop-Update "$Code is not there." @('This script updates an app that is set up already (WINDOWS_CHECKLIST steps 1 to 3).')
    }
    if (-not (Test-Path -LiteralPath $Py)) {
        $lastOld = @(Get-ChildItem -LiteralPath $Root -Directory |
            Where-Object { $_.Name -match '^shwe-tha-min-old-\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d$' } | Sort-Object Name -Descending) | Select-Object -First 1
        if ($lastOld -and (Test-Path -LiteralPath (P $lastOld.FullName, 'venv'))) {
            Stop-Update "$Code has no venv: an earlier update stopped part way (the venv is still in $($lastOld.Name))." `
                @("Double-click go_back.bat in $Root first, then double-click update_laptop.bat again.")
        }
        Stop-Update "$Code has no venv (venv\Scripts\python.exe)." @('Make it as in WINDOWS_CHECKLIST step 3 (py -3.12 -m venv venv, then pip install).')
    }
    Say "The code folder $Code has its venv (right)." 'Green'

    $dataBytes = Bytes-Of (Files-In $Data)
    $needed = $dataBytes + $unpacked + 1.5GB  # the copy of the records, the new code, and the build
    $drive = New-Object IO.DriveInfo ([IO.Path]::GetPathRoot($Root))
    if ($drive.AvailableFreeSpace -lt $needed) {
        Stop-Update "not enough free space on $($drive.Name) ($(Size $drive.AvailableFreeSpace) free, about $(Size $needed) needed)." `
            @("Make room on $($drive.Name), for example by moving old shwe-tha-min-old-... and App-old-... folders to a USB drive once you are sure you don't need them.")
    }
    Say "Free space on $($drive.Name): $(Size $drive.AvailableFreeSpace) (about $(Size $needed) needed)." 'Green'

    Say ''
    Say 'Everything is ready. The update will:'
    Say "  b. copy the records $Data to $Backup"
    Say "  c. rename $Code to $OldCodeName"
    Say "  d. unpack $($zip.Name) into a new $Code"
    Say '  e. move the venv over (and install packages if the list changed)'
    Say '  f. run all the tests (this takes a while: about half an hour)'
    Say "  g. build the app, rename $App to $OldAppName, and put the new app in $App"
    Say "  h. make the desktop icon '$Shortcut'"
    Say "  i. keep Boss OK's file and adb from the old folder"
    Say 'Nothing is deleted. The records are copied, never changed.'
    Write-Host ''
    $null = Read-Host 'Press Enter to start (or close this window to stop)'
    Add-LogLine '(Enter pressed: started)'
    New-Item -ItemType Directory -Path $Work -Force | Out-Null

    # -------------------------------------------------------------- b. the records, copied
    $script:Stage = 'backup'
    Step "b. A copy of the records ($Data)"
    $began = Get-Date
    Copy-Folder $Data $Backup 'the records'
    Say "The records are copied to $Backup ($(Took $began))." 'Green'

    # -------------------------------------------------------------- c. the old code folder, renamed
    Step 'c. The old code folder'
    [Environment]::CurrentDirectory = $Root
    Set-Location -LiteralPath $Root
    Rename-Safely $Code $OldCodeName
    $script:Stage = 'renamed'

    # -------------------------------------------------------------- d. the new code, unpacked
    Step "d. Unpacking $($zip.Name)"
    $began = Get-Date
    New-Item -ItemType Directory -Path $Code | Out-Null
    $archive = [IO.Compression.ZipFile]::OpenRead($zip.FullName)
    try {
        $files = 0; $last = Get-Date
        foreach ($entry in $archive.Entries) {
            $name = $entry.FullName -replace '\\', '/'
            if (-not $name.StartsWith($Prefix)) { continue }
            $parts = @($name.Substring($Prefix.Length) -split '/' | Where-Object { $_ -ne '' })
            if ($parts.Count -eq 0) { continue }
            $target = P (@($Code) + $parts)
            if ($name.EndsWith('/')) { New-Item -ItemType Directory -Path $target -Force | Out-Null; continue }
            New-Item -ItemType Directory -Path (Split-Path -Parent $target) -Force | Out-Null
            [IO.Compression.ZipFileExtensions]::ExtractToFile($entry, $target, $false)
            $files++
            if (((Get-Date) - $last).TotalSeconds -ge 5) { Say "  ... $files files"; $last = Get-Date }
        }
    } finally { $archive.Dispose() }
    if (-not (Test-Path -LiteralPath (P $Code, 'pawnshop', 'app.py'))) { Stop-Update "the new $Code has no pawnshop\app.py after unpacking." }
    Say "Unpacked $files files into $Code ($(Took $began))." 'Green'
    $goBack = P $Root, 'go_back.bat'
    $newGoBack = P $Code, 'scripts', 'windows', 'go_back.bat'
    if ((Test-Path -LiteralPath $goBack) -and ([IO.File]::ReadAllText($goBack) -ne [IO.File]::ReadAllText($newGoBack))) {
        Rename-Item -LiteralPath $goBack -NewName "go_back-old-$Stamp.bat"
        Say "The older go_back.bat in $Root is now go_back-old-$Stamp.bat."
    }
    if (-not (Test-Path -LiteralPath $goBack)) {
        Copy-Item -LiteralPath $newGoBack -Destination $goBack
        Say "go_back.bat (the zip's) is in $Root, to go back if ever needed."
    }

    # -------------------------------------------------------------- e. the venv
    Step 'e. The venv (the app''s Python and packages)'
    Move-Safely (P $OldCode, 'venv') (P $Code, 'venv')
    # Its version. Not through PowerShell's 2>&1: with 'Stop', Windows PowerShell 5.1 makes a stop of any
    # line a program writes to its error output.
    $ErrorActionPreference = 'Continue'
    $version = (& $Py --version | Out-String).Trim()
    $ErrorActionPreference = 'Stop'
    Say "Its Python: $version"
    if (-not $version) {
        Stop-Update "the venv's Python doesn't start." @('Is Python 3.12 still installed on C: (WINDOWS_CHECKLIST step 1)?')
    }
    if ($version -notmatch 'Python 3\.12') { Stop-Update "the venv's Python is not 3.12 ($version)." }
    $env:PYTHONIOENCODING = 'utf-8'
    $env:PYTHONUNBUFFERED = '1'
    $env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
    $changed = @()
    foreach ($list in 'requirements.txt', 'requirements-build.txt') {
        $before = ''; $now = ''
        if (Test-Path -LiteralPath (P $OldCode, $list)) { $before = [IO.File]::ReadAllText((P $OldCode, $list)) -replace "`r`n", "`n" }
        if (Test-Path -LiteralPath (P $Code, $list)) { $now = [IO.File]::ReadAllText((P $Code, $list)) -replace "`r`n", "`n" }
        if ($before -ne $now) { $changed += $list }
    }
    if ($changed.Count -gt 0) {
        Say "The package list changed ($($changed -join ', ')): installing the packages. This needs the internet." 'Yellow'
        $exitCode = Run-Long 'pip' @('-m', 'pip', 'install', '-r', 'requirements-build.txt')
        if ($exitCode -ne 0) {
            Stop-Update "installing the packages failed (pip ended with $exitCode)." @('Check that the laptop is on the internet, then go back and run update_laptop.bat again.')
        }
        Say 'The packages are installed.' 'Green'
    } else {
        Say 'The package list is the same as before: nothing to install.' 'Green'
    }

    # -------------------------------------------------------------- f. the tests
    Step 'f. All the tests (about half an hour; the window shows how far they are)'
    $began = Get-Date
    $keptPath = $env:PYTHONPATH
    $env:PYTHONPATH = P $Code, 'scripts', 'break_checks'  # exit_fast: the run ends as soon as its summary is written
    try { $exitCode = Run-Long 'tests' @('-m', 'pytest', '-p', 'exit_fast', '-p', 'no:cacheprovider', '-v', '-rfE') 'tests' }
    finally { $env:PYTHONPATH = $keptPath }
    if ($exitCode -ne 0) {
        Stop-Update "the tests did not all pass (pytest ended with $exitCode). Nothing was built." `
            @("The failed tests are listed above and in the log. Send me $Log.")
    }
    Say "All the tests passed ($(Took $began))." 'Green'

    # -------------------------------------------------------------- g. the build
    Step 'g. Building the app (a few minutes)'
    $began = Get-Date
    $exitCode = Run-Long 'build' @('-m', 'PyInstaller', 'pawnshop.spec', '--noconfirm')
    $built = P $Code, 'dist', 'PawnShop'
    if ($exitCode -ne 0 -or -not (Test-Path -LiteralPath (P $built, 'PawnShop.exe'))) {
        Stop-Update "the build failed (PyInstaller ended with $exitCode). The app was not changed." @("Send me $Log.")
    }
    Say "Built: $built ($(Took $began))." 'Green'
    Wait-Until-App-Closed
    if (Test-Path -LiteralPath $App) { Rename-Safely $App $OldAppName }
    $script:Stage = 'app'
    Copy-Folder $built $App 'the new app'
    if (-not (Test-Path -LiteralPath (P $App, 'PawnShop.exe'))) { Stop-Update "$App has no PawnShop.exe after copying." }
    Say "The new app is in $App." 'Green'

    # -------------------------------------------------------------- h. the desktop icon
    Step "h. The desktop icon '$Shortcut'"
    $exe = P $App, 'PawnShop.exe'
    if ($OnWindows) {
        $desktop = [Environment]::GetFolderPath('Desktop')
        $link = P $desktop, "$Shortcut.lnk"
        $made = (New-Object -ComObject WScript.Shell).CreateShortcut($link)
        $made.TargetPath = $exe
        $made.Arguments = '--sample'
        $made.WorkingDirectory = $App
        $made.IconLocation = "$exe,0"
        $made.Description = 'Pawn Shop with the sample records, for practice'
        $made.Save()
        Say "Made $link" 'Green'
        Say "  It opens ""$exe"" --sample, starting in $App, with the app's own icon."
        $shared = P ([Environment]::GetFolderPath('CommonDesktopDirectory')), "$Shortcut.lnk"
        if (Test-Path -LiteralPath $shared) { Say "  There is also one on the shared Desktop ($shared): left as it is." 'Yellow' }
    } else {
        Say 'Not on Windows (a test run): no desktop icon made.' 'Yellow'
    }

    # -------------------------------------------------------------- i. Boss OK's file and adb
    Step "i. Boss OK's file and adb"
    $oldDist = P $OldCode, 'dist'
    $apks = @()
    if (Test-Path -LiteralPath $oldDist) { $apks = @(Get-ChildItem -LiteralPath $oldDist -File | Where-Object { $_.Name -like 'boss-ok-*.apk' }) }
    foreach ($apk in $apks) {
        $target = P $Code, 'dist', $apk.Name
        if (Test-Path -LiteralPath $target) { Say "  $($apk.Name) is in the new folder already." }
        else { Copy-Item -LiteralPath $apk.FullName -Destination $target; Say "  Copied $($apk.Name) into $(P $Code, 'dist')" 'Green' }
    }
    if ($apks.Count -eq 0) { Say "  No Boss OK file (dist\Boss-OK-*.apk) in the old folder." }
    $oldTools = P $OldCode, 'tools', 'platform-tools'
    $newTools = P $Code, 'tools', 'platform-tools'
    if (Test-Path -LiteralPath $newTools) { Say '  adb (tools\platform-tools) is in the new folder already.' }
    elseif (Test-Path -LiteralPath $oldTools) { Copy-Folder $oldTools $newTools 'adb (tools\platform-tools)' }
    else { Say '  No adb (tools\platform-tools) in the old folder.' }

    # -------------------------------------------------------------- j. done
    Say ''
    Say "DONE in $(Took $script:Started). The new app is in $App." 'Green'
    Say "  The records:     $Data (not changed; the app upgrades them the first time it opens them)"
    Say "  Their copy:      $Backup"
    Say "  The old code:    $OldCode"
    if (Test-Path -LiteralPath $OldApp) { Say "  The old app:     $OldApp" }
    Say "  To go back:      double-click go_back.bat in $Root"
    Say "  This log:        $Log"
    Say ''
    Say 'Now check by hand (WINDOWS_CHECKLIST part 4 has each one in full):' 'Cyan'
    Say "  1. Open '$Shortcut' on the desktop: SAMPLE DATA at the top, and nothing cut off."
    Say '  2. The first tab (Counter) shows its whole Burmese name, at Fit to screen and at 80%.'
    Say '  3. Burmese check ("Burmese words"): the tabs, the four choices in 3 - Collect and the red'
    Say '     overdue label are in Burmese, nothing cut off at the top or the bottom. Admin > Screens >'
    Say '     Words > English, close and open: all English. Then Burmese again, close and open.'
    Say '  4. Restart check ("Other sizes, and the app starting again by itself"): with a loan open'
    Say '     on the Counter, Admin > Screens > 80% says "Finish these first". Next customer, open the'
    Say '     Boss screen, then 80% again > Yes: the app opens again by itself with "Size changed to'
    Say '     80%", SAMPLE DATA, the Boss screen back. Then Fit to screen again. If it does not open'
    Say "     again by itself, open it from the desktop icon and send $(P $Data, 'pawnshop_sample.log')."
    Say '  5. Counter: pick a loan: its item number shows at once. Redeem says "... marked Done,'
    Say '     then fetch the item". Type a note in 3 - Collect, collect: History shows the note.'
    Say '  6. Reports: the two forfeit lists are hidden until the eye and the password 1234.'
    Say "  7. Boss OK on the boss's phone connects again (if a phone is set up)."
    Say "  8. Close the app with its X: a new file is in $(P $Data, 'backups')."
    Say "  9. One copy at a time: with the app open (also minimized), double-click '$Shortcut' again:"
    Say '     no second app, the open one comes to the front.'
    exit 0
} catch {
    Stop-Update "something went wrong: $(Reason $_)" @("(at line $($_.InvocationInfo.ScriptLineNumber): $($_.InvocationInfo.Line.Trim()))")
}
