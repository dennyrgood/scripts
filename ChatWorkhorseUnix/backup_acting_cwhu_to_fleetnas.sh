#!/bin/bash
# backup_acting_cwhu_to_fleetnas.sh - nightly backup of cwhu's Immich to FleetNAS, ONLY for
# the time that cwhu stands in for a broken wbu.
# Created: 2026-12-28. Steps and setup: fleet-configs/WorkBenchUnix/REBUILD_WBU.md,
# "wbu is down: run on cwhu meanwhile". NOT in any crontab in normal times.
#
#   ./backup_acting_cwhu_to_fleetnas.sh --check    test everything, change nothing
#   ./backup_acting_cwhu_to_fleetnas.sh            dump the database, copy dump and photos
#
# It writes only to its own folder on FleetNAS (immich/cwhu-acting), never to wbu's images/ or
# postgres-dumps/. Photos are only added there, never deleted. Keeps the newest 3 dumps.
# It refuses to run while cwhu's nightly copy from wbu (restore_from_wbu.sh) is still in the
# crontab: that copy wipes everything added on cwhu, and must be off first.
set -euo pipefail

HOST_WANTED="chatworkhorseunix"
IMAGES="/mnt/immich-data/immich/images"
DUMPS="/mnt/immich-data/immich/postgres-dumps-acting"
NAS="dhm@192.168.178.123"
KEY="/home/dhm/.ssh/id_ed25519_fleetnas"
SHARE="immich/cwhu-acting"            # how FleetNAS's rsync names it (it rejects full paths)
NAS_DIR="/volume1/immich/cwhu-acting" # the same folder for plain ssh commands
KEEP=3
MIN_FREE_GB=10
MARKER="PostgreSQL database cluster dump complete"
MAIL_TO="dennyrgood@yahoo.com"
SSH="ssh -i $KEY -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3"

CHECK=0
case "${1:-}" in
    "") ;;
    --check) CHECK=1 ;;
    *) echo "Unknown option: $1"; exit 2 ;;
esac

STEP="starting"
say() { echo "[$(date '+%F %T')] $*"; }
finish() {
    rc=$?
    [ "$rc" -eq 0 ] && return
    say "FAILED (code $rc) while: $STEP"
    if [ "$CHECK" -eq 0 ]; then
        printf 'To: %s\nSubject: [cwhu] Backup to FleetNAS FAILED while standing in for wbu\n\nFailed while: %s\nNew photos on cwhu are not backed up until this works.\n' \
            "$MAIL_TO" "$STEP" | msmtp --account=icloud "$MAIL_TO" || say "and the mail about it failed too"
    fi
}
trap finish EXIT

STEP="checking that this is cwhu"
[ "$(hostname | tr '[:upper:]' '[:lower:]')" = "$HOST_WANTED" ] || { echo "REFUSED: this is not cwhu"; exit 1; }

STEP="checking that the nightly copy from wbu is off"
if crontab -l 2>/dev/null | grep -vE '^[[:space:]]*#' | grep -q 'restore_from_wbu.sh'; then
    echo "REFUSED: restore_from_wbu.sh is still in the crontab. It would wipe what is new on cwhu."
    exit 1
fi

STEP="waiting for another run of this script"
exec 9>/tmp/backup_acting_cwhu.lock
flock -n 9 || { echo "REFUSED: another run is still busy"; exit 1; }

STEP="checking the photo folder and the database"
[ -d "$IMAGES/upload" ] && [ -d "$IMAGES/library" ] || { echo "REFUSED: $IMAGES looks wrong"; exit 1; }
docker exec immich_postgres pg_isready -h 127.0.0.1 -U postgres >/dev/null

STEP="checking free space on cwhu"
FREE=$(df --output=avail -BG "$IMAGES" | tail -1 | tr -dc 0-9)
[ "$FREE" -ge "$MIN_FREE_GB" ] || { echo "REFUSED: only $FREE GB free on cwhu"; exit 1; }

STEP="logging in to FleetNAS and finding $NAS_DIR/images"
$SSH "$NAS" "test -d '$NAS_DIR/images'"

if [ "$CHECK" -eq 1 ]; then
    STEP="counting what would be copied"
    N=$(rsync -rtin --no-perms -e "$SSH" "$IMAGES/" "$NAS:$SHARE/images/" | grep -c '^[<>]f' || true)
    say "CHECK OK. $FREE GB free here. Files that would be copied: $N"
    exit 0
fi

STEP="dumping the database"
mkdir -p "$DUMPS"
NAME="immich-dump_$(date +%Y-%m-%d_%H%M).sql"
docker exec immich_postgres pg_dumpall -U postgres > "$DUMPS/$NAME.part"
tail -5 "$DUMPS/$NAME.part" | grep -q "$MARKER" || { say "the dump is not complete"; exit 1; }
mv "$DUMPS/$NAME.part" "$DUMPS/$NAME"
say "Database dump: $NAME ($(du -h "$DUMPS/$NAME" | cut -f1))"

# Photos after the dump, so that every photo the dump knows is in the copy.
STEP="copying the photos to FleetNAS"
rsync -rt --no-perms -e "$SSH" "$IMAGES/" "$NAS:$SHARE/images/"

STEP="copying the dump to FleetNAS"
$SSH "$NAS" "mkdir -p '$NAS_DIR/postgres-dumps'"
rsync -t --no-perms -e "$SSH" "$DUMPS/$NAME" "$NAS:$SHARE/postgres-dumps/"
$SSH "$NAS" "tail -5 '$NAS_DIR/postgres-dumps/$NAME'" | grep -q "$MARKER" || { say "the dump on FleetNAS is not complete"; exit 1; }

STEP="checking that nothing is left to copy"
LEFT=$(rsync -rtin --no-perms -e "$SSH" "$IMAGES/" "$NAS:$SHARE/images/" | grep -c '^[<>]f' || true)

# Old dumps go only now, with a good new one in both places.
STEP="removing old dumps"
ls -1t "$DUMPS"/immich-dump_*.sql | tail -n +$((KEEP + 1)) | xargs -r rm --
$SSH "$NAS" "ls -1t '$NAS_DIR'/postgres-dumps/immich-dump_*.sql | tail -n +$((KEEP + 1)) | xargs -r rm --"

say "BACKUP OK. Files still to copy: $LEFT (new uploads during the run are normal)"
