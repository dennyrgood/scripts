#!/bin/bash
# rebuild_exports.sh
# Created: 2026-12-17 UTC
#
# Monthly rebuild of export_flat/export_multi from live Immich (wbu user cron,
# 07:00 on the 18th; push_exports_to_fleetnas.sh pushes the result at 07:00 on the 19th).
# Emails the result (success or failure) via sudo msmtp, same account as the health monitor.
#
# Why wipe first: export_archive.py never overwrites. If a destination file
# already exists, resolve_dest() writes a second copy named <stem>_<id6><ext>,
# so re-running into a populated tree duplicates nearly every photo (~200 GB).
# It also never deletes, so photos removed/untagged/renamed in Immich would
# linger as orphans (export_audit.py, 2026-12-17: 3,082 in flat, 4,506+ in multi).
# Emptying both trees first makes each run an exact copy of what's active in
# Immich right now, and needs no extra disk space.
#
# Completion marker: $MARKER is deleted at the very start and only written back when
# the export ran to the end AND export_flat holds >= MIN_PCT% of the assets it processed.
# The FleetNAS push scripts refuse to run without it, so a half-built export can never
# be mirrored (with --delete) over the good copy on FleetNAS. The marker lives OUTSIDE
# the export trees so it is never itself pushed.
#
# Safety: checks Immich + the API key BEFORE deleting anything, and only ever
# empties the two exact paths below (contents only, the dirs themselves stay).

set -euo pipefail

EXPORT_ROOT="/mnt/immich-data/immich"
FLAT="$EXPORT_ROOT/export_flat"
MULTI="$EXPORT_ROOT/export_multi"
MARKER="$EXPORT_ROOT/.export_complete"
MIN_PCT=98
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
rm -f "$MARKER"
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

# 2. Empty both export trees (contents only).
for d in "$FLAT" "$MULTI"; do
    if [ -d "$d" ]; then
        log "emptying $d ($(find "$d" -type f | wc -l) files)"
        find "$d" -mindepth 1 -delete
    else
        mkdir -p "$d"
    fi
done

# 3. Rebuild. export_archive.py prints only its one-line summary to stdout:
#    "Done. N assets processed. ... E errors -> <errfile>."
log "running export_archive.py"
set +e
SUMMARY="$("$EXPORT_SCRIPT" --multi-output "$MULTI" --flat-output "$FLAT" 2>&1)"
RC=$?
set -e
log "export_archive.py exited $RC: $SUMMARY"

FLAT_N=$(find "$FLAT" -type f | wc -l)
MULTI_N=$(find "$MULTI" -type f | wc -l)
log "files now: export_flat=$FLAT_N  export_multi=$MULTI_N"

ERR_FILE="$(sed -n 's/.* errors -> \(.*\)\.$/\1/p' <<<"$SUMMARY")"
if [ -n "$ERR_FILE" ] && [ -s "$ERR_FILE" ]; then
    log "first error lines from $ERR_FILE:"
    while IFS= read -r line; do log "  $line"; done < <(head -20 "$ERR_FILE")
fi

if [ "$RC" -ne 0 ]; then
    log "Export did not finish — NO completion marker; the FleetNAS push will skip."
    exit "$RC"
fi

ASSETS=$(sed -n 's/^Done\. \([0-9]*\) assets processed.*/\1/p' <<<"$SUMMARY")
if [ -z "$ASSETS" ] || [ "$ASSETS" -eq 0 ] || [ $((FLAT_N * 100)) -lt $((ASSETS * MIN_PCT)) ]; then
    log "export_flat has $FLAT_N files for ${ASSETS:-?} assets (< ${MIN_PCT}%) — NO completion marker; the FleetNAS push will skip."
    exit 1
fi

echo "completed $(date -u +%Y-%m-%dT%H:%M:%SZ) assets=$ASSETS flat=$FLAT_N multi=$MULTI_N" > "$MARKER"
STATUS="OK"
log "Completion marker written — the FleetNAS push will run."
log "=== done ==="
