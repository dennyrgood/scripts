#!/bin/bash
# fd-ups-mail.sh -- power-cut emails for FleetDev (UPS #3).
# Created: 2027-01-02 UTC
#
# Called as root by upssched (see upssched.conf) and by fd-shutdown.sh.
#   onbatt   2 minutes on battery, so short blips stay quiet
#   online   mains is back; only sent if the onbatt mail went out
#   down     FleetDev is about to shut down
#   test     send one test mail:  sudo ./fd-ups-mail.sh test
#
# "FleetDev is back" comes from Uptime Kuma on pi400, not from here.
# Never blocks for more than MAIL_SECS: a dead network must not hold up a shutdown.

MAIL_USER="dennishmathes"      # owns ~/.msmtprc and the password file it reads
TO="dennyrgood@yahoo.com"
UPS="ups3@127.0.0.1"
MSMTP="${MSMTP:-/opt/homebrew/bin/msmtp}"
UPSC="${UPSC:-/opt/homebrew/bin/upsc}"
FLAG="${FLAG:-/var/run/fd-ups-mail.sent}"
MAIL_SECS="${MAIL_SECS:-25}"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') fd-ups-mail: $*"; }

EVENT="${1:-}"
case "$EVENT" in
    onbatt) SUBJECT="UPS ON BATTERY"
            BODY="UPS 3 has been on battery for 2 minutes. LJM-PLAY and LJM-WORK shut down at 5 minutes, FleetDev at 30% battery." ;;
    online) [ -e "$FLAG" ] || exit 0
            SUBJECT="UPS power restored"; BODY="UPS 3 is back on mains." ;;
    down)   SUBJECT="GOING DOWN - UPS battery low"
            BODY="FleetDev is shutting down, as soon as the LJM PCs are off (4 minutes at most)." ;;
    test)   SUBJECT="UPS mail TEST - no power event"; BODY="Test of fd-ups-mail.sh." ;;
    *) echo "usage: $0 onbatt | online | down | test" >&2; exit 2 ;;
esac

MSG="$(printf 'To: %s\nSubject: [FleetDev] %s -- %s\n\n%s\n\nups3 status: %s, battery: %s%%' \
    "$TO" "$SUBJECT" "$(date '+%Y-%m-%d %H:%M')" "$BODY" \
    "$("$UPSC" "$UPS" ups.status 2>/dev/null || echo unreadable)" \
    "$("$UPSC" "$UPS" battery.charge 2>/dev/null || echo '?')")"

if [ "$(id -u)" -eq 0 ]; then
    printf '%s\n' "$MSG" | sudo -u "$MAIL_USER" -H "$MSMTP" --account=icloud "$TO" &
else
    printf '%s\n' "$MSG" | "$MSMTP" --account=icloud "$TO" &
fi
PID=$!

# macOS has no `timeout` command.
i=0
while kill -0 "$PID" 2>/dev/null && [ "$i" -lt "$MAIL_SECS" ]; do sleep 1; i=$((i + 1)); done
if kill -0 "$PID" 2>/dev/null; then
    kill "$PID" 2>/dev/null
    log "WARNING: '$EVENT' mail gave up after ${MAIL_SECS}s"; RC=1
else
    wait "$PID"; RC=$?
    if [ "$RC" -eq 0 ]; then log "'$EVENT' mail sent"; else log "WARNING: '$EVENT' mail failed (exit $RC)"; fi
fi

# Set even if the mail failed: a late "power restored" is better than silence.
[ "$EVENT" = onbatt ] && touch "$FLAG"
[ "$EVENT" = online ] && rm -f "$FLAG"
exit "$RC"
