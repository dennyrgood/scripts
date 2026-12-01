#!/bin/bash
# Build (if needed) and start fleetbar on FleetDev's strip display.
#
# Usage: run.sh [--no-live] [page.html]   start, replacing any running copy
#                                         (default page: tiles-bar.html)
#        run.sh stop                      close it
set -euo pipefail
dir="$(cd "$(dirname "$0")" && pwd)"
bin="$dir/build/fleetbar"

pkill -x fleetbar || true
[ "${1:-}" = "stop" ] && exit 0

flags=()
if [ "${1:-}" = "--no-live" ]; then
  flags=(--no-live)
  shift
fi

mkdir -p "$dir/build"
if [ ! -x "$bin" ] || [ "$dir/fleetbar.swift" -nt "$bin" ]; then
  echo "Building fleetbar..."
  swiftc -O -o "$bin" "$dir/fleetbar.swift"
fi

page="${1:-$dir/tiles-bar.html}"
nohup "$bin" "$page" ${flags[@]+"${flags[@]}"} >"$dir/build/fleetbar.log" 2>&1 &
sleep 1
cat "$dir/build/fleetbar.log"
