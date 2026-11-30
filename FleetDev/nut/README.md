# UPS #3 - FleetDev as NUT server

Created 2026-11-30.

FleetDev drives its UPS over USB and serves it as `ups3` on port 3493. Unlike mmm
(a network client of the NAS's `ups0`), FleetDev runs the whole stack: driver,
`upsd` and `upsmon`.

This replaces the plan in *UPS and NUT Setup Guide - Amsterdam* (Section 7), which
had Laura's desktops watching the NAS and the new Mac Mini running localhost-only.

## Shutdown order

| Machine | Shuts down when | Mechanism |
|---|---|---|
| ljm-play, ljm-work | 5 min on battery (or `LB`) | `ups-watch.ps1` |
| FleetDev | `LB`, charge at 30 percent | `upsmon`, `/sbin/shutdown -h now` |

FleetDev is last because it is the server. The UPS never cuts its own output.

## Install on FleetDev

```bash
cd ~/repos/scripts/FleetDev/nut
sudo ./setup-nut-server.sh probe     # read-only
sudo ./setup-nut-server.sh install
```

Daemons are LaunchDaemons from `../../launchdaemons/`:
`com.dennis.fd-nut-driver`, `com.dennis.fd-nut-upsd`, `com.dennis.fd-nut-upsmon`.
Logs are `/Library/Logs/fd_nut_*.log`. Live configs are in
`/opt/homebrew/etc/nut/`; the two holding the password never go in this repo.

Re-check after a macOS update or `brew upgrade nut`: `upsc ups3@127.0.0.1`.

## Network

Windows clients use FleetDev's LAN address, `192.168.178.229` (Wi-Fi). Give it a
DHCP reservation on the router. The router, and any switch between FleetDev and a
client, must be on a UPS, or no client can learn of the outage.

## Adding ljm-play / ljm-work

Copy to one folder on the PC: `setup-windows-client.ps1` (this directory),
`ups-watch.ps1` and `ups-watch.functions.ps1` (repo root). In an elevated
PowerShell in that folder:

```powershell
powershell -ExecutionPolicy Bypass -File .\setup-windows-client.ps1
```

It checks the PC can read the UPS, installs to `C:\ups-watch`, creates the task
`UPS-Watch`, and watches it for 3 minutes. A sleeping PC does not run the task, so
set these PCs not to sleep.

## Testing

Pull the UPS mains lead for under 5 minutes. Expect `on battery` in
`/Library/Logs/fd_nut_upsmon.log` and a countdown in each PC's
`C:\ProgramData\ups-watch\ups-watch.log`, cancelled on replug.

A real shutdown test of FleetDev is `sudo /opt/homebrew/sbin/upsmon -c fsd`. It
powers the machine off, and you need the power button to bring it back.
