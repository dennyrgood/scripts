#!/bin/bash
# Created: 2026-11-30 -- FleetDev's NUT SHUTDOWNCMD: wait until the UPS's Windows
# clients have stopped answering ping, then shut this Mac down. upsd stays up while
# this waits, so a client that has not fired yet can still read LB from it.
#
#   fd-shutdown.sh --check      ping each client once and report (safe any time)
#   fd-shutdown.sh --dry-run    do the whole wait, but do not shut down
#   fd-shutdown.sh --shutdown   the real thing (upsmon calls this, as root)
#
# Clients are listed in clients.conf beside this script, read at run time.
# No `set -e`: nothing here may stop the shutdown from happening.

HERE="$(cd "$(dirname "$0")" && pwd)"
CLIENTS_FILE="${CLIENTS_FILE:-$HERE/clients.conf}"
WAIT_SECS="${WAIT_SECS:-240}"      # give up and shut down anyway: battery is low
SETTLE_SECS="${SETTLE_SECS:-30}"   # Windows stops answering before it powers off
MISSES_NEEDED=3                    # consecutive rounds with no client answering

log() { echo "$(date '+%Y-%m-%d %H:%M:%S') fd-shutdown: $*"; }
alive() { /sbin/ping -c 1 -t 2 "$1" >/dev/null 2>&1; }

MODE="${1:-}"
case "$MODE" in
    --check|--dry-run|--shutdown) ;;
    *) echo "usage: $0 --check | --dry-run | --shutdown" >&2; exit 2 ;;
esac

# "name address" per line; # starts a comment.
CLIENTS=""
if [ -r "$CLIENTS_FILE" ]; then
    CLIENTS="$(awk '{ sub(/#.*/, "") } NF >= 2 { print $1 "=" $2 }' "$CLIENTS_FILE")"
else
    log "WARNING: cannot read $CLIENTS_FILE"
fi

if [ "$MODE" = "--check" ]; then
    [ -n "$CLIENTS" ] || { log "no clients configured in $CLIENTS_FILE"; exit 0; }
    rc=0
    for c in $CLIENTS; do
        if alive "${c#*=}"; then log "OK    ${c%%=*} (${c#*=}) answers ping"
        else log "NO    ${c%%=*} (${c#*=}) does not answer ping"; rc=1; fi
    done
    exit $rc
fi

# Sent in the background so it does not delay the wait below. It limits itself to 25s.
MAIL_PID=""
if [ "$MODE" = "--shutdown" ]; then
    "$HERE/fd-ups-mail.sh" down &
    MAIL_PID=$!
fi

if [ -z "$CLIENTS" ]; then
    log "no clients configured - nothing to wait for"
else
    log "waiting up to ${WAIT_SECS}s for clients to go offline: $(echo $CLIENTS)"
    start=$SECONDS
    misses=0
    first=1
    while :; do
        up=""
        for c in $CLIENTS; do
            if alive "${c#*=}"; then up="$up ${c%%=*}"
            elif [ "$first" -eq 1 ]; then log "${c%%=*} is not answering at the start"; fi
        done
        first=0
        if [ -z "$up" ]; then
            misses=$((misses + 1))
            if [ "$misses" -ge "$MISSES_NEEDED" ]; then
                log "all clients offline after $((SECONDS - start))s; settling ${SETTLE_SECS}s"
                sleep "$SETTLE_SECS"
                break
            fi
        else
            misses=0
        fi
        if [ $((SECONDS - start)) -ge "$WAIT_SECS" ]; then
            log "TIMEOUT after ${WAIT_SECS}s, still answering:${up:- none}. Shutting down anyway."
            break
        fi
        sleep 5
    done
fi

if [ "$MODE" = "--dry-run" ]; then
    log "dry run - would now run: /sbin/shutdown -h now"
    exit 0
fi
[ -n "$MAIL_PID" ] && wait "$MAIL_PID"
log "shutting down"
exec /sbin/shutdown -h now
