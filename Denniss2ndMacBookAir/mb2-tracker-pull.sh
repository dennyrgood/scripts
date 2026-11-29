#!/bin/bash
# mb2-tracker-pull.sh — copy the newest BRP tracker from OneDrive to the local canonical copy that the
# usage-evidence reports read (~/Documents/BRP-tracker/BRP_Hoofdverblijf_Tracker.xlsx).
# Run it in Terminal after editing the tracker (an interactive run can download a cloud-only OneDrive file;
# the background job can't). The replaced local copy is kept as a dated backup next to it.
set -u
TDIR="$HOME/Library/CloudStorage/OneDrive-Personal/DropBoxReplacement/MathesDropBox/0PrintDelete/DHM Specific/Spuistraat"
DST="$HOME/Documents/BRP-tracker/BRP_Hoofdverblijf_Tracker.xlsx"
SRC=$(ls -t "$TDIR"/BRP_Hoofdverblijf_Tracker*.xlsx 2>/dev/null | grep -viE '(^|[^a-z])(old|copy)([^a-z]|$)' | head -1)
[ -n "$SRC" ] || { echo "No tracker found in $TDIR"; exit 1; }
mkdir -p "$(dirname "$DST")"
tmp="$DST.incoming"
cp -p "$SRC" "$tmp" || { echo "Copy failed (is OneDrive running?)"; exit 1; }
[ "$(head -c 2 "$tmp")" = PK ] || { rm -f "$tmp"; echo "Copied file isn't a valid .xlsx (still syncing?). Try again in a minute."; exit 1; }
if [ -f "$DST" ]; then
  if cmp -s "$tmp" "$DST"; then rm -f "$tmp"; echo "Already up to date: $(basename "$SRC")"; exit 0; fi
  mkdir -p "$(dirname "$DST")/previous"
  mv "$DST" "$(dirname "$DST")/previous/BRP_Hoofdverblijf_Tracker-$(stat -f '%Sm' -t '%Y%m%d-%H%M' "$DST").xlsx"
fi
mv "$tmp" "$DST"
echo "Updated local tracker from: $(basename "$SRC") (saved $(stat -f '%Sm' -t '%Y-%m-%d %H:%M' "$DST"))"
