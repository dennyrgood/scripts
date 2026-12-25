#!/bin/bash
# backup_google_photos_state_to_fleetnas.sh
# Created: 2026-12-25 UTC
#
# Copies the Google Photos sync's record (which Google item belongs to which Immich
# photo) to FleetNAS, keeping the previous copy as state.json.previous. Runs on wbu
# right after the daily sync, from the same cron line. Silent when it works; emails
# when it does not.
#
# Without this record the sync refuses to run, because it would upload everything
# twice. To restore it, with no sync running:
#   scp -O -i ~/.ssh/id_ed25519_fleetnas \
#       dhm@192.168.178.123:/volume1/immich/google-photos-sync/state.json \
#       ~/.config/family-archive/state.json
#
# The Google sign-in (token.json, client.json) is deliberately NOT copied; `signin`
# makes a new one.

SRC="/home/dhm/.config/family-archive/state.json"
DEST="${DEST:-dhm@192.168.178.123:immich/google-photos-sync/}"   # share-name form, see export_flat_to_fleetnas.sh
TO="dennyrgood@yahoo.com"

OUT="$(rsync -a --backup --suffix=.previous \
    -e "ssh -i /home/dhm/.ssh/id_ed25519_fleetnas -o BatchMode=yes -o ConnectTimeout=10" \
    "$SRC" "$DEST" 2>&1)"
RC=$?
[ "$RC" -eq 0 ] && exit 0

echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] backup_google_photos_state: FAILED (rsync exit $RC): $OUT"
{
    echo "To: $TO"
    echo "Subject: [$(hostname)] Google Photos sync record NOT copied to FleetNAS -- $(date '+%Y-%m-%d %H:%M')"
    echo ""
    echo "The sync itself is not affected. rsync exit $RC:"
    echo "$OUT"
    echo ""
    echo "The next daily run tries again. File: $SRC"
} | sudo -n /usr/bin/msmtp --account=icloud "$TO" \
    || echo "backup_google_photos_state: WARNING: mail send failed"
exit "$RC"
