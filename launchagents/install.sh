#!/bin/bash
# Install (or reinstall) the repo's LaunchAgents: copy each plist into
# ~/Library/LaunchAgents and (re)load it. Safe to re-run after editing a
# plist — it boots out the old copy first.
#
# Host-aware: which agents get installed depends on the Mac's ComputerName
# (must match its Tailscale name — see launchagents/README.md's Ollama
# section for why). Unrecognized hosts abort rather than silently
# installing everything, since the GUI/travel agents are mostly mb
# (primary) only — mb2 is fully fleet-only (heartbeat + metrics server,
# no Ollama, no search_adv/search_shows/travel/tmdb GUIs); mmm is
# fleet-only plus its own Plex/Syncthing agents and (since 2026-08-11) a
# second, independent tmdb-explorer instance for browsing directly on
# that box.
#
#   ./install.sh              install/reload this host's agents
#   ./install.sh --uninstall  stop and remove this host's agents
#   ./install.sh --all        install/reload every plist regardless of host (rare; debugging)

set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="$HOME/Library/LaunchAgents"
DOMAIN="gui/$(id -u)"

FLEET_ONLY="com.dennis.heartbeat-writer com.dennis.fleet-metrics-server"
# Mac Mini-specific: FleetNAS Plex backup + its nightly report + the Plex/Syncthing
# health monitor. None of these apply to mb2 (no Plex/Syncthing there), so they're a
# separate list rather than folded into FLEET_ONLY.
#
# mmm-plex-backup briefly lived as a plain crontab entry instead (2026-08-05) after
# every launchd-triggered run — StartCalendarInterval AND manual `launchctl kickstart`
# alike — died at ~300s with an rsync io-timeout, while the identical script run
# interactively from Terminal completed in 53s. Root cause turned out to be a TCC
# "Removable Volumes" consent dialog that only a GUI-session-present user can answer —
# cron isn't actually immune to this (a cron-fired attempt hung identically), it just
# hadn't hit the unanswered dialog yet in testing before the mechanism got blamed.
# Once the dialog was granted (kTCCServiceSystemPolicyRemovableVolumes for
# /opt/homebrew/bin/rsync, confirmed via TCC.db), the underlying problem was gone
# regardless of launchd vs cron — moved back to launchd for consistency with the other
# two agents. See MathesMacMini/backup_plex_to_fleetnas.sh's header for the full
# investigation.
#
# tmdb-explorer added 2026-08-11: a second, independent instance for browsing
# directly on mmm, separate from the live one on mb (different host, same port,
# no conflict). Same plist as mb's — see launchagents/README.md.
MMM_ONLY="$FLEET_ONLY com.dennis.mmm-plex-backup com.dennis.mmm-nightly-summary com.dennis.mmm-health-monitor com.dennis.tmdb-explorer"
# money (~/repos/money), added 2026-10-15: its web app and nightly backup. On mb (part of ALL_AGENTS) as the warm
# standby; FleetDev, its real home, gets them once FleetDev is added to the case below.
MONEY_AGENTS="com.dennis.money-web com.dennis.money-backup com.dennis.money-simplefin"   # simplefin: daily fetch, added 2026-10-16
# --all (2026-10-21 09:59 UTC): every plist in this folder, so a new agent can't be left out of it (before, the list missed
# money's copy and standby jobs and every health monitor and nightly summary).
ALL_AGENTS="$(cd "$HERE" && ls com.dennis.*.plist | sed 's/\.plist$//' | tr '\n' ' ')"
# mb's own list (2026-10-15 06:21 UTC): its GUIs, the fleet agents, tmdb-explorer and money. Not the mmm-* agents (Plex backup,
# nightly summary, health monitor: Mac mini only) and not comfy-fleet-scan. Before this, mb got ALL_AGENTS.
# money-copy-off (2026-10-19 04:23 UTC): nightly copy of ~/MoneyData to FleetDev (FleetDev passes it on to FleetNAS). mb only, not in
# MONEY_AGENTS: FleetDev must not copy to itself once money moves there (money PLAN M9).
# 2026-12-24 23:36 UTC: the copy-off/take-copies pair is now chosen by role (standby line), below the case statement.
# 2026-10-21 09:59 UTC: mb-health-monitor, mb-nightly-summary and fleet-digest added. They were loaded on mb but in no list, so
# a rebuilt mb wouldn't have got them back from this script.
# 2026-12-25: search-adv-web, search-shows-web, travel-http, comfy-fleet-http and tmdb-explorer decommissioned on mb
# (FleetDev serves travel/comfy/tmdb); search-* dropped from FleetDev too. mb2 no longer runs travel-http either.
MB_AGENTS="$FLEET_ONLY $MONEY_AGENTS com.dennis.money-copy-off com.dennis.mb-health-monitor com.dennis.mb-nightly-summary com.dennis.fleet-digest"
# FleetDev (2026-10-20 19:24 UTC): money only at first. money-take-copies: FleetDev is money's read-only standby until cutover (money PLAN M9 item 4);
# it refuses once FleetDev is the primary, so it comes out at cutover. money-copy-to-nas: FleetDev's copy to FleetNAS.
# notes-to-self (2026-10-24): FleetDev only -- it reads this Mac's Messages chat.db (see the README row for the FDA grant).
# 2026-10-21 09:59 UTC: FleetDev's full list, as loaded there today: its GUIs, comfy-fleet-http/scan, the fleet agents,
# tmdb-explorer, its own health monitor and nightly summary, fleet-digest, and money. So --uninstall now removes all of
# these, as on mb.
# 2026-12-02: wall-server and wall-epaper-hosts (wall-image/README.md) added, with their plists; they need
# wall-image/venv (Pillow). The old ESP wall panel's agents were retired the same day (wall-image/archive/). fleet-digest is loaded on mb and FleetDev both, as today; which one keeps it is
# migrate_mb_mm_m4.md's open question.
# fleetbar-live (2026-12-01): FleetDev only -- the strip's early-warning probe (Status/bar/live_probe.sh).
# wall-frame13-sync (2026-12-08): FleetDev only -- photos for the 13.3" colour frame (wall-image/frame13_sync.py).
# wall-frame13-battery (2026-12-10): FleetDev only -- daily battery mail for that frame (wall-image/frame13_battery.py).
# wall-frame13-immich (2026-12-11): FleetDev only -- that frame's second library, the Immich favorites (wall-image/frame13_immich.py).
FLEETDEV_AGENTS="com.dennis.wall-server com.dennis.wall-epaper-hosts com.dennis.wall-frame13-sync com.dennis.wall-frame13-battery com.dennis.wall-frame13-immich com.dennis.gitpanel com.dennis.fleetbar-live com.dennis.travel-http com.dennis.comfy-fleet-http com.dennis.comfy-fleet-scan $FLEET_ONLY com.dennis.tmdb-explorer com.dennis.fleetdev-health-monitor com.dennis.fleetdev-nightly-summary com.dennis.fleet-digest $MONEY_AGENTS com.dennis.money-take-copies com.dennis.money-copy-to-nas com.dennis.notes-to-self com.dennis.photo-search com.dennis.image-maint com.dennis.session-inventory com.dennis.claude-sessions-copy-to-nas"
# session-inventory (2026-12-29): FleetDev only -- browse and reopen past Claude sessions (session_inventory/, port 5048).
# claude-sessions-copy-to-nas (2026-12-29): FleetDev only -- its data folder to FleetNAS, daily 05:45.
# photo-search (2026-12-22): FleetDev only -- Immich photo search page (Immich/photo_search.py); needs Immich/venv and
# ~/.config/immich/tools.key.
# album-builder (2026-12-22, port 5046): retired 2026-12-28, replaced by image-maint. Plist and code kept.
# image-maint (2026-12-28): FleetDev only -- Image Maint (Immich/image_maint/maint_server.py, port 5047), replaced album-builder; photo-search stays; same needs.
# MacMiniGC / mgc (2026-10-23 12:40 UTC): s3g's replacement in Gran Canaria. Fleet agents plus the monthly off-site
# restic integrity check (port of Surface3GC/verify-restic-integrity-scheduled.ps1). Plex and Syncthing are not
# LaunchAgents in this folder. Add com.dennis.mgc-health-monitor / mgc-nightly-summary here once those plists exist.
# 2026-11-18 23:35 UTC: added mgc-health-monitor (5 min, incl. Plex auto-restart) and mgc-nightly-summary (07:00),
# re-tested on mgc after Plex (Phase 7).
MGC_AGENTS="$FLEET_ONLY com.dennis.mgc-restic-verify com.dennis.mgc-health-monitor com.dennis.mgc-nightly-summary"
# mb2 (2027-01-02): the fleet agents plus its own health monitor and nightly summary (loaded there since 2026-08-30 but
# in no list here) and the daily usage-evidence snapshot (Denniss2ndMacBookAir/mb2-usage-evidence-snapshot.sh, noon;
# /bin/bash needs Full Disk Access for it, see that script). Before this, a rebuilt mb2 got only the fleet agents back.
MB2_AGENTS="$FLEET_ONLY com.dennis.mb2-health-monitor com.dennis.mb2-nightly-summary com.dennis.mb2-usage-evidence"

RAW_HOST="$(scutil --get ComputerName 2>/dev/null || hostname -s)"
# Normalize: strip apostrophes (straight ' and curly macOS default '),
# lowercase, spaces -> hyphens. Not every Mac has been renamed to match its
# Tailscale name exactly (e.g. mmm's ComputerName is "Mathes Mac mini", not
# "mathes-mac-mini", and mb's default ComputerName is "Dennis's MacBook
# Air" with a curly apostrophe that a plain space/case normalization
# doesn't remove) — match on the normalized form instead of requiring an
# exact rename everywhere.
HOST="$(echo "$RAW_HOST" | sed "s/['’]//g" | tr '[:upper:]' '[:lower:]' | tr ' ' '-')"
case "$HOST" in
    denniss-macbook-air)
        LABELS="$MB_AGENTS" ;;
    denniss-2nd-macbook-air)
        LABELS="$MB2_AGENTS" ;;
    mathes-mac-mini)
        LABELS="$MMM_ONLY" ;;
    fleetdev)
        LABELS="$FLEETDEV_AGENTS" ;;
    macminigc)
        LABELS="$MGC_AGENTS" ;;
    *)
        if [[ "${1:-}" == "--all" ]]; then
            LABELS="$ALL_AGENTS"
        else
            echo "error: unrecognized host '$RAW_HOST' (normalized: '$HOST') — add it to the case statement in install.sh" >&2
            echo "       (or pass --all to force every agent, e.g. for debugging)" >&2
            exit 1
        fi
        ;;
esac

# money's copy jobs follow the Mac's role, not its name (2026-12-24 23:36 UTC, money PLAN M9 item 2): the primary
# (standby = false in ~/repos/money/config.toml) gets money-copy-off, the standby gets money-take-copies. Each
# refuses in the wrong role, so after cutover the old fixed lists would leave mb without a nightly copy. The job
# that doesn't fit is booted out and its plist removed from ~/Library/LaunchAgents.
MONEY_CONFIG="$HOME/repos/money/config.toml"
MONEY_DROP=""
if [[ " $LABELS " == *" com.dennis.money-web "* && -f "$MONEY_CONFIG" ]]; then
    LABELS="$(echo " $LABELS " | sed 's/ com\.dennis\.money-copy-off / /; s/ com\.dennis\.money-take-copies / /')"
    if grep -qE '^[[:space:]]*standby[[:space:]]*=[[:space:]]*true' "$MONEY_CONFIG"; then
        LABELS="$LABELS com.dennis.money-take-copies"; MONEY_DROP="com.dennis.money-copy-off"
        echo "money: standby here, so take-copies (not copy-off)"
    else
        LABELS="$LABELS com.dennis.money-copy-off"; MONEY_DROP="com.dennis.money-take-copies"
        echo "money: primary here, so copy-off (not take-copies)"
    fi
fi
if [[ -n "$MONEY_DROP" && "${1:-}" != "--uninstall" ]]; then
    if launchctl bootout "$DOMAIN/$MONEY_DROP" 2>/dev/null || [[ -f "$DEST/$MONEY_DROP.plist" ]]; then
        rm -f "$DEST/$MONEY_DROP.plist"
        echo "removed   $MONEY_DROP (wrong role for this Mac)"
    fi
fi

mkdir -p "$DEST"

# 2026-12-29 15:18 UTC: wait for a stopped agent to be gone, and retry the load. bootout can return while launchd is still
# stopping the job, and a bootstrap at that moment fails with "5: Input/output error"; under set -e that ended the
# whole run (FleetDev, 2026-12-29: fleetbar-live left stopped, every agent after it skipped). An agent that still
# won't load is now reported at the end (exit 1) and the others go on.
STOP_WAIT=20        # seconds to wait for a stopped agent to disappear
LOAD_TRIES=5        # tries to load an agent, 2 s apart

wait_gone() {
    local i
    for ((i = 0; i < STOP_WAIT * 2; i++)); do
        launchctl print "$DOMAIN/$1" >/dev/null 2>&1 || return 0
        sleep 0.5
    done
    echo "warning: $1 is still stopping after ${STOP_WAIT}s" >&2
}

load_agent() {
    local try err=""
    for ((try = 1; try <= LOAD_TRIES; try++)); do
        if err="$(launchctl bootstrap "$DOMAIN" "$DEST/$1.plist" 2>&1)"; then return 0; fi
        if ((try < LOAD_TRIES)); then sleep 2; fi
    done
    echo "FAILED    $1: $err" >&2
    return 1
}

FAILED=""
for label in $LABELS; do
    plist="$HERE/$label.plist"
    if [[ ! -f "$plist" ]]; then
        echo "warning: $label.plist not found in $HERE, skipping" >&2
        continue
    fi

    # Boot out any loaded copy (ignore "not loaded" failures).
    launchctl bootout "$DOMAIN/$label" 2>/dev/null || true
    wait_gone "$label"

    if [[ "${1:-}" == "--uninstall" ]]; then
        rm -f "$DEST/$label.plist"
        echo "removed   $label"
        continue
    fi

    cp "$plist" "$DEST/"
    if load_agent "$label"; then echo "installed $label"; else FAILED="$FAILED $label"; fi
done

[[ "${1:-}" == "--uninstall" ]] && exit 0

echo
launchctl list | grep -E 'com\.dennis\.' || true

if [[ -n "$FAILED" ]]; then
    echo "error: not loaded:$FAILED (run install.sh again)" >&2
    exit 1
fi
