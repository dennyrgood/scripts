#!/usr/bin/env bash
# restart-checkers.sh -- restart the "Fleet Checker" task on the Windows checkers
# over SSH, so they load a changed Status/config.py. Created 2026-11-30.
#
# Usage: Status/restart-checkers.sh [--check] [host ...]
#   --check   report only; restart nothing
#   host      default: amsterdamdesktop chatworkhorse
#
# Run after `git pull` on those boxes. A box whose config.py differs from the copy
# here is left alone. Boxes are done one at a time, and the run stops at the first
# failure, so the other checker keeps going.
set -euo pipefail

CHECK='$false'
if [ "${1:-}" = "--check" ]; then CHECK='$true'; shift; fi
[ $# -gt 0 ] || set -- amsterdamdesktop chatworkhorse

EXPECTED="$(git -C "$(dirname "$0")" hash-object config.py)"

# Runs on the Windows box (PowerShell 5.1: keep it ASCII). @() around every
# Get-Checker call: a single process object has no .Count there.
REMOTE="$(cat <<'PS'
$ProgressPreference = "SilentlyContinue"
$ErrorActionPreference = "Stop"
$name = "Fleet Checker"
function Get-Checker { Get-CimInstance Win32_Process -Filter "Name like 'python%'" | Where-Object { $_.CommandLine -match 'status\\checker\.py' } }
function Get-StatusAge($since) {
    try {
        $j = (Invoke-WebRequest -UseBasicParsing -TimeoutSec 15 http://127.0.0.1:5010/api/status).Content | ConvertFrom-Json
        return (([datetime]$j.meta.timestamp_utc).ToUniversalTime() - $since).TotalSeconds
    } catch { return $null }
}

$task = Get-ScheduledTask -TaskName $name
$dir = Split-Path $task.Actions[0].Arguments.Trim('"')
$have = git -C $dir hash-object config.py
if ($have -ne $Expected) { "FAIL: $dir\config.py differs from the caller's copy - git pull first"; exit 1 }

$old = @(Get-Checker)
"before: $($old.Count) process(es), pid $($old.ProcessId -join ','), task $($task.State)"
if ($CheckOnly) {
    $age = Get-StatusAge ([datetime]::UtcNow)
    if ($null -eq $age) { "FAIL: status API did not answer"; exit 1 }
    "status data is {0:N0}s old" -f (-$age)
    if ($old.Count -ne 1) { "FAIL: expected exactly 1 checker process"; exit 1 }
    "OK"; exit 0
}

Stop-ScheduledTask -TaskName $name
for ($i = 0; $i -lt 20 -and @(Get-Checker).Count -gt 0; $i++) { Start-Sleep 1 }
if (@(Get-Checker).Count -gt 0) { "FAIL: old checker still running; not starting a second one"; exit 1 }
Start-ScheduledTask -TaskName $name
Start-Sleep 5
$new = @(Get-Checker)
if ($new.Count -ne 1) { "FAIL: expected 1 new checker process, found $($new.Count)"; exit 1 }
$started = $new[0].CreationDate.ToUniversalTime()
"restarted: pid $($new[0].ProcessId); waiting for its first status write (a cycle takes over a minute)"

for ($i = 0; $i -lt 24; $i++) {
    Start-Sleep 10
    $age = Get-StatusAge $started
    if ($null -ne $age -and $age -gt 0) {
        if (@(Get-Checker).Count -ne 1) { "FAIL: checker process count changed"; exit 1 }
        "new status data written"; "OK"; exit 0
    }
}
"FAIL: no new status data within 4 minutes"
exit 1
PS
)"

for host in "$@"; do
    echo "== $host"
    encoded="$(printf "\$Expected = '%s'\n\$CheckOnly = %s\n%s\n" "$EXPECTED" "$CHECK" "$REMOTE" \
        | iconv -f UTF-8 -t UTF-16LE | base64 | tr -d '\n')"
    rc=0
    out="$(ssh -o ConnectTimeout=10 -o BatchMode=yes "$host" \
        "powershell -NoProfile -EncodedCommand $encoded" 2>&1)" || rc=$?
    # Drop ssh's post-quantum warning lines.
    printf '%s\n' "$out" | grep -v '^\*\* ' || true
    if [ "$rc" -ne 0 ] || ! printf '%s\n' "$out" | grep -q '^OK'; then
        echo "STOPPED at $host (exit $rc); later hosts were not touched." >&2
        exit 1
    fi
done
