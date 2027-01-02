#!/bin/bash
# upssched CMDSCRIPT for mathes-mac-mini -- installed to /opt/homebrew/etc/nut/upssched-cmd
# Created: 2027-01-02 UTC
#
# Runs as root (upsmon.conf has RUN_AS_USER root). It has its own log on purpose:
# the health monitor reads mmm_nut_upsmon.log, and extra lines there could confuse it.
# No email from here: this Mac's mail password is in the login Keychain, which a root
# daemon cannot rely on. FleetNAS's email at 2 minutes covers mmm as well.

LOG="/Library/Logs/mmm_ups_timer.log"
log() { echo "$(date '+%Y-%m-%d %H:%M:%S') $*" >> "$LOG"; }

case "${1:-}" in
    onbatt-notice)   log "ONBATT: shutdown timer started" ;;
    online-notice)   log "ONLINE: mains is back, timer cancelled" ;;
    commok-selftest) log "SELFTEST: upssched works, running as $(id -un)" ;;
    onbatt-shutdown)
        log "Timer expired: shutting down"
        if /opt/homebrew/sbin/upsmon -c fsd; then log "upsmon accepted the shutdown"
        else
            log "ERROR: upsmon -c fsd failed, calling shutdown directly"
            /sbin/shutdown -h now
        fi ;;
    *) log "Unknown command '${1:-}', ignored" ;;
esac
exit 0
