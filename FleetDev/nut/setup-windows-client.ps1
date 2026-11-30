<#
.SYNOPSIS
    Installs ups-watch.ps1 on a LAN-only Windows client of FleetDev's UPS
    (ljm-play, ljm-work).

.DESCRIPTION
    Created: 2026-11-30. Same watchdog as ImageBeast and ChatWorkhorse, pointed at
    ups3 on FleetDev. No git, Tailscale, NUT software or password needed.

    Copy these three files into one folder on the Windows box (or run from a
    checkout of the scripts repo):
        setup-windows-client.ps1
        ups-watch.ps1
        ups-watch.functions.ps1

    Then, in an ELEVATED PowerShell in that folder:
        powershell -ExecutionPolicy Bypass -File .\setup-windows-client.ps1

    Safe to re-run: it replaces the files and the task. Keep this file plain ASCII.
#>

param(
    [string]$UpsHost          = "192.168.178.229",   # FleetDev LAN address
    [string]$UpsName          = "ups3",
    [int]   $MinutesOnBattery = 5,
    [string]$InstallDir       = "C:\ups-watch",
    [string]$TaskName         = "UPS-Watch"
)

$ErrorActionPreference = "Stop"

$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$isAdmin  = (New-Object Security.Principal.WindowsPrincipal($identity)).IsInRole(
    [Security.Principal.WindowsBuiltInRole]::Administrator)
if (-not $isAdmin) { throw "Run this from an elevated PowerShell (Run as administrator)." }

# --- locate the two script files: beside this one, or at the repo root ------
$sources = @()
foreach ($name in "ups-watch.ps1", "ups-watch.functions.ps1") {
    $found = $null
    foreach ($dir in $PSScriptRoot, (Join-Path $PSScriptRoot "..\..")) {
        $candidate = Join-Path $dir $name
        if (Test-Path $candidate) { $found = (Resolve-Path $candidate).Path; break }
    }
    if (-not $found) { throw "Cannot find $name next to this script." }
    $sources += $found
}

# --- can this box read the UPS? Nothing is installed if not -----------------
function Get-UpsStatus {
    $client = New-Object System.Net.Sockets.TcpClient
    try {
        $connect = $client.BeginConnect($UpsHost, 3493, $null, $null)
        if (-not $connect.AsyncWaitHandle.WaitOne(5000, $false)) { throw "connect timed out after 5s" }
        $client.EndConnect($connect)
        $client.ReceiveTimeout = 5000
        $stream = $client.GetStream()
        $writer = New-Object System.IO.StreamWriter($stream)
        $reader = New-Object System.IO.StreamReader($stream)
        $writer.AutoFlush = $true
        $writer.WriteLine("GET VAR $UpsName ups.status")
        $response = $reader.ReadLine()
        try { $writer.WriteLine("LOGOUT") } catch { }
        if ($response -match '^VAR .*"([^"]*)"') { return $Matches[1] }
        throw "upsd answered: $response"
    }
    finally { $client.Close() }
}

$status = Get-UpsStatus
Write-Host "UPS $UpsName@$UpsHost status: $status"
if (" $status " -notlike "* OL *") {
    throw "UPS is not reporting on-line power (OL). Fix that before installing the watchdog."
}

# --- install ----------------------------------------------------------------
if (-not (Test-Path $InstallDir)) { New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null }
foreach ($src in $sources) {
    $dest = Join-Path $InstallDir (Split-Path $src -Leaf)
    if ($src -ne $dest) { Copy-Item -Path $src -Destination $dest -Force }
}
# The task runs these as SYSTEM, so ordinary users must not be able to edit them.
& icacls $InstallDir /inheritance:r /grant:r "*S-1-5-18:(OI)(CI)F" "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-32-545:(OI)(CI)RX" | Out-Null
if ($LASTEXITCODE -ne 0) { throw "icacls failed on $InstallDir" }

$script   = Join-Path $InstallDir "ups-watch.ps1"
$argument = "-ExecutionPolicy Bypass -NoProfile -File `"$script`" -UpsHost $UpsHost -UpsName $UpsName -MinutesOnBattery $MinutesOnBattery"
$action   = New-ScheduledTaskAction -Execute "powershell.exe" -Argument $argument

# Two triggers, both repeating every minute. A startup trigger alone does not begin
# repeating until the next reboot (this left ImageBeast unprotected for 17 days).
# The daily one starts a minute from now.
$atStartup = New-ScheduledTaskTrigger -AtStartup
$atStartup.Repetition = (New-ScheduledTaskTrigger -Once -At (Get-Date) `
    -RepetitionInterval (New-TimeSpan -Minutes 1) `
    -RepetitionDuration (New-TimeSpan -Days 3650)).Repetition
$daily = New-ScheduledTaskTrigger -Daily -At (Get-Date).AddMinutes(1)
$daily.Repetition = (New-ScheduledTaskTrigger -Once -At (Get-Date) `
    -RepetitionInterval (New-TimeSpan -Minutes 1) `
    -RepetitionDuration (New-TimeSpan -Days 1)).Repetition

$principal = New-ScheduledTaskPrincipal -UserId "SYSTEM" -LogonType ServiceAccount -RunLevel Highest
$settings  = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -ExecutionTimeLimit ([TimeSpan]::Zero)

Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $atStartup, $daily `
    -Principal $principal -Settings $settings -Force `
    -Description "Polls $UpsName on FleetDev; shuts this PC down after $MinutesOnBattery min on battery." | Out-Null

# --- let FleetDev see whether this PC is up ---------------------------------
# FleetDev waits for this PC to stop answering ping before it shuts itself down.
# Windows blocks ping by default; allow it from FleetDev only.
$ruleName = "UPS-Watch ping from FleetDev"
Get-NetFirewallRule -DisplayName $ruleName -ErrorAction SilentlyContinue | Remove-NetFirewallRule
New-NetFirewallRule -DisplayName $ruleName -Direction Inbound -Protocol ICMPv4 -IcmpType 8 `
    -RemoteAddress $UpsHost -Profile Any -Action Allow | Out-Null
$addresses = Get-NetIPAddress -AddressFamily IPv4 |
    Where-Object { $_.IPAddress -notlike "127.*" -and $_.IPAddress -notlike "169.254.*" } |
    ForEach-Object { "$($_.IPAddress) ($($_.InterfaceAlias))" }
Write-Host "On FleetDev, add this PC to clients.conf. Its addresses: $($addresses -join ', ')"

# --- prove the schedule is really running -----------------------------------
# "Ready / Last Result 0" proves nothing; only an advancing Last Run Time does.
Write-Host "Task registered. Watching it for about 3 minutes..."
Start-Sleep -Seconds 100
$first = (Get-ScheduledTaskInfo -TaskName $TaskName).LastRunTime
Start-Sleep -Seconds 75
$info = Get-ScheduledTaskInfo -TaskName $TaskName
Write-Host "Last run: $first, then $($info.LastRunTime) (result $($info.LastTaskResult))"
if ($info.LastRunTime -gt $first -and $info.LastTaskResult -eq 0) {
    Write-Host "OK - the watchdog is running every minute."
} else {
    throw "Last Run Time did not advance, or the last result was not 0. This PC is NOT protected."
}
Write-Host "On mains power it logs nothing. During an outage see C:\ProgramData\ups-watch\ups-watch.log"
