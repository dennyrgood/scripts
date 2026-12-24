#!/bin/bash
# Created: 2026-12-23. One-off backup to take right before an Immich upgrade.
# Runs ON WorkBenchUnix, by hand, as dhm (no sudo). NOT for cron.
#
#   backup_immich_pre_upgrade.sh --check           checks only: stops and writes nothing
#   backup_immich_pre_upgrade.sh                   back up, then start Immich again
#   backup_immich_pre_upgrade.sh --leave-stopped   upgrade day: Immich stays stopped after success
#   add --with-programs                            also save Docker images + AI models (~17 GB more)
#
# What it saves, in a new folder per run, on wbu AND on FleetNAS:
#   immich-dump.sql.zst    full database dump, taken with Immich stopped
#   postgres-data.tar.zst  raw database folder, taken with Postgres stopped (fastest way back)
#   immich-app.tar.zst     docker-compose.yml, .env and the other files in ~/immich-app
#   undo-data.tar.zst      ~/sideways_review (without thumbnails/previews) and ~/takeout-review, if present
#   crontab-dhm.txt, VERSIONS.txt, SHA256SUMS
# Photos are NOT copied here: backup_immich_images_to_fleetnas.sh does that nightly.
# This script only reports whether that copy is current.
#
# It has its own folder because the nightly job keeps only the newest 2 dumps on FleetNAS.
# It never deletes anything, here or on the NAS. Old runs are removed by hand.
# The backup holds the database password (.env): keep the folder private.
#
# Avoid 02:00-07:00 (dump, backup and CWHU sync jobs) and 23:30 (person_albums.py).
# On any failure the trap starts Immich again, also with --leave-stopped.
set -euo pipefail
umask 077

APP_DIR="/home/dhm/immich-app"
LOCAL_BASE="/mnt/immich-data/immich/pre-upgrade"
IMAGES_DIR="/mnt/immich-data/immich/images/"
DEST_HOST="dhm@192.168.178.123"
SSH_KEY="/home/dhm/.ssh/id_ed25519_fleetnas"
SSH_ARGS=(-i "$SSH_KEY" -o BatchMode=yes -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3)
# rsync on UGOS wants the share name, ssh wants the real path. See the long comment in
# backup_immich_images_to_fleetnas.sh.
DEST_SHARE="immich/pre-upgrade"
DEST_PATH="/volume1/immich/pre-upgrade"
DUMP_MARKER="PostgreSQL database cluster dump complete"

CHECK=0; LEAVE_STOPPED=0; WITH_PROGRAMS=0
for arg in "$@"; do
    case "$arg" in
        --check) CHECK=1 ;;
        --leave-stopped) LEAVE_STOPPED=1 ;;
        --with-programs) WITH_PROGRAMS=1 ;;
        *) echo "Unknown option: $arg (see the top of this script)"; exit 2 ;;
    esac
done

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*"; }
die() { log "ERROR: $*"; exit 1; }
nas() { ssh -n "${SSH_ARGS[@]}" "$DEST_HOST" "$@"; }

# `docker compose start`, not `up -d`: start only restarts the existing containers, so an
# .env already edited for the new version cannot trigger the upgrade from here.
STOPPED=0
start_immich() {
    log "Starting Immich again..."
    (cd "$APP_DIR" && docker compose start) || { log "ERROR: Immich did NOT start. Run: cd $APP_DIR && docker compose start"; return 1; }
    STOPPED=0
    for _ in $(seq 36); do
        if curl -fsS -m 5 http://localhost:2283/api/server/ping >/dev/null 2>&1; then
            log "Immich is answering."
            return 0
        fi
        sleep 5
    done
    log "WARNING: Immich started but is not answering after 3 minutes. Check: docker logs immich_server"
}
on_exit() {
    rc=$?
    trap - EXIT
    if [ "$STOPPED" = 1 ]; then start_immich || rc=1; fi
    if [ "$rc" -ne 0 ]; then log "FAILED (exit $rc). Do not upgrade on the strength of this run."; fi
    exit "$rc"
}
trap on_exit EXIT
trap 'exit 130' INT
trap 'exit 143' TERM HUP

# ---------- 1. checks, nothing is touched yet ----------
[ "$(id -un)" = dhm ] || die "run as dhm, not with sudo"
for c in immich_server immich_postgres immich_redis immich_machine_learning; do
    [ "$(docker inspect -f '{{.State.Running}}' "$c" 2>/dev/null)" = true ] || die "container $c is not running"
done
for d in "$APP_DIR" "$IMAGES_DIR"; do
    [ -d "$d" ] || die "folder missing: $d"
done
mountpoint -q /mnt/immich-data || die "/mnt/immich-data is not mounted"

PG_IMAGE=$(docker inspect -f '{{.Image}}' immich_postgres)
PG_DATA=$(docker inspect -f '{{range .Mounts}}{{if eq .Destination "/var/lib/postgresql/data"}}{{.Source}}{{end}}{{end}}' immich_postgres)
[ -d "$PG_DATA" ] || die "could not find the database folder"
SERVER_IMAGE=$(docker inspect -f '{{.Config.Image}}' immich_server)
VERSION=${SERVER_IMAGE##*:}

NEED_GB=15; [ "$WITH_PROGRAMS" = 1 ] && NEED_GB=40
FREE_GB=$(df -BG --output=avail /mnt/immich-data | tail -1 | tr -dc 0-9)
[ "$FREE_GB" -ge "$NEED_GB" ] || die "only $FREE_GB GB free on /mnt/immich-data, want $NEED_GB"
# Can the backup folders be created? Asked here so that --check catches a permission problem.
[ -w "$(dirname "$LOCAL_BASE")" ] || die "not allowed to write in $(dirname "$LOCAL_BASE")"
[ ! -e "$LOCAL_BASE" ] || [ -w "$LOCAL_BASE" ] || die "not allowed to write in $LOCAL_BASE"
nas "test -w '$(dirname "$DEST_PATH")' && { test ! -e '$DEST_PATH' || test -w '$DEST_PATH'; }" \
    || die "not allowed to write in $DEST_PATH on FleetNAS"
NAS_FREE_KB=$(nas "df -Pk /volume1 | tail -1" | awk '{print $4}') || die "cannot reach FleetNAS"
[ "$NAS_FREE_KB" -ge $((NEED_GB * 1024 * 1024)) ] || die "FleetNAS has too little free space"

RUN="${VERSION}_$(date +%Y-%m-%d_%H%M%S)"
OUT="$LOCAL_BASE/$RUN"
log "Immich version now: $VERSION"
log "Free: $FREE_GB GB on wbu, $((NAS_FREE_KB / 1024 / 1024)) GB on FleetNAS"
log "Backup folder: $OUT and FleetNAS $DEST_PATH/$RUN"

# How far behind is the nightly photo copy? Dry run (-n): changes nothing on the NAS.
photo_check() {
    local n
    if n=$(rsync -ain --no-perms --delete --exclude=/backups/ -e "ssh ${SSH_ARGS[*]}" \
            "$IMAGES_DIR" "$DEST_HOST:immich/images/" | wc -l); then
        if [ "$n" -eq 0 ]; then
            log "Photos: FleetNAS is up to date."
        else
            log "NOTE: photos: $n difference(s) with FleetNAS. Before upgrading run backup_immich_images_to_fleetnas.sh"
        fi
    else
        log "WARNING: could not compare the photos with FleetNAS."
    fi
}

if [ "$CHECK" = 1 ]; then
    photo_check
    log "Checks passed. Nothing was stopped or written."
    exit 0
fi

# ---------- 2. files that need no downtime ----------
mkdir -p "$LOCAL_BASE"
mkdir "$OUT"      # fails if it exists, so an earlier run is never overwritten
log "Saving settings and undo data..."
tar -C "$(dirname "$APP_DIR")" -cf - "$(basename "$APP_DIR")" | zstd -q -o "$OUT/immich-app.tar.zst"
# Folders of finished cleanups: saved if they are still there.
# data/token is the secret link of the finished review page; no use in a backup.
UNDO=()
for d in sideways_review takeout-review; do [ ! -d "$HOME/$d" ] || UNDO+=("$d"); done
if [ "${#UNDO[@]}" -gt 0 ]; then
    tar -C "$HOME" --exclude=sideways_review/thumbs --exclude=sideways_review/prev \
        --exclude=sideways_review/data/token --exclude=__pycache__ \
        -cf - "${UNDO[@]}" | zstd -q -T0 -o "$OUT/undo-data.tar.zst"
fi
crontab -l > "$OUT/crontab-dhm.txt"
{
    echo "Immich $VERSION, saved $(date)"
    docker inspect -f '{{.Name}} {{.Config.Image}} {{.Image}}' \
        immich_server immich_machine_learning immich_postgres immich_redis
    echo "Database folder: $PG_DATA"
} > "$OUT/VERSIONS.txt"

if [ "$WITH_PROGRAMS" = 1 ]; then
    log "Saving Docker images and AI models (~17 GB, takes a while)..."
    mapfile -t IMAGES < <(docker inspect -f '{{.Config.Image}}' \
        immich_server immich_machine_learning immich_postgres immich_redis)
    docker save "${IMAGES[@]}" | zstd -q -T0 -o "$OUT/docker-images.tar.zst"
    docker exec immich_machine_learning tar -C /cache -cf - . | zstd -q -T0 -o "$OUT/ai-models.tar.zst"
fi

# ---------- 3. database, with Immich stopped ----------
cd "$APP_DIR"
log "Stopping Immich (Postgres stays up for the dump)..."
STOPPED=1
docker compose stop -t 60 immich-server immich-machine-learning

log "Dumping the database..."
docker exec immich_postgres pg_dumpall -U postgres | zstd -q -T0 -o "$OUT/immich-dump.sql.zst"
zstdcat "$OUT/immich-dump.sql.zst" | tail -5 | grep "$DUMP_MARKER" >/dev/null \
    || die "the dump is incomplete (no completion marker)"

log "Stopping Postgres and copying its folder..."
docker compose stop -t 120 database redis
# The folder belongs to the container's own user, so read it through a throwaway
# container (read-only, no network) instead of sudo.
docker run --rm --network none -v "$PG_DATA:/pg:ro" --entrypoint sh "$PG_IMAGE" \
    -c '"$(ls -d /usr/lib/postgresql/*/bin | tail -1)"/pg_controldata /pg' \
    | grep -E 'cluster state: +shut down$' >/dev/null || die "Postgres did not shut down cleanly"
docker run --rm --network none -v "$PG_DATA:/pg:ro" --entrypoint tar "$PG_IMAGE" \
    --numeric-owner -C /pg -cf - . | zstd -q -T0 -o "$OUT/postgres-data.tar.zst"

if [ "$LEAVE_STOPPED" = 0 ]; then start_immich; fi

# ---------- 4. verify, copy to FleetNAS, verify there ----------
log "Checking the archives..."
zstd -tq "$OUT"/*.zst
for f in "$OUT"/*.tar.zst; do
    zstdcat "$f" | tar -tf - >/dev/null || die "unreadable archive: $f"
done
(cd "$OUT" && sha256sum -- *.zst *.txt > SHA256SUMS)

log "Copying to FleetNAS ($(du -sh "$OUT" | cut -f1))..."
nas "mkdir -p '$DEST_PATH' && mkdir '$DEST_PATH/$RUN'"
rsync -rtq --no-perms -e "ssh ${SSH_ARGS[*]}" "$OUT/" "$DEST_HOST:$DEST_SHARE/$RUN/"
log "Verifying checksums on FleetNAS..."
nas "cd '$DEST_PATH/$RUN' && sha256sum -c --quiet SHA256SUMS" || die "the FleetNAS copy does not match"

photo_check
ls -lh "$OUT"
log "DONE. Backup verified on wbu and FleetNAS: $RUN"
if [ "$LEAVE_STOPPED" = 1 ]; then
    STOPPED=0
    log "Immich is STOPPED, as asked. To start the old version: cd $APP_DIR && docker compose start"
fi
