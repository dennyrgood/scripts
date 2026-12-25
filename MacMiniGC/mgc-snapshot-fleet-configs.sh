#!/bin/bash
# mgc-snapshot-fleet-configs.sh
# 2026-12-11 15:21 UTC — created: snapshots this Mac's rebuild/config state into fleet-configs.
# 2026-12-11 16:30 UTC — added brew taps + pinned casks (Recoll comes from nailuogg/recoll,
#   needs `brew trust`, and is pinned); README rebuild step 2 now mentions them.
# Modeled on FleetDev/fleetdev-snapshot-fleet-configs.sh. Run on mgc.
# Manual-run; review `git diff` and commit yourself after.
#
# Scripts and LaunchAgent plists are version-controlled in the scripts repo
# (launchagents/, MacMiniGC/), so we capture live state + a pointer for rebuild.

set -e
DEST="${DEST:-$HOME/repos/fleet-configs/MacMiniGC}"
mkdir -p "$DEST"
PATH="/opt/homebrew/bin:$PATH"   # for runs over ssh

launchctl list | grep -i -E 'com\.dennis|syncthing' > "$DEST/launchctl-com-dennis.txt" || true
ls -1 ~/Library/LaunchAgents/*.plist      > "$DEST/installed-launchagents.txt" 2>/dev/null || true
mkdir -p "$DEST/LaunchAgents" && cp ~/Library/LaunchAgents/*.plist "$DEST/LaunchAgents/" 2>/dev/null || true   # live plists
ls -1 /Library/LaunchDaemons/*.plist      > "$DEST/installed-launchdaemons.txt" 2>/dev/null || true
if command -v brew >/dev/null 2>&1; then
    brew leaves    > "$DEST/brew-leaves.txt" || true
    brew list --cask > "$DEST/brew-casks.txt" || true
    brew tap       > "$DEST/brew-taps.txt" || true
    { echo "# formulae"; brew list --pinned; echo "# casks"; brew list --pinned --cask; } \
        > "$DEST/brew-pinned.txt" 2>/dev/null || true
fi
sw_vers        > "$DEST/sw_vers.txt"
pmset -g custom > "$DEST/pmset.txt"      # this box must never sleep and must restart after power loss
[ -f ~/.hammerspoon/init.lua ] && cp ~/.hammerspoon/init.lua "$DEST/init.lua" || true

# Syncthing folders and devices (immich-restic is Receive Only from wbu), with
# the GUI login, API key and folder encryption passwords taken out.
ST="$HOME/Library/Application Support/Syncthing/config.xml"
if [ -f "$ST" ]; then
    sed -E 's#<(apikey|user|password|encryptionPassword)>[^<]*</#<\1>REDACTED</#' "$ST" \
        > "$DEST/syncthing-config.xml"
fi

# 2026-12-25: tailscale serve and SSH authorized_keys.
TS="$(command -v tailscale || echo /Applications/Tailscale.app/Contents/MacOS/Tailscale)"
if serve="$("$TS" serve status 2>/dev/null)"; then
    printf '%s\n' "$serve" > "$DEST/tailscale-serve.txt"
else
    echo "warning: tailscale serve status failed - tailscale-serve.txt not updated" >&2
fi
[ -f ~/.ssh/authorized_keys ] && cp ~/.ssh/authorized_keys "$DEST/ssh-authorized_keys.txt" || true

# README.md is hand-maintained in fleet-configs — this only seeds it on a new box.
# Edit the README there, not this template (which is not kept in sync).
[ -f "$DEST/README.md" ] || cat > "$DEST/README.md" <<'EOF'
# MacMiniGC (mgc) — rebuild notes

Mac mini M1: Plex server `GC_Plex_Mini` and the off-site immich-restic copy
(Syncthing, Receive Only from wbu), both on the 24 TB `GC_Media` volume.

Rebuild:
1. Clone `scripts` to `~/repos/scripts`.
2. `brew tap` + `brew trust` each tap in `brew-taps.txt`, then `brew install` what is
   in `brew-leaves.txt` and `brew-casks.txt`; re-pin what is in `brew-pinned.txt`.
3. `cd ~/repos/scripts/launchagents && ./install.sh` — LaunchAgents (heartbeat,
   metrics server, health monitor, nightly summary, restic verify).
4. `scripts/MacMiniGC/install-load-watchdog.sh` — the load watchdog LaunchDaemon.
5. `brew services start syncthing`; set up folders as in `syncthing-config.xml`.
6. Set power options as in `pmset.txt`; restore `init.lua` to `~/.hammerspoon/`.

Not captured, set up by hand: `~/.msmtprc` (mail password), the Plex library and
sign-in (its preferences file holds an account token), Syncthing's keys.
EOF

echo "Snapshot complete. Review: cd $DEST && git status"
