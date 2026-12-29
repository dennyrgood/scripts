#!/bin/bash
# export_both_to_fleetnas.sh
# Created: 2026-12-29 UTC
#
# Pushes export_flat AND export_multi from WBU to FleetNAS in one rsync, then
# verifies. Runs ON WorkBenchUnix. One-way push. Called weekly by
# push_exports_to_fleetnas.sh; replaces the separate export_flat_to_fleetnas.sh and
# export_multi_to_fleetnas.sh there (2 h 09 min on 2026-12-29).
#
# Why one rsync: on WBU each photo exists once and is hard-linked into its folders in
# both trees. -H keeps those links on FleetNAS, but only between files in the SAME
# rsync run. So the NAS reads, receives and stores each photo once, not about 3.6 times.
#
# Background on the patched UGOS rsync: backup_immich_images_to_fleetnas.sh.
set -euo pipefail

SRC_ROOT="/mnt/immich-data/immich"
TREES=(export_flat export_multi)
DEST_HOST="dhm@192.168.178.123"
SSH_KEY="/home/dhm/.ssh/id_ed25519_fleetnas"
SSH_OPTS="ssh -i $SSH_KEY -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3"
# Share name without /volume1: the UGOS rsync rejects absolute paths. This folder also
# holds images/, postgres-dumps/ and more. The trees below are passed WITHOUT a trailing
# slash, which limits --delete to export_flat/ and export_multi/. Never replace them
# with "$SRC_ROOT/".
DEST="$DEST_HOST:immich/"

# The real guard against mirroring a broken export is the completion marker, not this cap.
MAX_DELETE=100000
EXPORT_MARKER="$SRC_ROOT/.export_complete"
IOWAIT_THRESHOLD=20

LOG_DIR="/home/dhm/.cache/fleetnas-sync"
LOG_FILE="$LOG_DIR/fleetnas_export_both_$(date -u +%Y%m%d_%H%M%SZ).log"
DRIFT_FILE="$LOG_DIR/export-both-drift.txt"
mkdir -p "$LOG_DIR"

log() {
    echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] $1" | tee -a "$LOG_FILE"
}

exec 9>"$LOG_DIR/export_both.lock"
if ! flock -n 9; then
    log "SKIPPED: another export push is already running."
    exit 1
fi

log "=== Starting export_flat + export_multi sync: WBU -> FleetNAS ==="

# 1. Is WBU healthy enough to be trusted as a source? Its own I/O distress corrupted
#    data mid-transfer on 2026-07-23. Both signals are needed: a healthy backup can
#    sit in D-state without high iowait.
read -r _ a1 b1 c1 i1 w1 _ < /proc/stat
sleep 1
read -r _ a2 b2 c2 i2 w2 _ < /proc/stat
DT=$(( (a2+b2+c2+i2+w2) - (a1+b1+c1+i1+w1) ))
IOWAIT_PCT=$(( DT > 0 ? (w2 - w1) * 100 / DT : 0 ))
DSTATE=$(ps -eo stat= | grep -c "^D" || true)
log "WBU health: iowait=${IOWAIT_PCT}% D-state-procs=${DSTATE}"
if [ "$IOWAIT_PCT" -gt "$IOWAIT_THRESHOLD" ] && [ "$DSTATE" -gt 0 ]; then
    log "SKIPPED: WBU looks like it's in I/O distress. FleetNAS is untouched."
    exit 1
fi

# 2. Only push a finished export: --delete with a half-built one would wipe the NAS copy.
if [ ! -f "$EXPORT_MARKER" ]; then
    log "SKIPPED: no completion marker ($EXPORT_MARKER): the last rebuild did not finish. FleetNAS is untouched."
    exit 3
fi
log "Export marker: $(cat "$EXPORT_MARKER")"
for t in "${TREES[@]}"; do
    if [ ! -d "$SRC_ROOT/$t" ]; then
        log "ABORTED: $SRC_ROOT/$t does not exist. FleetNAS is untouched."
        exit 1
    fi
done
cd "$SRC_ROOT"

# --no-perms/--no-owner/--no-group: the UGREEN share forces its own mode and group, so
# comparing them would flag every file. Used by both the sync and the verification.
COMMON=(-aH --no-perms --no-owner --no-group --delete -e "$SSH_OPTS")

# 3. Sync. --checksum: a photo whose only change is its rotation keeps its size and its
#    date, so the default comparison misses it.
log "Syncing (--checksum, hard links kept, --max-delete=$MAX_DELETE)..."
RC=0
STATS="$(rsync "${COMMON[@]}" --checksum --max-delete="$MAX_DELETE" --stats \
    "${TREES[@]}" "$DEST" 2>>"$LOG_FILE")" || RC=$?
while IFS= read -r line; do
    log "  $line"
done < <(grep -E '^(Number of (files|created|deleted|regular)|Total (file|transferred))' <<<"$STATS" || true)
if [ "$RC" -eq 25 ]; then
    log "ABORTED: rsync reached --max-delete=$MAX_DELETE, so some deletions were left undone. Check that they are intended, then rerun by hand with a higher limit."
    exit 1
fi
if [ "$RC" -ne 0 ]; then
    log "WARNING: rsync exited with code $RC. See $LOG_FILE. Verifying anyway to see what is missing."
fi

# 4. Verify by size, date and hard links, without re-reading the contents: rsync checks
#    each file as it arrives, and the next push compares all contents again.
log "Sync finished. Verifying names, sizes, dates and links..."
VRC=0
CHANGES="$(rsync "${COMMON[@]}" -n --out-format='%i|%n' "${TREES[@]}" "$DEST" 2>>"$LOG_FILE")" || VRC=$?
if [ "$VRC" -ne 0 ]; then
    log "WARNING: the verification itself failed (rsync exit $VRC). See $LOG_FILE."
    exit 1
fi
grep -vE '^(\.d|$)' <<<"$CHANGES" > "$DRIFT_FILE" || true   # .d = folder dates, noise
DRIFT_COUNT=$(wc -l < "$DRIFT_FILE")
if [ "$DRIFT_COUNT" -gt 0 ]; then
    log "WARNING: $DRIFT_COUNT path(s) still differ between WBU and FleetNAS (first 50; all in $DRIFT_FILE):"
    while IFS= read -r f; do log "  DRIFT: $f"; done < <(head -50 "$DRIFT_FILE")
    exit 1
fi
log "Verification complete: FleetNAS matches WBU (0 differences)."
[ "$RC" -eq 0 ] || exit "$RC"
log "=== export_flat + export_multi sync to FleetNAS complete ==="
