#!/bin/bash
# Created: 2026-12-29 — copies FleetDev's ~/claude-sessions (the session inventory: transcripts of every machine, many of
# them the only copy left) to FleetNAS misc/claude-sessions. Daily 05:45, after the 04:20 refresh, via
# launchagents/com.dennis.claude-sessions-copy-to-nas.plist. fleetdev-nightly-summary.sh reports the result at 07:00.
#
# Shape follows money-copy-to-nas.sh: NAS-only key, never --delete, half-sent files wait in .rsync-partial.
# Left out: what can be rebuilt (the unzipped web export) and the reopen scripts.
#
# To restore: rsync the folder back to ~/claude-sessions, then run find-sessions --no-launch.
#   claude-sessions-copy-to-nas.sh            copy, then compare file list and sizes, and the index by SHA-256
#   claude-sessions-copy-to-nas.sh --verify   the same, but compare every file by checksum (a few minutes)
set -euo pipefail

SRC="$HOME/claude-sessions"
DEST_HOST="dhm@192.168.178.123"
SSH_OPTS="ssh -i $HOME/.ssh/id_ed25519_fleetnas -o BatchMode=yes -o LogLevel=ERROR -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3"
DEST_RSYNC="$DEST_HOST:misc/claude-sessions/"            # UGOS's rsync: share name, no /volume1
DEST_PATH="/volume1/misc/claude-sessions"                 # plain ssh commands: the real path
RSYNC="rsync"
[ -x /opt/homebrew/bin/rsync ] && RSYNC=/opt/homebrew/bin/rsync
ARGS=(-rlt --timeout=600 --partial-dir=.rsync-partial --exclude=.rsync-partial/ --exclude=/open/ --exclude=/machines/WEB/extracted/
      --exclude='.upload-*' --exclude='*.tmp' --exclude=.DS_Store --exclude='/refresh*.log' -e "$SSH_OPTS")
OUT="$(mktemp)"; trap 'rm -f "$OUT"' EXIT

log() { echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] $1"; }

log "=== claude-sessions: FleetDev -> FleetNAS misc/claude-sessions ==="
if [ ! -s "$SRC/INDEX.jsonl" ]; then
    log "FAIL nothing to send: no $SRC/INDEX.jsonl"; exit 1
fi
if ! $SSH_OPTS -n "$DEST_HOST" "mkdir -p '$DEST_PATH'"; then
    log "FAIL can't reach $DEST_HOST over SSH without a password, or can't make $DEST_PATH"; exit 1
fi
if ! "$RSYNC" "${ARGS[@]}" --itemize-changes "$SRC/" "$DEST_RSYNC" > "$OUT" 2>&1; then
    log "FAIL rsync: $(tail -1 "$OUT")"; exit 1
fi
log "$(grep -cE '^[<>]f' "$OUT" || true) file(s) sent"

# Ask rsync again, without sending: anything it would still send did not arrive whole.
CHECK=(); [ "${1:-}" = "--verify" ] && CHECK=(--checksum)
if ! "$RSYNC" "${ARGS[@]}" ${CHECK[@]+"${CHECK[@]}"} --dry-run --itemize-changes "$SRC/" "$DEST_RSYNC" > "$OUT" 2>&1; then
    log "FAIL check: $(tail -1 "$OUT")"; exit 1
fi
LEFT=$(grep -cE '^[<>]f' "$OUT" || true)
HERE=$(shasum -a 256 "$SRC/INDEX.jsonl" | cut -d' ' -f1)
THERE=$($SSH_OPTS -n "$DEST_HOST" "sha256sum '$DEST_PATH/INDEX.jsonl'" 2>/dev/null | cut -d' ' -f1 || true)
if [ "$LEFT" -ne 0 ] || [ "$HERE" != "$THERE" ]; then
    log "FAIL the NAS copy differs: $LEFT file(s) not the same, index $([ "$HERE" = "$THERE" ] && echo matches || echo differs)"; exit 1
fi
log "checked: all files there${1:+ (by checksum)}, index matches"
log "=== done ==="
