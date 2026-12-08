# TODO: fleet health monitor review

Reviewed 2026-12-07/08. Nothing has been changed yet.

Reviewed against commit `24a0fd3` (what the boxes were running). By `f445f9d` only
`FleetDev/fleetdev-health-monitor.sh` had changed among the monitors (added a git
panel check), which does not affect the items below. Line numbers may drift.

## Do first: actual defects

- [ ] **Windows treats a server error as healthy** (amsdt, cwh, ib, tb). PowerShell 5.1
  throws on 4xx/5xx, and the `catch` marks any reply with a status code as up, so a
  500 never alerts. `amsdt-health-monitor.ps1:101`, `cwh:99`, `ib:94`, `tb:96`.
- [ ] **mmm cannot see a missing Plex drive.** `df` errors are ignored for
  `/Volumes/MacMiniExt4g` and `/Volumes/Expansion`, and there is no mount check
  (mgc has one). A Syncthing folder error might still catch it.
- [ ] **wbu mount check is switched off** (`wbu-health-monitor.sh:91`). Its comment
  says to re-enable it once the NAS replacement is in place.

## Fixes that only reached one box

- [ ] Two bad samples before a watchdog alert: tb only. Copy to the other 5 Windows
  (amsdt does this inline, and its comment argues for one sample).
- [ ] Check the heartbeat before believing a failed watchdog task result: tb only.
  Copy to the other 5 Windows.
- [ ] 3 HTTP tries with failure details: mb only. Copy to the other Macs.
- [ ] Grace period after waking from sleep: mb only. Copy to mb2.
- [ ] Stuck-process (D-state) alert only when iowait is also high: wbu only. Copy to
  cwhu and 9046unix.
- [ ] Lock against overlapping runs: 9046unix only. Copy to wbu, cwhu, nas.
- [ ] Time limits on disk commands: 9046unix and mgc only. Copy to wbu, cwhu, nas
  (a hung `df` or `docker` can stall the monitor).

## Missing coverage

- [ ] Disk space alert: none on the 6 Windows boxes, fd, mb, mb2.
- [ ] Metrics server + heartbeat freshness: none on wbu, cwhu (no local check, no
  Kuma monitor). For nas, 9046unix, pi400, Kuma only checks for HTTP 200, so it
  misses a dead writer.
- [ ] msmtp `timeout`: missing in `~/.msmtprc` on fd, mb, mmm, mgc. wbu and cwhu
  unverified (see `TODO.md`).
- [ ] Tailscale watchdog on mgc **before it goes to Gran Canaria (Jan 2027)**. Only
  rws has one.
- [ ] Second mail route for FleetNAS: alerts go through wbu over ssh with errors
  discarded (`nas-health-monitor.sh:519`).
- [ ] SMART on mmm and rws, if the Plex drives matter.
- [ ] Syncthing per-folder errors on rws (process check only).

## Minor

- [ ] FleetNAS `/mnt/@usb/sde2` was at 81% (alert threshold 85%).
- [ ] State is saved before mail is sent: a failed all-clear is lost.
- [ ] Ubuntu and NAS monitors run as root and `source` a state file in `/tmp` or
  `/var/tmp`.
- [ ] `WATCHDOG_MACOS_UBUNTU_DESIGN.md` is out of date (omits fd and mgc).

## Checked, leave alone

- Alert/suppress/clear logic and `Send-FleetMail.ps1` match across boxes.
- Disk filters differ; FleetNAS needs its loop-device exclusion.
- mmm reads the UPS state from a log; its "replace battery" alert cannot clear
  itself (documented in the script).
- `power-heartbeat.ps1` on rws and tb investigate different faults.
- Task result `2147946720` is an overlapping start that Task Scheduler refused; most
  monitors ignore it on purpose.
- Do not spread the load-triggered reboot or broad auto-restart without an incident
  that calls for it.

## Not reviewed

Nightly summaries (only helper functions compared), heartbeat writers, snapshot
scripts.
