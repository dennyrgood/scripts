#!/bin/bash
# pi400-snapshot-fleet-configs.sh
# Created: 2026-12-25 - copies pi400's (spuiraspberry) rebuild files into the
# fleet-configs repo. Run as dhm on the box, from a real terminal: sudo prompts
# for a password here.
# Manual-run only: review `git status` / `git diff` and commit yourself afterwards.
# README.md in that directory is hand-written and is NOT touched here.
#
# Uptime Kuma's monitors are generated from Status/config.py by Status/kuma_sync.sh,
# so its database is NOT copied. Only how the container is run is recorded.
# Passwords and Wi-Fi keys are dropped from the network profiles.

set -e
DEST="${DEST:-$HOME/repos/fleet-configs/SpuiRaspberry}"
mkdir -p "$DEST"

cp -p /etc/fstab "$DEST/fstab.txt"
cp -p /boot/firmware/config.txt "$DEST/boot-config.txt"
cp -p /boot/firmware/cmdline.txt "$DEST/boot-cmdline.txt"
cp -p /etc/systemd/system/fleet_metrics_server.service "$DEST/fleet_metrics_server.service"
cp -p ~/.ssh/authorized_keys "$DEST/ssh-authorized_keys.txt"

sudo -v   # ask for the password once, up front

crontab -l > "$DEST/crontab-l-dhm.txt" 2>&1 || true
sudo crontab -l > "$DEST/crontab-l-root.txt" 2>&1 || true

apt-mark showmanual > "$DEST/apt-manual.txt"

for s in fleet_metrics_server.service docker.service smartmontools.service; do
    echo "$s $(systemctl is-enabled "$s" 2>&1)"
done > "$DEST/systemd-state.txt"

lsblk -o NAME,SIZE,FSTYPE,UUID,MOUNTPOINT,MODEL > "$DEST/disks.txt"

# NetworkManager profiles, secret lines removed (never rewritten).
for f in $(sudo ls /etc/NetworkManager/system-connections/); do
    if content="$(sudo grep -viE '^[[:space:]]*(psk|password|wep-key[0-9]|private-key-password)[[:space:]]*=' \
            "/etc/NetworkManager/system-connections/$f")"; then
        printf '%s\n' "$content" > "$DEST/$f.no-secrets"
    else
        echo "note: network profile $f not captured" >&2
    fi
done

# Only the accept-routes setting: the full prefs output contains keys.
tailscale debug prefs 2>/dev/null | grep '"RouteAll"' > "$DEST/tailscale-accept-routes.txt" || true

# Uptime Kuma container: image, volumes, ports, restart policy.
if sudo docker inspect uptime-kuma > /dev/null 2>&1; then
    sudo docker inspect uptime-kuma > "$DEST/uptime-kuma-inspect.json"
else
    echo "note: no container named uptime-kuma - see docker-ps.txt" >&2
fi
sudo docker ps -a --format '{{.Names}} {{.Image}} {{.Status}}' > "$DEST/docker-ps.txt"
sudo docker volume ls > "$DEST/docker-volumes.txt"

echo "Snapshot complete. Review with: cd $DEST && git status"
