#!/bin/bash
# Install (or reinstall) this repo's LaunchDaemons -- system-level launchd
# jobs that must run as root regardless of who's logged in (or whether
# anyone is). Sibling to ../launchagents/, which covers the opposite case:
# gui-domain agents that run as the logged-in user. upsmon needs root for
# the whole run (its SHUTDOWNCMD calls /sbin/shutdown), so it belongs here,
# not there.
#
# launchd silently refuses to load a LaunchDaemon plist unless it is owned
# by root:wheel and not group/world-writable -- get that wrong and
# `launchctl bootstrap` reports nothing wrong while the daemon just never
# starts. This script enforces ownership/permissions every run so it can't
# drift after a manual edit.
#
#   sudo ./install.sh              install/reload every daemon here
#   sudo ./install.sh --uninstall  stop and remove every daemon here

set -euo pipefail

if [[ $EUID -ne 0 ]]; then
    echo "error: must run as root (sudo ./install.sh)" >&2
    exit 1
fi

HERE="$(cd "$(dirname "$0")" && pwd)"
DEST="/Library/LaunchDaemons"
DOMAIN="system"

# Per-host: LocalHostName rather than `hostname`, which DHCP can change.
case "$(scutil --get LocalHostName)" in
    Mathes-Mac-mini) LABELS="com.dennis.mmm-nut-upsmon" ;;
    FleetDev)        LABELS="com.dennis.fd-nut-driver com.dennis.fd-nut-upsd com.dennis.fd-nut-upsmon" ;;
    *) echo "error: no daemons defined for host $(scutil --get LocalHostName)" >&2; exit 1 ;;
esac

mkdir -p "$DEST"

for label in $LABELS; do
    plist="$HERE/$label.plist"
    if [[ ! -f "$plist" ]]; then
        echo "warning: $label.plist not found in $HERE, skipping" >&2
        continue
    fi

    # Boot out any loaded copy (ignore "not loaded" failures).
    launchctl bootout "$DOMAIN/$label" 2>/dev/null || true
    # bootout returns before the job is gone, and bootstrapping too soon fails with
    # "Bootstrap failed: 5: Input/output error" (2026-11-30, the NUT USB driver).
    for _ in {1..30}; do
        launchctl print "$DOMAIN/$label" >/dev/null 2>&1 || break
        sleep 1
    done

    if [[ "${1:-}" == "--uninstall" ]]; then
        rm -f "$DEST/$label.plist"
        echo "removed   $label"
        continue
    fi

    cp "$plist" "$DEST/"
    chown root:wheel "$DEST/$label.plist"
    chmod 644 "$DEST/$label.plist"
    ok=0
    for _ in 1 2 3 4 5; do
        if launchctl bootstrap "$DOMAIN" "$DEST/$label.plist"; then ok=1; break; fi
        sleep 3
    done
    [[ $ok -eq 1 ]] || { echo "error: could not load $label" >&2; exit 1; }
    echo "installed $label"
done

[[ "${1:-}" == "--uninstall" ]] && exit 0

echo
for label in $LABELS; do
    echo "== $label"
    launchctl print "$DOMAIN/$label" | grep -E '^\s*(state|pid|last exit code) =' || true
done
