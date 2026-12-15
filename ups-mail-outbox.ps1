<#
.SYNOPSIS
    Sends the UPS power-event mails that ups-watch.ps1 queued in its outbox.

.DESCRIPTION
    Created 2026-12-15 UTC. Needed because ups-watch.ps1 on ImageBeast runs as
    SYSTEM, and the iCloud credential used by Send-FleetMail.ps1 is DPAPI-encrypted
    to one Windows user, so SYSTEM cannot read it. ups-watch.ps1 queues each message
    as a .json file in C:\ProgramData\ups-watch\outbox and starts the Scheduled Task
    "UPS-Mail-<COMPUTERNAME>", which runs THIS script as the credential's owner.

    Sent messages are moved to outbox\sent (not deleted); failures stay in outbox and
    are retried the next time this runs.

    Keep this file plain ASCII (PowerShell 5.1 mis-decodes BOM-less UTF-8).
#>
$ErrorActionPreference = "Continue"

$outbox  = Join-Path $env:ProgramData "ups-watch\outbox"
$sentDir = Join-Path $outbox "sent"
$log     = Join-Path $env:ProgramData "ups-watch\ups-mail-outbox.log"
$mailLib = Join-Path $PSScriptRoot "$env:COMPUTERNAME\Send-FleetMail.ps1"

# A log write must never abort a send: two senders appending at once can collide.
function Log([string]$m) {
    try { Add-Content -Path $log -Value ("{0}Z  {1}" -f (Get-Date).ToUniversalTime().ToString("yyyy-MM-dd HH:mm:ss"), $m) -ErrorAction Stop } catch { }
}

if (-not (Test-Path $outbox)) { exit 0 }
if (-not (Test-Path $mailLib)) { Log "no $mailLib - cannot send"; exit 1 }
. $mailLib

if (-not (Test-Path $sentDir)) { New-Item -ItemType Directory -Path $sentDir -Force | Out-Null }

# One sender at a time. Without this, two overlapping runs (the task plus a console
# test, or ups-watch firing twice) both read the same queued file and both send it:
# seen 2026-12-15 on ImageBeast, 3 mails for 2 messages. An exclusive file lock works
# across sessions and accounts, which a Local mutex does not. A waiting sender takes
# the lock after the holder finishes and drains whatever is still queued, so it finds
# nothing already sent. Gives up after 15s, leaving the files queued for the next run.
$lockPath   = Join-Path $env:ProgramData "ups-watch\outbox.lock"
$lockStream = $null
for ($i = 0; $i -lt 30 -and -not $lockStream; $i++) {
    try {
        $lockStream = [System.IO.File]::Open($lockPath, [System.IO.FileMode]::OpenOrCreate,
            [System.IO.FileAccess]::ReadWrite, [System.IO.FileShare]::None)
    } catch { Start-Sleep -Milliseconds 500 }
}
if (-not $lockStream) { Log "another sender held the lock for 15s - leaving the queue for the next run"; exit 0 }

try {
foreach ($f in (Get-ChildItem -Path $outbox -Filter *.json -File | Sort-Object Name)) {
    try {
        $m = Get-Content -Path $f.FullName -Raw | ConvertFrom-Json
        # 3>&1 folds Send-FleetMail's Write-Warning (its stated reason for a failure)
        # into the result, so the log says WHY and not just "failed".
        $res = @(Send-FleetMail -Subject $m.Subject -Body $m.Body 3>&1)
        $ok  = ($res.Count -gt 0) -and ($res[-1] -is [bool]) -and [bool]$res[-1]
        if ($ok) {
            Move-Item -Path $f.FullName -Destination $sentDir -Force
            Log "sent: $($m.Subject)"
        } else {
            $why = (@($res | Where-Object { $_ -isnot [bool] } | ForEach-Object { "$_".Trim() }) -join " | ")
            Log "FAILED ($why), left in outbox: $($m.Subject)"
        }
    } catch {
        Log "ERROR on $($f.Name): $($_.Exception.Message)"
    }
}
} finally {
    $lockStream.Close()
}
