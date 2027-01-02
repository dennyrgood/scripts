#!/bin/bash
# Installs mmm's 8-minute on-battery shutdown timer. Run ON mmm, with mains on:
#   sudo ./install-ups-timer.sh
# Created: 2027-01-02 UTC
#
# Keeps the existing MONITOR line (it holds the password) and adds the notify lines to
# upsmon.conf. Backs up what it changes, and puts it back if upsmon does not return.

set -u
DIR="$(cd "$(dirname "$0")" && pwd)"
ETC=/opt/homebrew/etc/nut
CONF="$ETC/upsmon.conf"
LABEL=system/com.dennis.mmm-nut-upsmon
LOG=/Library/Logs/mmm_ups_timer.log
STAMP="$(date -u +%Y%m%d-%H%M%S)"
die() { echo "STOPPED: $*" >&2; exit 1; }

[ "$(uname)" = Darwin ] && [ -x /opt/homebrew/sbin/upssched ] || die "this is not mmm, or NUT is missing"
[ "$(id -u)" -eq 0 ] || die "run with sudo"
grep -Eq '^[[:space:]]*MONITOR[[:space:]]+ups0@192\.168\.178\.123[[:space:]]' "$CONF" || die "$CONF does not follow ups0"
if grep -Eq '^[[:space:]]*NOTIFY' "$CONF" && ! grep -q '^# ups-timer 2027-01-02' "$CONF"; then
    die "$CONF already has NOTIFY lines that this script did not write"
fi
STATUS="$(/opt/homebrew/bin/upsc ups0@192.168.178.123 ups.status 2>/dev/null)"
case " $STATUS " in *" OL "*) ;; *) die "ups0 is '${STATUS:-unreadable}', not on mains" ;; esac

umask 077
cp -p "$CONF" "$CONF.bak.$STAMP" || die "backup failed"
for f in upssched.conf upssched-cmd; do
    [ -e "$ETC/$f" ] && { cp -p "$ETC/$f" "$ETC/$f.bak.$STAMP" || die "backup of $f failed"; }
done
install -o root -g wheel -m 644 "$DIR/upssched.conf" "$ETC/upssched.conf" || die "copy failed"
install -o root -g wheel -m 755 "$DIR/upssched-cmd.sh" "$ETC/upssched-cmd" || die "copy failed"

if ! grep -q '^# ups-timer 2027-01-02' "$CONF"; then
    cat >> "$CONF" <<'EOF'

# ups-timer 2027-01-02: see scripts/MathesMacMini/nut
NOTIFYCMD /opt/homebrew/sbin/upssched
NOTIFYFLAG ONBATT SYSLOG+EXEC
NOTIFYFLAG ONLINE SYSLOG+EXEC
NOTIFYFLAG COMMOK SYSLOG+EXEC
EOF
fi

# 1. The restarted upsmon must stay up with the new config.
OLD_PIDS="$(pgrep -f '/opt/homebrew/sbin/upsmon -F' | sort | tr '\n' ' ')"
launchctl kickstart -k "$LABEL" || echo "WARNING: restart command failed"
sleep 20
NEW_PIDS="$(pgrep -f '/opt/homebrew/sbin/upsmon -F' | sort | tr '\n' ' ')"

# 2. Run upssched the way upsmon does. upsmon itself sends nothing at a normal start.
BEFORE="$(grep -c SELFTEST "$LOG" 2>/dev/null)"
NOTIFYTYPE=COMMOK UPSNAME=ups0@192.168.178.123 /opt/homebrew/sbin/upssched "installer self-test"
sleep 2
AFTER="$(grep -c SELFTEST "$LOG" 2>/dev/null)"

if [ -n "$NEW_PIDS" ] && [ "$NEW_PIDS" != "$OLD_PIDS" ] && [ "${AFTER:-0}" -gt "${BEFORE:-0}" ]; then
    echo "OK: upsmon restarted (PIDs $NEW_PIDS) and the timer script answered:"
    tail -1 "$LOG"
    echo "Backup: $CONF.bak.$STAMP"
    exit 0
fi

echo "Check failed (PIDs before: $OLD_PIDS, after: $NEW_PIDS; self-tests $BEFORE -> $AFTER)." >&2
echo "Putting the old upsmon.conf back." >&2
cp -p "$CONF.bak.$STAMP" "$CONF" && launchctl kickstart -k "$LABEL"
die "not installed. Check /Library/Logs/mmm_nut_upsmon.log"
