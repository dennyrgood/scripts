#!/bin/bash
# Share the Plex folder on mgc over SMB (guest, read-write), like mmm's PlexServer.
# Usage: share-plex-smb.sh [folder]   (default /Volumes/GC_Media/PlexServer)
set -e
DIR="${1:-/Volumes/GC_Media/PlexServer}"
[ -d "$DIR" ] || { echo "No such folder: $DIR"; ls /Volumes; exit 1; }
sudo sharing -a "$DIR" -S PlexServer -s 001 -g 001
sharing -l | grep -B1 -A8 "PlexServer"
