#!/bin/bash
# mgc load watchdog: if the 1-minute load stays above 30 for 15 minutes,
# send an email and reboot. Added 2026-12-05 after the 12-04 lockup.
# Runs as root every 60 s (com.dennis.mgc-load-watchdog LaunchDaemon).
# The live copy is /usr/local/sbin/ (root-owned); re-run the installer after edits.
#
# Skips: first 30 min after boot, 12 h after its own last reboot, and while the
# restic integrity verify is running.

LIMIT=30
HOLD=900          # seconds above LIMIT before acting
BOOT_GRACE=1800
COOLDOWN=43200

TO="dennyrgood@yahoo.com"
MSMTP="/opt/homebrew/bin/msmtp"
MSMTPRC="/Users/dennishmathes/.msmtprc"
export HOME="/Users/dennishmathes"   # msmtprc's passwordeval uses ~

SINCE_FILE="/var/run/mgc-load-watchdog.since"     # cleared by reboot
LAST_FILE="/var/db/mgc-load-watchdog.last"
LOG="/var/log/mgc-load-watchdog.log"

tmo() { /usr/bin/perl -e 'alarm shift; exec @ARGV' "$@"; }
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }

send() {  # send SUBJECT BODYFILE
    { echo "To: $TO"; echo "Subject: $1"; echo; cat "$2"; } |
        tmo 60 "$MSMTP" -C "$MSMTPRC" "$TO" >> "$LOG" 2>&1
}

if [ "$1" = "--test-mail" ]; then
    body=$(mktemp); echo "Test from the mgc load watchdog. No reboot." > "$body"
    send "[mgc] load watchdog test" "$body"; rc=$?
    rm -f "$body"; echo "msmtp exit: $rc"; exit $rc
fi

now=$(date +%s)
load=$(sysctl -n vm.loadavg | awk '{print $2}')

if ! awk -v l="$load" -v m="$LIMIT" 'BEGIN{exit !(l>m)}'; then
    rm -f "$SINCE_FILE"; exit 0
fi

boot=$(sysctl -n kern.boottime | sed -E 's/^\{ sec = ([0-9]+).*/\1/')
[ $((now - boot)) -lt $BOOT_GRACE ] && exit 0

[ -f "$SINCE_FILE" ] || echo "$now" > "$SINCE_FILE"
held=$((now - $(cat "$SINCE_FILE")))
log "load $load above $LIMIT for ${held}s"
[ $held -lt $HOLD ] && exit 0

if pgrep -f verify-restic-integrity >/dev/null; then
    log "not rebooting: restic verify is running"; exit 0
fi
if [ -f "$LAST_FILE" ] && [ $((now - $(cat "$LAST_FILE"))) -lt $COOLDOWN ]; then
    log "not rebooting: already rebooted within 12 h"; exit 0
fi

report="/var/log/mgc-load-watchdog-$(date '+%Y%m%d-%H%M%S').txt"
{
    echo "mgc load stayed above $LIMIT for $((held / 60)) minutes (now $load). Rebooting."
    echo "This report is saved on mgc: $report"
    echo; uptime
    echo; echo "== top by memory =="; tmo 20 ps -Amo pid,rss,%cpu,etime,comm | head -25
    echo; echo "== top by CPU ==";    tmo 20 ps -Aro pid,rss,%cpu,etime,comm | head -25
    echo; echo "== memory ==";        tmo 20 vm_stat; tmo 10 sysctl vm.swapusage
} > "$report" 2>&1

echo "$now" > "$LAST_FILE"
log "rebooting; report $report"
send "[mgc] REBOOTING: load above $LIMIT for 15 min" "$report" || log "email failed"
sync
/sbin/shutdown -r now >> "$LOG" 2>&1
