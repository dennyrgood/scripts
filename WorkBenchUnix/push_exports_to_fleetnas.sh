#!/bin/bash
# push_exports_to_fleetnas.sh
# Created: 2026-12-17 UTC
#
# Weekly push of export_flat then export_multi to FleetNAS (wbu user cron, Tuesday,
# right after rebuild_exports.sh succeeds; about 2 hours). Runs the two push scripts one after the
# other and emails one combined result. Each push script refuses to run unless
# rebuild_exports.sh left its completion marker, so a failed rebuild is never mirrored.

TO="dennyrgood@yahoo.com"
HOST="$(hostname)"
DIR="/home/dhm/repos/scripts/WorkBenchUnix"
STARTED="$(date '+%Y-%m-%d %H:%M')"
BODY=""
STATUS="OK"

for s in export_flat_to_fleetnas.sh export_multi_to_fleetnas.sh; do
    OUT="$("$DIR/$s" 2>&1)"
    RC=$?
    echo "$OUT"                      # -> cron log
    BODY+="===== $s (exit $RC) ====="$'\n'"$OUT"$'\n\n'
    if [ "$RC" -ne 0 ] || grep -qE "WARNING|ABORTED|SKIPPED|skipping" <<<"$OUT"; then
        STATUS="NEEDS A LOOK"
    fi
done

{
    echo "To: $TO"
    echo "Subject: [${HOST}] Immich export push to FleetNAS ${STATUS} -- $(date '+%Y-%m-%d %H:%M')"
    echo ""
    echo "Started: $STARTED   Finished: $(date '+%Y-%m-%d %H:%M')"
    echo ""
    printf '%s' "$BODY"
} | sudo -n /usr/bin/msmtp --account=icloud "$TO" \
    || echo "push_exports_to_fleetnas: WARNING: mail send failed"
