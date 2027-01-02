# setup-ssh-ljm.ps1 - turn on SSH on LJM-PLAY / LJM-WORK (Windows 11).
# Run in PowerShell opened with "Run as administrator". Safe to run twice.
# It installs OpenSSH Server, starts it now and at boot, opens port 22 to the
# local network only, makes PowerShell the SSH shell (like the rest of the
# fleet) and adds the fleet public key. Keep this file plain ASCII.

function Install-LjmSsh {
    $ErrorActionPreference = 'Stop'
    $key = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIICGHA5IiN4c8XemmkKpiF+2geag0pFA6QzjHetmjAen dennishmathes@Denniss-MacBook-Air.local'

    $me = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Write-Host 'STOP: this window is not "Run as administrator". Nothing was changed.' -ForegroundColor Red
        return
    }

    Write-Host '1/5 OpenSSH Server (can take a few minutes)...'
    if (-not (Get-Service sshd -ErrorAction SilentlyContinue)) {
        Add-WindowsCapability -Online -Name 'OpenSSH.Server~~~~0.0.1.0' | Out-Null
    }

    Write-Host '2/5 Start the service, now and at every boot...'
    Set-Service sshd -StartupType Automatic
    Start-Service sshd

    Write-Host '3/5 Firewall: port 22, local network only...'
    $rule = 'OpenSSH-Server-In-TCP'
    if (-not (Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -Name $rule -DisplayName 'OpenSSH SSH Server (sshd)' -Direction Inbound -Protocol TCP -LocalPort 22 -Action Allow | Out-Null
    }
    Set-NetFirewallRule -Name $rule -Enabled True -Profile Any -RemoteAddress LocalSubnet

    Write-Host '4/5 PowerShell as the SSH shell...'
    New-Item 'HKLM:\SOFTWARE\OpenSSH' -ErrorAction SilentlyContinue | Out-Null
    New-ItemProperty -Path 'HKLM:\SOFTWARE\OpenSSH' -Name DefaultShell -Value 'C:\Windows\System32\WindowsPowerShell\v1.0\powershell.exe' -PropertyType String -Force | Out-Null

    Write-Host '5/5 Fleet key...'
    # Windows reads this file, not ~/.ssh, for accounts that are administrators.
    $file = 'C:\ProgramData\ssh\administrators_authorized_keys'
    $lines = @()
    if (Test-Path $file) { $lines = @(Get-Content $file | Where-Object { $_.Trim() }) }
    if ($lines -notcontains $key) { $lines += $key }
    Set-Content -Path $file -Value $lines -Encoding Ascii
    # SIDs, so this also works on a non-English Windows: Administrators, SYSTEM.
    icacls.exe $file /inheritance:r /grant '*S-1-5-32-544:F' /grant '*S-1-5-18:F' | Out-Null
    if ($LASTEXITCODE -ne 0) { throw "icacls failed ($LASTEXITCODE)" }

    Write-Host ''
    Write-Host 'DONE. Tell Claude these lines:' -ForegroundColor Green
    Write-Host ('  PC:        ' + $env:COMPUTERNAME)
    Write-Host ('  This user: ' + (whoami.exe))
    Write-Host ('  Logged on: ' + (Get-CimInstance Win32_ComputerSystem).UserName)
    Write-Host ('  sshd:      ' + (Get-Service sshd).Status)
}

try { Install-LjmSsh }
catch { Write-Host ('FAILED: ' + $_.Exception.Message) -ForegroundColor Red }
