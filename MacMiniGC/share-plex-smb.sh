#!/bin/bash
# Share the Plex media folders on mgc over SMB (guest, read-write), one share per folder.
# Usage: share-plex-smb.sh [folder ...]   (default: Series and Videos on GC_Media)
set -e
if [ $# -eq 0 ]; then
  set -- /Volumes/GC_Media/Series /Volumes/GC_Media/Videos
fi
for DIR in "$@"; do
  [ -d "$DIR" ] || { echo "No such folder: $DIR"; exit 1; }
  NAME="$(basename "$DIR")"
  if sharing -l | grep -qx "path:		$DIR"; then
    echo "Already shared: $DIR"
  else
    sudo sharing -a "$DIR" -S "$NAME" -s 001 -g 001
  fi
done
sharing -l | grep -E "^(name|path)"
