#!/bin/bash
# Deploy the Immich tagger to other Macs.  Usage: Immich/deploy.sh <ssh-host> [<ssh-host> ...]
# Run on fd AFTER committing + pushing, for a NEW Mac, a rotated key or a Python change (for a
# code-only update use fleet-git-pull or a plain git pull).  For each host: pull the repo, copy tools.key
# (never printed), build the Python 3.13 venv, and run the no-window self-test.
set -euo pipefail

KEY=~/.config/immich/tools.key
PY=/usr/local/bin/python3.13   # python.org build: has Tk (Homebrew Pythons do not)
[ $# -ge 1 ] || { echo "usage: $0 <ssh-host> [<ssh-host> ...]"; exit 1; }
[ -f "$KEY" ] || { echo "missing $KEY"; exit 1; }

for H in "$@"; do
  echo "=== $H ==="
  ssh "$H" 'cd ~/repos/scripts && git pull --ff-only'
  ssh "$H" 'mkdir -p ~/.config/immich && chmod 700 ~/.config/immich'
  scp -q "$KEY" "$H:.config/immich/tools.key"
  ssh "$H" 'chmod 600 ~/.config/immich/tools.key'
  ssh "$H" "cd ~/repos/scripts/Immich && $PY -m venv venv && venv/bin/pip install -q requests pillow"
  ssh "$H" 'cd ~/repos/scripts/Immich && venv/bin/python immich_viewer.py --selftest'
done
