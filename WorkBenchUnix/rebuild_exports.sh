#!/bin/bash
# rebuild_exports.sh
# Created: 2026-12-17 UTC
#
# Weekly rebuild of export_flat/export_multi from live Immich (wbu user cron, Tuesday
# 07:00, about 1 hour). The same cron line runs push_exports_to_fleetnas.sh right
# afterwards, but only if this script succeeds (exit code 0).
# Emails the result (success or failure) via sudo msmtp, same account as the health monitor.
#
# 2026-12-25: builds into export_flat.new / export_multi.new and swaps them in only
# after export_check.py passes, so a failed run leaves the previous export (and its
# marker) as it was. It used to empty the old export first. Each photo is written
# once and hard-linked into its other folders, so both trees together need about
# the size of export_flat (87 GB in 2026-12).
#
# Completion marker: replaced at the swap, so it always describes the export that
# is in place. The FleetNAS push scripts refuse to run without it. The marker and
# the .manifest.json files live OUTSIDE the export trees so they are never pushed.
#
# Deletes only: leftover *.new folders of a failed run, and the previous export
# once the new one is in place.

set -euo pipefail

EXPORT_ROOT="/mnt/immich-data/immich"
FLAT="$EXPORT_ROOT/export_flat"
MULTI="$EXPORT_ROOT/export_multi"
MARKER="$EXPORT_ROOT/.export_complete"
CHECK_SCRIPT="/home/dhm/repos/scripts/WorkBenchUnix/export_check.py"
REPORT="/home/dhm/.cache/immich-export/check"
KEY_FILE="/home/dhm/.config/immich/tools.key"
IMMICH_URL="http://localhost:2283"
EXPORT_SCRIPT="/home/dhm/repos/scripts/WorkBenchUnix/export_archive.py"
LOCK="/home/dhm/.cache/immich-export/rebuild_exports.lock"
TO="dennyrgood@yahoo.com"
HOST="$(hostname)"

STARTED="$(date '+%Y-%m-%d %H:%M')"
STATUS="FAILED"          # overwritten on success
BODY=""                  # email body, built up as we go

log() {
    echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] rebuild_exports: $1"
    BODY+="$1"$'\n'
}

send_mail() {
    local rc=$?
    [ "$STATUS" = "FAILED" ] && log "exit code $rc"
    {
        echo "To: $TO"
        echo "Subject: [${HOST}] Immich export rebuild ${STATUS} -- $(date '+%Y-%m-%d %H:%M')"
        echo ""
        echo "Started: $STARTED   Finished: $(date '+%Y-%m-%d %H:%M')"
        echo ""
        printf '%s' "$BODY"
        echo ""
        echo "Full log: ~/.cache/immich-export/export_archive.log on $HOST"
    } | sudo -n /usr/bin/msmtp --account=icloud "$TO" \
        || echo "rebuild_exports: WARNING: mail send failed"
}

mkdir -p "$(dirname "$LOCK")"
exec 9>"$LOCK"
if ! flock -n 9; then
    echo "rebuild_exports: another rebuild is already running — exiting."
    exit 1
fi

trap send_mail EXIT
log "=== start ==="

# 1. Preflight: Immich reachable and key can read albums. Nothing is touched if this fails.
if [ ! -s "$KEY_FILE" ]; then
    log "ABORT: $KEY_FILE missing or empty. Exports left untouched."
    exit 1
fi
CODE=$(curl -s -o /dev/null -m 30 -w '%{http_code}' \
    -H "x-api-key: $(tr -d '[:space:]' < "$KEY_FILE")" "$IMMICH_URL/api/albums" || true)
if [ "$CODE" != "200" ]; then
    log "ABORT: Immich API check returned HTTP $CODE. Exports left untouched."
    exit 1
fi
log "Immich API OK."

# 2. Clear what a failed run left behind, and make sure there is room.
for d in "$FLAT" "$MULTI"; do
    if [ -d "$d.old" ]; then
        log "ABORT: $d.old exists: an earlier swap did not finish. Look at it first; nothing was changed."
        exit 1
    fi
    if [ -d "$d.new" ]; then
        log "removing unfinished $d.new"
        rm -rf "$d.new"
    fi
    mkdir -p "$d.new"
done
NEED_KB=$(( $(du -sk /mnt/immich-data/immich/images/upload | cut -f1) * 11 / 10 ))
FREE_KB=$(df -k --output=avail "$EXPORT_ROOT" | tail -1)
if [ "$FREE_KB" -lt "$NEED_KB" ]; then
    log "ABORT: $((FREE_KB / 1048576)) GB free, about $((NEED_KB / 1048576)) GB needed. The previous export is untouched."
    exit 1
fi

# 3. Build. export_archive.py prints "Done. N assets processed. ... E errors -> <errfile>."
log "running export_archive.py"
set +e
SUMMARY="$("$EXPORT_SCRIPT" --multi-output "$MULTI.new" --flat-output "$FLAT.new" 2>&1)"
RC=$?
set -e
log "export_archive.py exited $RC: $SUMMARY"
ERR_FILE="$(sed -n 's/.* errors -> \(.*\)\.$/\1/p' <<<"$SUMMARY")"
if [ -n "$ERR_FILE" ] && [ -s "$ERR_FILE" ]; then
    log "first error lines from $ERR_FILE:"
    while IFS= read -r line; do log "  $line"; done < <(head -20 "$ERR_FILE")
fi
if [ "$RC" -ne 0 ]; then
    log "Export did not finish. The previous export is untouched."
    exit "$RC"
fi

# 4. Check every file against Immich and the originals.
log "running export_check.py"
set +e
CHECK="$(python3 "$CHECK_SCRIPT" --flat "$FLAT.new" --multi "$MULTI.new" --report "$REPORT" 2>&1)"
RC=$?
set -e
log "$CHECK"
if [ "$RC" -ne 0 ]; then
    log "The check failed, so the previous export stays in place. Details: $REPORT/details.tsv; new files: $FLAT.new"
    exit "$RC"
fi

# 5. Swap.
FLAT_N=$(find "$FLAT.new" -type f | wc -l)
MULTI_N=$(find "$MULTI.new" -type f | wc -l)
rm -f "$MARKER"
for d in "$FLAT" "$MULTI"; do
    if [ -d "$d" ]; then mv "$d" "$d.old"; fi
    mv "$d.new" "$d"
    mv "$d.new.manifest.json" "$d.manifest.json"
done
echo "completed $(date -u +%Y-%m-%dT%H:%M:%SZ) flat=$FLAT_N multi=$MULTI_N" > "$MARKER"
STATUS="OK"
log "New export in place: export_flat=$FLAT_N export_multi=$MULTI_N files. The FleetNAS push will run."
rm -rf "$FLAT.old" "$MULTI.old" || log "WARNING: could not remove $FLAT.old / $MULTI.old"
log "=== done ==="
