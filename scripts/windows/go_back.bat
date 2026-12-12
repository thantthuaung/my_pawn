<# : batch part
@echo off
setlocal
title Pawn Shop: go back to the old app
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
# Goes back to the app from before the last update_laptop.bat (WINDOWS_CHECKLIST, "Update with
# update_laptop.bat"): puts the previous shwe-tha-min and App folders back, by renaming, never
# deleting. The records (D:\PawnShop\Data) stay as they are; it says where their copy from
# before the update is, in case they need to go back too.
# Run it from D:\PawnShop (not from inside shwe-tha-min: that folder is renamed).
# Written for Windows PowerShell 5.1 (the one in Windows 11). Plain English letters only.

$ErrorActionPreference = 'Stop'
$OnWindows = [Environment]::OSVersion.Platform -eq 'Win32NT'

function P([string[]]$Parts) { [IO.Path]::Combine([string[]]$Parts) }

$Root = 'D:\PawnShop'
if ($env:PAWNSHOP_UPDATE_TEST_ROOT) { $Root = $env:PAWNSHOP_UPDATE_TEST_ROOT }  # a pretend D:\PawnShop, to test it on another computer
$Here = Split-Path -Parent $env:UPDATE_BAT
$Now = Get-Date -Format 'yyyy-MM-dd_HH-mm-ss'
$Code = P $Root, 'shwe-tha-min'
$App = P $Root, 'App'
$Data = P $Root, 'Data'
$Log = P $Root, 'Logs', "go-back-$Now.txt"
$script:LogReady = $false

function Add-LogLine([string]$Text) {
    if ($script:LogReady) { [IO.File]::AppendAllText($Log, $Text + [Environment]::NewLine) }
}

function Say([string]$Text = '', [string]$Color = 'Gray') {
    $line = '[' + (Get-Date -Format 'HH:mm:ss') + '] ' + $Text
    Write-Host $line -ForegroundColor $Color
    Add-LogLine $line
}

function Reason($Failure) {
    # the innermost message, not the 'Exception calling ... with "1" argument(s): ...' around it
    $e = $Failure.Exception
    while ($e.InnerException) { $e = $e.InnerException }
    return $e.Message
}

function Stop-GoBack([string]$Why, [string[]]$Next = @()) {
    Say ''
    Say "STOPPED: $Why" 'Red'
    foreach ($line in $Next) { Say "  $line" 'Yellow' }
    if ($script:LogReady) { Say "  Everything this script did is written in $Log" 'Yellow' }
    exit 1
}

function Same-Path([string]$A, [string]$B) {
    $x = $A.Trim().TrimEnd('\', '/')
    $y = $B.Trim().TrimEnd('\', '/')
    if ($OnWindows) { return $x -ieq $y }
    return $x -ceq $y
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
    if (Test-Path -LiteralPath $To) { Stop-GoBack "$To is there already, so $Path was not moved there." }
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
            if ($answer -match '^\s*[qQ]') { Stop-GoBack "$Path could not be renamed." @('The folders renamed so far are listed above: rename them back by hand if needed.') }
        }
    }
}

function Rename-Safely([string]$Path, [string]$NewName) {
    Move-Safely $Path (P (Split-Path -Parent $Path), $NewName)
}

Write-Host ''
Write-Host 'Pawn Shop: go back to the old app' -ForegroundColor Cyan
Write-Host '=================================' -ForegroundColor Cyan

if (-not (Test-Path -LiteralPath $Root -PathType Container)) { Stop-GoBack "$Root is not there." }
if (-not (Same-Path $Here $Root)) {
    Stop-GoBack "go_back.bat is in $Here, not in $Root." @("Copy go_back.bat into $Root, then double-click it there.")
}
New-Item -ItemType Directory -Path (Split-Path -Parent $Log) -Force | Out-Null
$script:LogReady = $true
Add-LogLine "Pawn Shop go back, started $(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') on $env:COMPUTERNAME by $env:USERNAME"

try {
    Wait-Until-App-Closed

    # The newest update's old code folder: shwe-tha-min-old-<date-time>. A shwe-tha-min-old with no
    # date and time (from an update made by hand) is left as it is.
    $olds = @(Get-ChildItem -LiteralPath $Root -Directory |
        Where-Object { $_.Name -match '^shwe-tha-min-old-(\d{4}-\d\d-\d\d_\d\d-\d\d-\d\d)$' } | Sort-Object Name -Descending)
    if ($olds.Count -eq 0) {
        Stop-GoBack "there is no shwe-tha-min-old-<date-time> folder in $($Root): nothing to go back to." `
            @('Nothing was changed.')
    }
    $old = $olds[0]
    $stamp = $old.Name.Substring('shwe-tha-min-old-'.Length)
    $when = [datetime]::ParseExact($stamp, 'yyyy-MM-dd_HH-mm-ss', $null)
    $oldApp = P $Root, "App-old-$stamp"
    $backup = P $Root, 'Backups', "Data-before-update-$stamp"
    $undoneCode = "shwe-tha-min-undone-$Now"
    $undoneApp = "App-undone-$Now"

    Say "This goes back to the app from before the update of $($when.ToString('d MMM yyyy, HH:mm')):"
    if (Test-Path -LiteralPath $Code) { Say "  rename $Code to $undoneCode" }
    Say "  rename $($old.FullName) to shwe-tha-min (with its venv)"
    if (Test-Path -LiteralPath $oldApp) {
        if (Test-Path -LiteralPath $App) { Say "  rename $App to $undoneApp" }
        Say "  rename $oldApp to App"
    } else {
        Say "  $App stays as it is: that update didn't change it (there is no App-old-$stamp)."
    }
    Say "  The records in $Data are not changed."
    Say 'Nothing is deleted.'
    Write-Host ''
    $answer = Read-Host 'Type Y and press Enter to go back (or just press Enter to stop)'
    Add-LogLine "(typed: $answer)"
    if ($answer -notmatch '^\s*[yY]') { Say 'Stopped: nothing was changed.' 'Yellow'; exit 1 }

    [Environment]::CurrentDirectory = $Root
    Set-Location -LiteralPath $Root
    if (Test-Path -LiteralPath $Code) { Rename-Safely $Code $undoneCode }
    Rename-Safely $old.FullName 'shwe-tha-min'
    $venv = P $Code, 'venv'
    $newVenv = P $Root, $undoneCode, 'venv'
    if (-not (Test-Path -LiteralPath $venv) -and (Test-Path -LiteralPath $newVenv)) {
        Move-Safely $newVenv $venv
    }
    if (Test-Path -LiteralPath $oldApp) {
        Wait-Until-App-Closed
        if (Test-Path -LiteralPath $App) { Rename-Safely $App $undoneApp }
        Rename-Safely $oldApp 'App'
    }

    Say ''
    Say "DONE. The desktop icon 'Pawn Shop (practice)' opens the old app again ($(P $App, 'PawnShop.exe'))." 'Green'
    Say ''
    Say "The records in $Data are as they are now." 'Cyan'
    Say 'The new app upgrades the records to database 21 the first time it opens them. If it did, the'
    Say 'old app will not open them: it says "This database was made by a newer version of the app".'
    Say 'Then the records must go back too, by hand:'
    if (Test-Path -LiteralPath $backup) {
        Say "  Their copy from before the update is $backup"
    } else {
        Say "  (There is no copy at $($backup): look in $(P $Root, 'Backups') for the newest Data-before-update-...)" 'Yellow'
    }
    Say '  1. Close the app.'
    Say "  2. Rename $Data to Data-not-used-$Now"
    Say "  3. Copy that Data-before-update-$stamp folder into $Root and rename the copy to Data."
    Say '  Anything done in the new app since the update is then not in the records (it stays in'
    Say "  Data-not-used-$Now). Send me the log if you are not sure: $Log"
    exit 0
} catch {
    Stop-GoBack "something went wrong: $(Reason $_)" `
        @("(at line $($_.InvocationInfo.ScriptLineNumber): $($_.InvocationInfo.Line.Trim()))",
          'The folders renamed so far are listed above.')
}
