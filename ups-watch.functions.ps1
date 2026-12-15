<#
    Shared functions for VM-stop logic used by both ups-watch.ps1 (the production
    UPS-driven shutdown watchdog) and ChatWorkHorse/TakeDown_VM.ps1 (a standalone
    manual trigger for the same VM-stop path). Factored out after TakeDown_VM.ps1
    and this logic briefly drifted out of sync with each other - see repo history
    around 2026-08-12.

    Callers must set $StateDir and $LogFile before dot-sourcing this file -
    Write-Log and Invoke-CleanShutdownViaSSH both write to $LogFile, and the
    latter also drops ssh-clean-shutdown.{out,err}.log under $StateDir.

    Contains function definitions plus one variable ($Script:UpsWatchRoot) - safe
    to dot-source (no `exit` calls that would terminate the caller's session).
#>

$Script:UpsWatchRoot = $PSScriptRoot

function Write-Log([string]$Message) {
    $stamp = (Get-Date).ToUniversalTime().ToString("yyyy-MM-dd HH:mm:ss") + "Z"
    $line  = "$stamp  $Message"
    Add-Content -Path $LogFile -Value $line
    # Write-Host, NOT Write-Output: output-stream text becomes part of a function's
    # RETURN VALUE. Every function here that logs and then `return $false` was handing
    # its caller @("log line", $false) - a non-empty array, which is truthy. So
    # `if (-not $clean)` in Stop-VMAndWait was false even when the SSH clean shutdown
    # failed, and the ACPI fallback was silently skipped. Found 2026-12-15.
    Write-Host $line
}

<#
    Triggers CWHU's own clean shutdown (docker compose stop, respecting
    depends_on order, then systemctl poweroff) over SSH, using a dedicated key
    restricted via a forced `command=` in authorized_keys to run ONLY
    clean.ubuntu.shutdown - nothing else, even if this key were compromised.

    Only ISSUES the shutdown; does not wait for it to complete. Caller still
    polls VBoxManage for the VM to actually reach poweroff - that confirms it
    worked, not this function's return value.

    Returns $true only if the trigger was successfully issued (SSH connected,
    remote command exited 0 - meaning clean.ubuntu.shutdown got as far as
    calling `systemctl poweroff` itself). Returns $false on anything else -
    unreachable host, sudo not permitted, a busy check inside the script
    refusing to run, etc. - so the caller falls back to ACPI. That fallback
    matters most exactly when it's least likely to help: if CWHU's guest
    networking is what's actually down, SSH cannot reach it either, so ACPI (a
    hypervisor-level signal, independent of guest networking) is the only thing
    left that can still get the VM down before the host loses power.

    Verified working end-to-end on ChatWorkhorse 2026-08-12: all 4 Immich
    containers (server, postgres, machine_learning, redis) exited 0, not 137.
#>
function Invoke-CleanShutdownViaSSH([string]$Name, [string]$User, [string]$KeyPath, [int]$TimeoutSeconds) {
    $ssh = Join-Path $env:SystemRoot "System32\OpenSSH\ssh.exe"
    if (-not (Test-Path $ssh))     { Write-Log "Clean-shutdown skipped: ssh.exe not found at $ssh."; return $false }
    if (-not (Test-Path $KeyPath)) { Write-Log "Clean-shutdown skipped: SSH key not found at $KeyPath."; return $false }

    $sshArgs = @(
        "-i", $KeyPath,
        "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=yes",
        "-o", "ConnectTimeout=$TimeoutSeconds",
        "$User@$Name",
        "true"   # ignored - the server's forced command overrides whatever we ask for
    )

    try {
        $proc = Start-Process -FilePath $ssh -ArgumentList $sshArgs -NoNewWindow -PassThru `
            -RedirectStandardOutput (Join-Path $StateDir "ssh-clean-shutdown.out.log") `
            -RedirectStandardError  (Join-Path $StateDir "ssh-clean-shutdown.err.log")
    }
    catch {
        Write-Log "Clean-shutdown SSH attempt failed to start: $($_.Exception.Message)"
        return $false
    }

    # Generous margin over -o ConnectTimeout: that only bounds the TCP handshake,
    # not the remote script's own runtime (docker compose stop can take up to its
    # STOP_TIMEOUT per container, 60s by default).
    if (-not $proc.WaitForExit(($TimeoutSeconds + 90) * 1000)) {
        Write-Log "WARNING: clean-shutdown SSH command did not return in time - killing it and falling back to ACPI."
        try { $proc.Kill() } catch { }
        return $false
    }

    if ($proc.ExitCode -ne 0) {
        Write-Log "Clean-shutdown SSH command exited $($proc.ExitCode) (see ssh-clean-shutdown.*.log) - falling back to ACPI."
        return $false
    }

    Write-Log "Clean-shutdown triggered successfully via SSH (docker compose stop, then poweroff issued)."
    return $true
}

<#
    Stops the VirtualBox VM and waits for it to actually reach poweroff.

    Tries Invoke-CleanShutdownViaSSH first (see above), falls back to a bare
    ACPI power button signal if that doesn't succeed. Waiting matters more than
    sending: CWHU runs a warm-standby Immich stack with Postgres in Docker, so
    its shutdown takes real time either way, and shutting Windows down mid-stop
    is precisely what this whole system exists to avoid. Returns $true if the
    VM is confirmed down.
#>
function Stop-VMAndWait([string]$Name, [int]$TimeoutSeconds, [string]$SSHUser, [string]$SSHKeyPath, [int]$SSHConnectTimeoutSeconds) {
    $vbox = Join-Path $env:ProgramFiles "Oracle\VirtualBox\VBoxManage.exe"
    if (-not (Test-Path $vbox)) {
        Write-Log "ERROR: VBoxManage not found at $vbox - cannot stop VM '$Name'."
        return $false
    }

    $info = & $vbox showvminfo $Name --machinereadable 2>&1
    if ($LASTEXITCODE -ne 0) {
        Write-Log "ERROR: cannot query VM '$Name' (exit $LASTEXITCODE). Is this task running as the VM's owner, not SYSTEM?"
        return $false
    }

    $state = ($info | Select-String '^VMState=') -replace 'VMState=', '' -replace '"', ''
    if ($state -match 'poweroff|aborted|saved') {
        Write-Log "VM '$Name' already down (state: $state)."
        return $true
    }

    # CWHU's own upsmon should already have shut it down five minutes ago. Try the
    # same clean, docker-compose-aware path it uses before falling back to a bare
    # ACPI signal - see Invoke-CleanShutdownViaSSH for why this matters (avoids
    # SIGKILLing Postgres mid-checkpoint) and why ACPI stays as the fallback
    # rather than the only mechanism (it doesn't depend on CWHU's guest
    # networking being up, unlike SSH).
    $clean = Invoke-CleanShutdownViaSSH -Name $Name -User $SSHUser -KeyPath $SSHKeyPath -TimeoutSeconds $SSHConnectTimeoutSeconds
    if (-not $clean) {
        Write-Log "VM '$Name' still running (state: $state) - sending ACPI power button."
        & $vbox controlvm $Name acpipowerbutton 2>&1 | Out-Null
    }

    $waited = 0
    while ($waited -lt $TimeoutSeconds) {
        Start-Sleep -Seconds 5
        $waited += 5
        $info  = & $vbox showvminfo $Name --machinereadable 2>&1
        $state = ($info | Select-String '^VMState=') -replace 'VMState=', '' -replace '"', ''
        if ($state -match 'poweroff|aborted') {
            Write-Log "VM '$Name' reached '$state' after ${waited}s."
            return $true
        }
    }

    # Deliberately does NOT `controlvm poweroff`. That is equivalent to yanking the
    # VM's power cord and would corrupt exactly what the wait was protecting. Better
    # to shut Windows down and let the hypervisor's own stop handling take over.
    Write-Log "WARNING: VM '$Name' still '$state' after ${TimeoutSeconds}s - proceeding anyway."
    return $false
}

<#
    Sends a power-event email. NEVER throws and never blocks longer than ~15s, because
    it is called on the way to a shutdown and a dead network must not stop that.
    Returns $true if the mail was sent or handed to the outbox task.

    Uses the per-box Send-FleetMail.ps1 (ImageBeast\, ChatWorkHorse\ ...), whose
    iCloud credential is DPAPI-encrypted to ONE Windows user and cannot be read by
    any other. So:

      * Task runs as the credential's owner (ChatWorkhorse: Pc) -> sends directly.
      * Task runs as SYSTEM (ImageBeast) -> SYSTEM has no credential, so the message
        is queued in $StateDir\outbox and the Scheduled Task "UPS-Mail-<host>" is
        started. That task runs ups-mail-outbox.ps1 as the credential's owner and
        sends whatever is queued. If that task does not exist the message stays in
        the outbox and the log says so - nothing is lost silently.
#>
function Send-UpsMail([string]$Subject, [string]$Body) {
    try {
        # Every message goes through the outbox, whichever account we run as. A separate
        # powershell.exe (ups-mail-outbox.ps1) does the sending, so a hung SMTP server
        # can be killed after 20s and a failure leaves the message queued, not lost.
        # (An in-process Start-Job version reported "failed" on ChatWorkhorse 2026-12-15
        # although the mail was delivered; the sender script is the path proven on
        # ImageBeast, and it logs the real reason for a failure.)
        $outbox = Join-Path $StateDir "outbox"
        if (-not (Test-Path $outbox)) { New-Item -ItemType Directory -Path $outbox -Force | Out-Null }
        $name = "{0}-{1}.json" -f (Get-Date).ToUniversalTime().ToString("yyyyMMddHHmmssfff"), [guid]::NewGuid().ToString("N").Substring(0,6)
        $file = Join-Path $outbox $name
        @{ Subject = $Subject; Body = $Body } | ConvertTo-Json | Set-Content -Path $file -Encoding UTF8

        $cred = Join-Path $env:LOCALAPPDATA "fleet-scripts\icloud-mail-cred.xml"
        if (Test-Path $cred) {
            $sender = Join-Path $Script:UpsWatchRoot "ups-mail-outbox.ps1"
            $p = Start-Process -FilePath "powershell.exe" -WindowStyle Hidden -PassThru `
                -ArgumentList @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "`"$sender`"")
            if (-not $p.WaitForExit(20000)) {
                try { $p.Kill() } catch { }
                Write-Log "MAIL NOT SENT (sender did not finish in 20s; left queued in $outbox): $Subject"
                return $false
            }
            if (Test-Path $file) {
                $why = ""
                try { $why = (Get-Content (Join-Path $StateDir "ups-mail-outbox.log") -Tail 1 -ErrorAction Stop) } catch { }
                Write-Log "MAIL NOT SENT (left queued; sender log: $why): $Subject"
                return $false
            }
            Write-Log "Mail sent: $Subject"
            return $true
        }

        # No credential for this account (SYSTEM): hand off to the task that runs the
        # sender as the credential's owner. If that task does not exist the message
        # stays queued and the log says so - nothing is lost silently.
        $taskName = "UPS-Mail-$env:COMPUTERNAME"
        & schtasks.exe /Query /TN $taskName *> $null
        if ($LASTEXITCODE -ne 0) {
            Write-Log "MAIL QUEUED BUT NOT SENT - no credential for $env:USERNAME and no task '$taskName'. Queued: $Subject"
            return $false
        }
        & schtasks.exe /Run /TN $taskName *> $null
        Write-Log "Mail handed to task '$taskName': $Subject"
        return $true
    }
    catch {
        try { Write-Log "MAIL NOT SENT (error: $($_.Exception.Message)): $Subject" } catch { }
        return $false
    }
}

# Plain-text body shared by every power-event mail from this script.
function Get-UpsMailBody([string]$Headline, [string]$Extra = "") {
    $lines = @(
        $Headline,
        "",
        "Host:      $env:COMPUTERNAME",
        "UPS:       $UpsName@$UpsHost",
        "Countdown: ${MinutesOnBattery} min on battery",
        "Time:      $((Get-Date).ToUniversalTime().ToString('yyyy-MM-dd HH:mm:ss'))Z"
    )
    if ($Extra) { $lines += @("", $Extra) }
    $lines += @("", "Log: $LogFile")
    return ($lines -join "`r`n")
}
