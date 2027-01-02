# setup-ssh-ljm.ps1 - turn on SSH on LJM-PLAY / LJM-WORK (Windows 11).
# Run in PowerShell opened with "Run as administrator". Safe to run twice.
# It installs OpenSSH Server from Microsoft's own installer (served by FleetDev,
# because Windows Update could not supply it on LJM-PLAY, 2027-01-02), starts it
# now and at boot, makes scp work, opens port 22 to the local network only, makes PowerShell the SSH shell (like the rest of the
# fleet) and adds the fleet public key. Keep this file plain ASCII.

function Install-LjmSsh {
    $ErrorActionPreference = 'Stop'
    $key = 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIICGHA5IiN4c8XemmkKpiF+2geag0pFA6QzjHetmjAen dennishmathes@Denniss-MacBook-Air.local'

    $me = New-Object Security.Principal.WindowsPrincipal([Security.Principal.WindowsIdentity]::GetCurrent())
    if (-not $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) {
        Write-Host 'STOP: this window is not "Run as administrator". Nothing was changed.' -ForegroundColor Red
        return
    }

    Write-Host '1/5 OpenSSH Server...'
    if (-not (Get-Service sshd -ErrorAction SilentlyContinue)) {
        if ($env:PROCESSOR_ARCHITECTURE -ne 'AMD64') { throw "this installer is for x64, not $env:PROCESSOR_ARCHITECTURE" }
        $ProgressPreference = 'SilentlyContinue'
        $msi = Join-Path $env:TEMP 'OpenSSH-Win64-v10.4.0.0.msi'
        $log = Join-Path $env:TEMP 'openssh-install.log'
        Invoke-WebRequest -UseBasicParsing -Uri 'http://192.168.178.229:8022/OpenSSH-Win64-v10.4.0.0.msi' -OutFile $msi
        # Checksum published by GitHub for this release, then Microsoft's signature.
        $want = '788d8643464a01eb63640a2fd746f9ed23d106b5a901a35f88dc8cd40e446ac9'
        if ((Get-FileHash $msi -Algorithm SHA256).Hash -ne $want) { throw 'installer checksum does not match' }
        $sig = Get-AuthenticodeSignature $msi
        if ($sig.Status -ne 'Valid' -or $sig.SignerCertificate.Subject -notmatch 'O=Microsoft Corporation') { throw "installer signature not accepted: $($sig.Status)" }
        $run = Start-Process msiexec.exe -ArgumentList "/i `"$msi`" /qn /norestart ADDLOCAL=Server /l*v `"$log`"" -Wait -PassThru
        if ($run.ExitCode -notin 0, 3010) { throw "installer returned $($run.ExitCode), log: $log" }
        if (-not (Get-Service sshd -ErrorAction SilentlyContinue)) { throw "installer finished but there is no sshd service, log: $log" }
    }

    Write-Host '2/5 Start the service, now and at every boot...'
    Set-Service sshd -StartupType Automatic
    Start-Service sshd

    # File copying (scp, sftp): the installer leaves sftp-server.exe off the PATH, so
    # sshd_config needs its full path. The short 8.3 form avoids the space in it.
    $sftp = 'C:\Program Files\OpenSSH\sftp-server.exe'
    $cfg = 'C:\ProgramData\ssh\sshd_config'
    $rx = '(?m)^(Subsystem[ \t]+sftp[ \t]+)sftp-server\.exe(?=[ \t]*\r?$)'
    $old = [IO.File]::ReadAllText($cfg)
    if ((Test-Path $sftp) -and ($old -match $rx)) {
        $short = (New-Object -ComObject Scripting.FileSystemObject).GetFile($sftp).ShortPath -replace '\\', '/'
        if ($short -match '\s') { throw "no short path for $sftp" }
        Copy-Item -LiteralPath $cfg -Destination ($cfg + '.bak-' + (Get-Date -Format 'yyyyMMdd-HHmmss'))
        [IO.File]::WriteAllText($cfg, [regex]::Replace($old, $rx, ('${1}' + $short)))
        & 'C:\Program Files\OpenSSH\sshd.exe' -t
        if ($LASTEXITCODE -ne 0) { [IO.File]::WriteAllText($cfg, $old); throw 'sshd_config test failed, original put back' }
        Restart-Service sshd
    }

    Write-Host '3/5 Firewall: port 22, local network only...'
    $rule = 'OpenSSH-Server-In-TCP'
    if (-not (Get-NetFirewallRule -Name $rule -ErrorAction SilentlyContinue)) {
        New-NetFirewallRule -Name $rule -DisplayName 'OpenSSH SSH Server (sshd)' -Direction Inbound -Protocol TCP -LocalPort 22 -Action Allow | Out-Null
    }
    Set-NetFirewallRule -Name $rule -Enabled True -Profile Any -RemoteAddress LocalSubnet
    # The installer may add a rule of its own, open to any address: narrow that too.
    Get-NetFirewallRule -Direction Inbound | Where-Object { $_.DisplayName -like '*OpenSSH*' } | Set-NetFirewallRule -RemoteAddress LocalSubnet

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
