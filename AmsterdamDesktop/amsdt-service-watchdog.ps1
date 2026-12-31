# amsdt-service-watchdog.ps1
#
# Restarts Tailscale and the Flask/OpenWebUI/Cloudflared/Checker tasks on
# AmsterdamDesktop when they are down. Created 2026-12-31, after a power cut
# where amsdt was up but unreachable and three startup tasks had not started.
# Tailscale part adapted from RemoteWS/tailscale-watchdog.ps1 (see the incident
# notes there for why it checks the control plane before touching anything).
#
# IMPORTANT: on 2026-12-31 Tailscale was not broken, it was waiting for a
# Windows login. The fix for THAT is Tailscale's own setting "Run unattended"
# (tray icon > Preferences). This script covers Tailscale stopping or wedging.
#
# Task Scheduler: "Service Watchdog", runs as SYSTEM, highest privileges,
# daily trigger repeating every 5 minutes. One pass per run, no loop.
#   -DryRun   report only: restarts nothing, writes no log
#
# To keep a service down on purpose, DISABLE its scheduled task: disabled
# tasks are left alone.
#
# Logs to watchdog_amsterdamdesktop.log, which the fleet dashboard already
# reads (it counts any line containing "fail" as an issue).
# ASCII only - PowerShell 5.1 mis-decodes non-ASCII.

param([switch]$DryRun)

$ErrorActionPreference = "Continue"

$BootGraceMinutes = 5         # leave startup tasks alone just after boot
$RecheckSeconds = 30          # a failure must repeat after this long
$HttpTimeoutSeconds = 15
$TailscaleCooldownMinutes = 30
$TailscaleExe = "C:\Program Files\Tailscale\tailscale.exe"

$LogDir = if ($env:FLEET_METRICS_DIR) { $env:FLEET_METRICS_DIR } else { "C:\fleet_monitor" }
$LogFile = Join-Path $LogDir "watchdog_amsterdamdesktop.log"
$TailscaleStamp = Join-Path $LogDir ".tailscale_watchdog_last_action"

# Pattern = the process command line. Port = $null: only check the process exists.
$Services = @(
    @{ Task = "Flask Excel Backend";     Port = 5000;  Pattern = "excel_backend\.py" },
    @{ Task = "Flask Full Edit Backend"; Port = 5001;  Pattern = "excel_backend_full_edit\.py" },
    @{ Task = "Flask Weather Proxy";     Port = 5005;  Pattern = "weather_backend\.py" },
    @{ Task = "Fleet status";            Port = 5010;  Pattern = "fleet_api\.py" },
    @{ Task = "OpenWebUI";               Port = 8080;  Pattern = "open-webui" },
    @{ Task = "Fleet Checker";           Port = $null; Pattern = "status\\checker\.py" },
    @{ Task = "Cloudflared Tunnel";      Port = $null; Pattern = "tunnel run weather-flask-proxy" }
)

function Log($msg) {
    $line = "$(Get-Date -Format o) [Services] $msg" -replace '[^\x00-\x7F]', '?'
    Write-Output $line
    if (-not $DryRun) { Add-Content -Path $LogFile -Value $line }
}

# ---------- Services ----------

function Get-ServiceProcess($svc) {
    Get-CimInstance Win32_Process |
        Where-Object { $_.Name -match '^(python|pythonw|cloudflared)\.exe$' -and $_.CommandLine -match $svc.Pattern }
}

# Any HTTP answer counts as alive, 404 included: these APIs have no "/" page.
function Test-ServiceUp($svc) {
    if (-not $svc.Port) { return [bool](Get-ServiceProcess $svc) }
    try {
        Invoke-WebRequest "http://127.0.0.1:$($svc.Port)/" -UseBasicParsing -TimeoutSec $HttpTimeoutSeconds | Out-Null
        return $true
    } catch {
        return ($null -ne $_.Exception.Response)
    }
}

function Restart-ServiceTask($svc) {
    Log "'$($svc.Task)' is down, restarting its task"
    Stop-ScheduledTask -TaskName $svc.Task -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 2
    # Stopping a task can leave a hung process behind, still holding the port
    Get-ServiceProcess $svc | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    try {
        Start-ScheduledTask -TaskName $svc.Task -ErrorAction Stop
    } catch {
        Log "'$($svc.Task)' start FAILED: $($_.Exception.Message)"
        return
    }
    # OpenWebUI needs a while to start listening
    foreach ($i in 1..9) {
        Start-Sleep -Seconds 10
        if (Test-ServiceUp $svc) { Log "'$($svc.Task)' is back up"; return }
    }
    Log "'$($svc.Task)' restart FAILED: still down after 90 s"
}

function Invoke-ServiceCheck {
    $down = @()
    foreach ($svc in $Services) {
        $task = Get-ScheduledTask -TaskName $svc.Task -ErrorAction SilentlyContinue
        if (-not $task) { Log "task '$($svc.Task)' not found, check FAILED"; continue }
        if ($task.State -eq 'Disabled') { continue }
        $up = Test-ServiceUp $svc
        if ($DryRun) { Write-Output "$($svc.Task): $(if ($up) { 'up' } else { 'DOWN' })" }
        if (-not $up) { $down += $svc }
    }
    if ($down.Count -eq 0) { return }

    Start-Sleep -Seconds $RecheckSeconds
    foreach ($svc in $down) {
        if (Test-ServiceUp $svc) { continue }
        if ($DryRun) { Write-Output "would restart task '$($svc.Task)'"; continue }
        Restart-ServiceTask $svc
    }
}

# ---------- Tailscale ----------

# Returns $null when healthy, otherwise what is wrong. Only a "network map"
# warning counts, so harmless warnings never trigger a restart.
function Get-TailscaleProblem {
    $svc = Get-Service Tailscale -ErrorAction SilentlyContinue
    if (-not $svc) { return "service not installed" }
    if ($svc.Status -ne 'Running') { return "service is $($svc.Status)" }
    try { $s = & $TailscaleExe status --json 2>$null | Out-String | ConvertFrom-Json } catch { $s = $null }
    if (-not $s) { return "no status from tailscale.exe" }
    if ($s.BackendState -ne 'Running') { return "state is $($s.BackendState)" }
    if (-not $s.Self.Online) { return "running but not connected" }
    $stale = @($s.Health) -match 'network map'
    if ($stale) { return "wedged: $($stale -join ' | ')" }
    return $null
}

function Test-ControlPlane {
    $client = New-Object System.Net.Sockets.TcpClient
    try { return ($client.ConnectAsync("controlplane.tailscale.com", 443).Wait(5000) -and $client.Connected) }
    catch { return $false }
    finally { $client.Close() }
}

function Invoke-TailscaleCheck {
    $problem = Get-TailscaleProblem
    if ($DryRun) { Write-Output "Tailscale: $(if ($problem) { $problem } else { 'up' })" }
    if (-not $problem) { return }

    Start-Sleep -Seconds $RecheckSeconds
    $problem = Get-TailscaleProblem
    if (-not $problem) { return }

    # Restarting while the internet is down can leave Tailscale logged out
    if (-not (Test-ControlPlane)) { Log "Tailscale: $problem, but no internet, waiting"; return }
    if ((Test-Path $TailscaleStamp) -and
        ((Get-Date) - (Get-Item $TailscaleStamp).LastWriteTime).TotalMinutes -lt $TailscaleCooldownMinutes) { return }

    # "Stopped" means someone or something ran 'tailscale down': undo that.
    # Everything else gets a service restart.
    $action = if ($problem -eq 'state is Stopped') { "tailscale up" } else { "service restart" }
    if ($DryRun) { Write-Output "would do: $action"; return }

    Log "Tailscale: $problem, trying $action"
    Set-Content -Path $TailscaleStamp -Value (Get-Date -Format o)
    if ($action -eq "tailscale up") {
        # Bounded: 'tailscale up' can hang on a poor connection
        $p = Start-Process $TailscaleExe -ArgumentList "up" -WindowStyle Hidden -PassThru
        if (-not $p.WaitForExit(30000)) { $p.Kill() }
    } else {
        try { Restart-Service Tailscale -Force -ErrorAction Stop }
        catch { Log "Tailscale: service restart FAILED: $($_.Exception.Message)" }
    }
    Start-Sleep -Seconds 20
    $problem = Get-TailscaleProblem
    if ($problem) { Log "Tailscale: $action FAILED, $problem" } else { Log "Tailscale: back up after $action" }
}

# ---------- Main ----------

$uptime = ((Get-Date) - (Get-CimInstance Win32_OperatingSystem).LastBootUpTime).TotalMinutes
if ($uptime -lt $BootGraceMinutes) { exit 0 }

Invoke-TailscaleCheck
Invoke-ServiceCheck
