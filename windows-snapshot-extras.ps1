# windows-snapshot-extras.ps1
# Shared by the Windows *-snapshot-fleet-configs.ps1 scripts: captures rebuild files
# that are not scheduled tasks. Plain ASCII only (PowerShell 5.1).
#
# -Base is this box's folder in fleet-configs, which is PRIVATE. The Cloudflare
# tunnel credentials copied here are secrets: never point -Base at the scripts repo.
#
# Only writes a file when its source exists. Never deletes anything.
# Not captured: webui.db (large, and in use while OpenWebUI runs - copy by hand).

param([Parameter(Mandatory = $true)][string]$Base)

if ($Base -notmatch 'fleet-configs') { Write-Error "-Base must be inside fleet-configs"; return }

function Copy-Capture($Source, $SubDir, $Name) {
    if (-not (Test-Path $Source -PathType Leaf)) { return }
    $dir = Join-Path $Base $SubDir
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    try {
        Copy-Item $Source (Join-Path $dir $Name) -Force -ErrorAction Stop
        Write-Host "exported: $SubDir\$Name"
    } catch {
        Write-Warning "skipped $Source ($($_.Exception.Message))"
    }
}

function Save-Lines($Lines, $SubDir, $Name) {
    if (-not $Lines) { return }
    $dir = Join-Path $Base $SubDir
    New-Item -ItemType Directory -Force -Path $dir | Out-Null
    [IO.File]::WriteAllLines((Join-Path $dir $Name), [string[]]$Lines)
    Write-Host "exported: $SubDir\$Name"
}

$users = Get-ChildItem C:\Users -Directory -ErrorAction SilentlyContinue |
    Where-Object { $_.Name -ne "Public" }

# Cloudflare tunnel: newest config.yml of any account, plus every tunnel credential.
$cfConfig = $users |
    ForEach-Object { Get-Item (Join-Path $_.FullName ".cloudflared\config.yml") -ErrorAction SilentlyContinue } |
    Sort-Object LastWriteTime -Descending | Select-Object -First 1
if ($cfConfig) { Copy-Capture $cfConfig.FullName "Cloudflare" "config.yml" }
foreach ($u in $users) {
    Get-ChildItem (Join-Path $u.FullName ".cloudflared\*.json") -ErrorAction SilentlyContinue |
        ForEach-Object { Copy-Capture $_.FullName "Cloudflare" $_.Name }
}

# SSH public keys allowed in. The administrators file needs an elevated shell.
Copy-Capture "C:\ProgramData\ssh\administrators_authorized_keys" "ssh" "administrators_authorized_keys.txt"
foreach ($u in $users) {
    Copy-Capture (Join-Path $u.FullName ".ssh\authorized_keys") "ssh" "authorized_keys-$($u.Name).txt"
}

# Environment variable NAMES only (values can be secrets). The hand-kept
# env_vars.txt is left alone.
$names = @()
foreach ($scope in "Machine", "User") {
    $names += [Environment]::GetEnvironmentVariables($scope).Keys |
        Sort-Object | ForEach-Object { "$scope $_" }
}
Save-Lines $names "." "env_var_names.txt"

# pip packages of the fleet Python. Nothing is written if the list comes back empty.
$python = @("C:\misc\Python313\python.exe", "D:\misc\Python313\python.exe") |
    Where-Object { Test-Path $_ } | Select-Object -First 1
if ($python) { Save-Lines (& $python -m pip freeze 2>$null) "." "requirements.txt" }

# OpenWebUI launch scripts.
# No Join-Path here: it fails on a missing drive, and Get-ChildItem with the resulting
# empty path lists the CURRENT folder (that copied home-folder files on 2026-12-25).
foreach ($root in "C:\OpenWebUI", "D:\OpenWebUI") {
    if (-not (Test-Path $root)) { continue }
    Get-ChildItem "$root\run_openwebui*.bat" -File -ErrorAction SilentlyContinue |
        ForEach-Object { Copy-Capture $_.FullName "OpenWebUI" $_.Name }
}

# Installed Ollama models (needs Ollama running).
if (Get-Command ollama -ErrorAction SilentlyContinue) {
    Save-Lines (& ollama list 2>$null) "Ollama" "ollama-list.txt"
}

foreach ($u in $users) {
    Copy-Capture (Join-Path $u.FullName ".continue\config.yaml") "Continue" "config.yaml"
}
