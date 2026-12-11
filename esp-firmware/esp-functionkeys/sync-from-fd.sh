#!/usr/bin/env bash
# sync-from-fd.sh -- make this Mac's ESP32 build setup match fd (FleetDev),
# the master copy, before running ./flash-fkeys.sh. Run on mb2 (or any
# non-fd Mac). Git only carries the sketch; this covers what it doesn't:
#   1. ~/Documents/Arduino/libraries (pinned libs + custom lv_conf.h),
#      mirrored with --delete: a library that exists only here is removed.
#   2. The esp32:esp32 core version.
# Usage: ./sync-from-fd.sh [--check]   (--check = report only, change nothing)
# Hammerspoon init.lua is NOT synced here; compare it by hand if needed.
set -euo pipefail

FD=fleetdev
LIBS="$HOME/Documents/Arduino/libraries"
CHECK=0
[ "${1:-}" = "--check" ] && CHECK=1

if [ "$(hostname -s | tr '[:upper:]' '[:lower:]')" = "$FD" ]; then
  echo "This is fd itself; nothing to sync."; exit 0
fi
if ! ssh -o ConnectTimeout=8 -o BatchMode=yes "$FD" true 2>/dev/null; then
  echo "Cannot reach $FD over ssh. Local libraries and core left as they are."
  exit 1
fi

# 1. Libraries. Only file changes and deletions count, not dir timestamps.
mkdir -p "$(dirname "$LIBS")"
changes=$(rsync -an -i --delete "$FD:Documents/Arduino/libraries" \
  "$(dirname "$LIBS")/" | grep -E '^(>f|cd|\*deleting)' || true)
if [ -z "$changes" ]; then
  echo "Libraries: same as fd."
else
  echo "Libraries differ from fd:"
  echo "$changes" | sed 's/^/  /' | head -40
  n=$(echo "$changes" | wc -l | tr -d ' ')
  [ "$n" -gt 40 ] && echo "  ... ($n entries in total)"
  if [ $CHECK -eq 0 ]; then
    rsync -a --delete "$FD:Documents/Arduino/libraries" "$(dirname "$LIBS")/"
    echo "Libraries: copied from fd."
  fi
fi

# 2. Core version.
core_ver() { awk '$1=="esp32:esp32"{print $2}'; }
fd_core=$(ssh "$FD" 'PATH=/opt/homebrew/bin:$PATH arduino-cli core list' | core_ver)
here_core=$(arduino-cli core list | core_ver)
if [ -z "$fd_core" ]; then
  echo "Core: could not read fd's esp32 core version."; exit 1
elif [ "$fd_core" = "$here_core" ]; then
  echo "Core: esp32 $here_core, same as fd."
else
  echo "Core: fd has esp32 $fd_core, here ${here_core:-none}."
  if [ $CHECK -eq 0 ]; then
    arduino-cli core install "esp32:esp32@$fd_core"
    echo "Core: installed $fd_core."
  fi
fi

[ $CHECK -eq 1 ] && echo "(--check: nothing changed)"
echo "Sync done."
