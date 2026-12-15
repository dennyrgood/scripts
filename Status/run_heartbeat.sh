#!/bin/bash
# run_heartbeat.sh — fleet heartbeat writer (Linux)
# Created: 2026-06-28 UTC — cron target for WorkBenchUnix and ChatWorkhorseUnix.
# Usage: run_heartbeat.sh <tailscale-hostname>
# Updated: 2026-06-28 UTC — pass --immich-api-key to heartbeat writer (stats endpoint requires auth)
# Updated: 2026-07-17 UTC — write to flat ~/fleet_monitor and drop the rsync-to-OneDrive push;
#                           metrics are now served over Tailscale by fleet_metrics_server.py.
# Updated: 2026-12-16 UTC - read the Immich API key from a file instead of hardcoding it (key had been
#                           committed to the public repo and was rotated).

set -euo pipefail

HOST="${1:?usage: run_heartbeat.sh <hostname>}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
LOCAL_DIR="${FLEET_METRICS_DIR:-/home/dhm/fleet_monitor}"
# Key lives outside git (cron runs as root, so the path is explicit, not ~).
IMMICH_KEY_FILE="${IMMICH_KEY_FILE:-/home/dhm/.config/immich/fleet.key}"
IMMICH_API_KEY=""
[ -r "$IMMICH_KEY_FILE" ] && IMMICH_API_KEY="$(tr -d '[:space:]' < "$IMMICH_KEY_FILE")"

python3 "${SCRIPT_DIR}/heartbeat_writer_linux.py" \
    --host "${HOST}" \
    --output-dir "${LOCAL_DIR}" \
    --immich-api-key "${IMMICH_API_KEY}"
