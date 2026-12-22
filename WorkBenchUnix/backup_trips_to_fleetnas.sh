#!/bin/bash
# Created: 2026-12-22 UTC. Pushes the trip map pages from WBU to FleetNAS:
#   ~/trips       locked pages served at the Funnel /trips/ path (rebuilt by trip_publish.py)
#   ~/trips-orig  the original unlocked pages with embedded photos (the only copy of them)
# Same key and LAN address as backup_immich_images_to_fleetnas.sh. No --delete on purpose:
# the folders are tiny, and a page removed here should survive on the NAS (FleetNAS also
# takes Btrfs snapshots of /volume1/immich).
set -e

DEST_HOST="dhm@192.168.178.123"
SSH_KEY="/home/dhm/.ssh/id_ed25519_fleetnas"
SSH_OPTS="ssh -i $SSH_KEY -o ConnectTimeout=10 -o ServerAliveInterval=5 -o ServerAliveCountMax=3"

for d in trips trips-orig; do
    [ -d "/home/dhm/$d" ] || { echo "missing /home/dhm/$d"; exit 1; }
    rsync -a --no-perms -e "$SSH_OPTS" "/home/dhm/$d/" "$DEST_HOST:immich/$d/"
    echo "[$(date -u +%Y-%m-%dT%H:%M:%SZ)] pushed $d"
done
