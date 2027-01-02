#!/bin/bash
# nas-ups-timer.sh -- shut FleetNAS down after 10 minutes on battery.
# Created: 2027-01-02 UTC
#
# WHY: UPS #1 (ups0) also powers the Ziggo router, the switch and the AX50. UGOS only
# shuts the NAS down at 15% battery, so on 2027-01-01 it ran for 62 minutes on battery
# that the router could have used.
#
# WHY CRON, NOT upssched.conf: UGOS rewrites /etc/nut/* at every boot, so a timer
# added there would silently disappear. Nothing in /etc/nut is touched, and the UGOS
# low-battery shutdown stays as the backup.
#
# Runs every minute from root's crontab (see root-crontab). Cron checks once a minute,
# so the real shutdown comes 10 to 11 minutes after the power fails.
#
# ORDER ON UPS #1: mmm at 8 min (its own upssched timer), then the NAS at 10.
# The NAS must be last: when it stops, mmm loses its UPS feed and shuts down anyway.
#
# If the UPS becomes unreadable:
#   - not on battery before: do nothing (nas-health-monitor.sh already reports it)
#   - already counting: keep counting, since the last thing known is "on battery"
#
# Usage: nas-ups-timer.sh            normal run (root)
#        nas-ups-timer.sh --dry-run  says what it would do; no mail, no shutdown

UPS="ups0@localhost"
NOTICE_AFTER=120        # first email, so short blips stay quiet
SHUTDOWN_AFTER=600
STATE_DIR="${NAS_UPS_STATE_DIR:-/run/nas-ups-timer}"
WBU="dhm@192.168.178.242"
TO="dennyrgood@yahoo.com"

DRY=0; [ "${1:-}" = "--dry-run" ] && DRY=1

# Seconds since boot, not clock time: a clock correction must not trigger a shutdown.
if [ -n "${NAS_UPS_TEST_NOW:-}" ]; then NOW="$NAS_UPS_TEST_NOW"; DRY=1
else NOW="$(cut -d. -f1 /proc/uptime)"; fi
case "$NOW" in ''|*[!0-9]*) echo "ERROR: cannot read uptime"; exit 1 ;; esac

if [ -n "${NAS_UPS_TEST_STATUS+x}" ]; then STATUS="$NAS_UPS_TEST_STATUS"; CHARGE="test"; DRY=1
else
    STATUS="$(timeout 10 upsc "$UPS" ups.status 2>/dev/null)"
    CHARGE="$(timeout 10 upsc "$UPS" battery.charge 2>/dev/null)"
fi

# Mail goes through WBU, like nas-health-monitor.sh. WBU stays up for 20 minutes.
# Time limit: a dead network must not hold up the shutdown.
send_mail() {
    echo "mail: $1"
    [ "$DRY" -eq 1 ] && return 0
    printf 'To: %s\nSubject: [FleetNAS] %s -- %s\n\n%s\n\nups0 status: %s, battery: %s%%\n' \
        "$TO" "$1" "$(date '+%Y-%m-%d %H:%M')" "$2" "${STATUS:-unreadable}" "${CHARGE:-?}" |
        timeout 20 ssh -o BatchMode=yes -o ConnectTimeout=8 "$WBU" \
            "sudo msmtp --account=icloud $TO" 2>/dev/null || echo "WARNING: mail failed"
}

START_FILE="$STATE_DIR/start"; NOTICE_FILE="$STATE_DIR/notified"; DOWN_FILE="$STATE_DIR/shutdown"
START="$(cat "$START_FILE" 2>/dev/null)"
case "$START" in *[!0-9]*) START="" ;; esac

case " $STATUS " in
    *" OB "*) ON_BATTERY=1 ;;
    *" OL "*) ON_BATTERY=0 ;;
    *) [ -n "$START" ] && ON_BATTERY=1 || ON_BATTERY=0 ;;   # unreadable: see header
esac

if [ "$ON_BATTERY" -eq 0 ]; then
    if [ -n "$START" ]; then
        echo "mains is back after $((NOW - START))s, timer cancelled"
        [ -e "$NOTICE_FILE" ] && send_mail "UPS power restored - shutdown cancelled" \
            "Mains is back after about $(((NOW - START) / 60)) minutes."
        rm -f "$START_FILE" "$NOTICE_FILE" "$DOWN_FILE"
    elif [ "$DRY" -eq 1 ]; then echo "status '${STATUS:-unreadable}', no timer running"; fi
    exit 0
fi

if [ -z "$START" ]; then
    mkdir -p "$STATE_DIR" && echo "$NOW" > "$START_FILE" || { echo "ERROR: cannot write $START_FILE"; exit 1; }
    echo "on battery, timer started (shutdown after ${SHUTDOWN_AFTER}s)"
    exit 0
fi

ELAPSED=$((NOW - START))
echo "on battery for ${ELAPSED}s (status '${STATUS:-unreadable}', battery ${CHARGE:-?}%)"

if [ "$ELAPSED" -ge "$SHUTDOWN_AFTER" ]; then
    [ -e "$DOWN_FILE" ] && { echo "shutdown already requested"; exit 0; }
    [ "$DRY" -eq 0 ] && touch "$DOWN_FILE"      # the next cron run must not repeat this
    send_mail "GOING DOWN - $((ELAPSED / 60)) minutes on battery" \
        "FleetNAS is shutting down now. The router, switch and Wi-Fi stay on UPS 1."
    if [ "$DRY" -eq 1 ]; then echo "DRY RUN: would run /sbin/shutdown -h now"; exit 0; fi
    /sbin/shutdown -h now || { echo "ERROR: shutdown failed, will retry"; rm -f "$DOWN_FILE"; exit 1; }
elif [ "$ELAPSED" -ge "$NOTICE_AFTER" ] && [ ! -e "$NOTICE_FILE" ]; then
    touch "$NOTICE_FILE"
    send_mail "UPS ON BATTERY" \
        "UPS 1 is on battery. If power stays off, mmm shuts down at 8 minutes and FleetNAS at 10."
fi
exit 0
