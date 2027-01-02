#!/bin/bash
# mb2-usage-evidence-offsite.sh — created 2027-01-02. Runs at the end of each daily snapshot
# (mb2-usage-evidence-snapshot.sh), or by hand. Three things:
#
#   1. Copies ~/Documents/usage-evidence/ to FleetNAS /volume1/misc/usage-evidence-mb2/.
#      One way, never --delete: files removed on mb2 stay on the NAS. The parse cache
#      (rolling/.parsed-cache, rebuilt by the reports) is left out. Then checks that nothing
#      is left to send and that the newest snapshot's manifest matches on the NAS.
#   2. Appends one line per snapshot to RECEIVED-ON-FLEETNAS.txt in that folder, with the
#      time taken from the NAS's own clock: a second, independent record of when each
#      snapshot existed and its manifest hash. mb2 has no file of that name, so the copy
#      never touches it.
#   3. Emails the snapshot's manifest hash to the alert address: a dated third-party record
#      (the mail provider's receipt) that the snapshot existed in that state on that day.
#
# The result goes to ~/Library/Logs/mb2_usage_evidence_offsite.status ("OK <stamp> ..." or
# "FAIL <stamp> <reason>"); mb2-health-monitor.sh alerts on FAIL or when it falls behind.
# Nothing here writes into a snapshot folder: those are sealed by their manifest.
#
# Usage: mb2-usage-evidence-offsite.sh [ROOT]          (ROOT default ~/Documents/usage-evidence)
#        mb2-usage-evidence-offsite.sh --verify [ROOT] (also compare every file by checksum; slow)
set -u
PATH=/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin
VERIFY=0
[ "${1:-}" = "--verify" ] && { VERIFY=1; shift; }
ROOT="${1:-$HOME/Documents/usage-evidence}"
STATUS="$HOME/Library/Logs/mb2_usage_evidence_offsite.status"
TO="dennyrgood@yahoo.com"
MSMTP="/opt/homebrew/bin/msmtp"

DEST_HOST="dhm@192.168.178.123"       # FleetNAS, reached over the Tailscale subnet route
SSH_OPTS="ssh -i $HOME/.ssh/id_ed25519_fleetnas -o BatchMode=yes -o LogLevel=ERROR -o ConnectTimeout=15 -o ServerAliveInterval=5 -o ServerAliveCountMax=6"
DEST_RSYNC="$DEST_HOST:misc/usage-evidence-mb2/"   # UGOS's rsync: share name, no /volume1
DEST_PATH="/volume1/misc/usage-evidence-mb2"        # plain ssh commands: the real path
RSYNC=rsync
[ -x /opt/homebrew/bin/rsync ] && RSYNC=/opt/homebrew/bin/rsync
ARGS=(-rlt --timeout=600 --partial-dir=.rsync-partial --exclude=.rsync-partial/ --exclude=/rolling/.parsed-cache/
      --exclude=.DS_Store -e "$SSH_OPTS")
OUT="$(mktemp)"; trap 'rm -f "$OUT"' EXIT

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1"; }

# Newest completed snapshot (MANIFEST-HASH.txt is written last).
SNAP=""
for d in $(ls -d "$ROOT"/20[0-9][0-9]-*_* 2>/dev/null | sort -r); do
    [ -f "$d/MANIFEST-HASH.txt" ] && { SNAP="$d"; break; }
done
if [ -z "$SNAP" ]; then
    log "FAIL no completed snapshot under $ROOT"; echo "FAIL - no completed snapshot" > "$STATUS"; exit 1
fi
STAMP="$(basename "$SNAP")"
HASH="$(cat "$SNAP/MANIFEST-HASH.txt")"
log "=== usage evidence $STAMP -> FleetNAS $DEST_PATH ==="

# --- 1 + 2: copy, check, record on the NAS ---
NAS=""
if ! $SSH_OPTS -n "$DEST_HOST" "mkdir -p '$DEST_PATH'"; then
    NAS="can't reach FleetNAS over SSH, or can't make $DEST_PATH"
elif ! "$RSYNC" "${ARGS[@]}" --itemize-changes "$ROOT/" "$DEST_RSYNC" > "$OUT" 2>&1; then
    NAS="rsync: $(tail -1 "$OUT")"
else
    SENT=$(grep -cE '^[<>]f' "$OUT" || true)
    log "$SENT file(s) sent"
    CHECK=(); [ "$VERIFY" = 1 ] && CHECK=(--checksum)
    if ! "$RSYNC" "${ARGS[@]}" ${CHECK[@]+"${CHECK[@]}"} --dry-run --itemize-changes "$ROOT/" "$DEST_RSYNC" > "$OUT" 2>&1; then
        NAS="check: $(tail -1 "$OUT")"
    else
        LEFT=$(grep -cE '^[<>]f' "$OUT" || true)
        THERE=$($SSH_OPTS -n "$DEST_HOST" "sha256sum '$DEST_PATH/$STAMP/SHA256SUMS.txt'" 2>/dev/null | cut -d' ' -f1)
        if [ "$LEFT" -ne 0 ]; then NAS="$LEFT file(s) differ on the NAS after the copy"
        elif [ "$THERE" != "$HASH" ]; then NAS="manifest of $STAMP differs on the NAS"
        elif ! $SSH_OPTS -n "$DEST_HOST" "cd '$DEST_PATH' && { grep -q ' received $STAMP ' RECEIVED-ON-FLEETNAS.txt 2>/dev/null || echo \"\$(date -u '+%Y-%m-%d %H:%M:%SZ') received $STAMP $HASH\" >> RECEIVED-ON-FLEETNAS.txt; }"; then
            NAS="copied, but couldn't write RECEIVED-ON-FLEETNAS.txt"
        fi
    fi
fi
if [ -z "$NAS" ]; then log "FleetNAS copy OK, manifest matches"; else log "FleetNAS FAIL $NAS"; fi

# --- 3: email the manifest hash ---
MAIL_OK=1
{
    echo "Subject: [denniss-2nd-macbook-air] usage evidence $STAMP manifest $HASH"
    echo ""
    echo "Daily record of the mb2 usage-evidence archive."
    echo ""
    echo "Snapshot:      $STAMP"
    echo "Manifest hash: $HASH"
    echo "  (SHA-256 of $STAMP/SHA256SUMS.txt, which lists the SHA-256 of every file in that snapshot)"
    echo ""
    if [ -z "$NAS" ]; then echo "FleetNAS copy: OK, manifest matches ($DEST_PATH)"
    else echo "FleetNAS copy: FAILED - $NAS"; fi
    echo ""
    echo "To check later: shasum -a 256 $STAMP/SHA256SUMS.txt must print the hash above,"
    echo "and shasum -a 256 -c SHA256SUMS.txt inside that folder must report every file OK."
    echo ""
    echo "Last 7 snapshots (manifest-hash-log.txt):"
    tail -7 "$ROOT/manifest-hash-log.txt"
} | "$MSMTP" -a icloud "$TO" || MAIL_OK=0
[ "$MAIL_OK" = 1 ] && log "email sent to $TO" || log "email FAILED"

# --- status for the health monitor ---
if [ -z "$NAS" ] && [ "$MAIL_OK" = 1 ]; then
    echo "OK $STAMP $HASH" > "$STATUS"; log "=== done ==="; exit 0
fi
R=""; [ -n "$NAS" ] && R="FleetNAS: $NAS"; [ "$MAIL_OK" = 0 ] && R="${R:+$R; }email not sent"
echo "FAIL $STAMP $R" > "$STATUS"; log "=== done with errors ==="; exit 1
