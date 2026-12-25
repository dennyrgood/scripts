#!/bin/bash
# /home/dhm/repos/scripts/9046Unix/9046unix-snapshot-fleet-configs.sh
# 2026-11-08 — created. Copies 9046unix's live rebuild/recovery files into the
# fleet-configs repo snapshot (~/repos/fleet-configs/9046unix). Run as dhm on the box
# (calls sudo itself; this box has passwordless sudo).
# Manual-run only: review `git status` / `git diff` and commit yourself afterwards.
# README.md in that directory is hand-written and is NOT touched here.
# 2026-11-09 03:14 UTC — also copies lightcam (~/lightcam.sh + its systemd unit) and
# records lightcam.service in systemd-state.txt. The seed pull needs nothing extra:
# its scripts are in this repo and its cron lines are in crontab-l-dhm.txt.
# 2026-11-09 03:45 UTC — also copies ~/.bashrc as DOT-bashrc (PATH to 9046Unix/, si alias).
# 2026-11-09 03:55 UTC — lightcam.sh moved into this repo, so only its unit is copied now.
# 2026-11-09 04:05 UTC — also copies /etc/logrotate.d/9046unix-pull-logs.

set -e
DEST=~/repos/fleet-configs/9046unix
mkdir -p "$DEST"

cp -p /etc/fstab "$DEST/fstab.txt"
cp -p /etc/smartd.conf "$DEST/smartd.conf"
cp -p /etc/aliases "$DEST/etc-aliases"
cp -p /etc/logrotate.d/msmtp "$DEST/logrotate-msmtp"
cp -p /etc/logrotate.d/9046unix-pull-logs "$DEST/logrotate-9046unix-pull-logs"
cp -p /etc/systemd/system/fleet_metrics_server.service "$DEST/fleet_metrics_server.service"
cp -p /etc/systemd/system/lightcam.service "$DEST/lightcam.service"
cp -p ~/.bashrc "$DEST/DOT-bashrc"

# msmtprc WITHOUT its password line. Excludes lines rather than rewriting them
# (a rewrite that fails to match would print the secret).
sudo grep -viE '^[[:space:]]*password' /etc/msmtprc > "$DEST/msmtprc.no-password"

crontab -l > "$DEST/crontab-l-dhm.txt" 2>&1 || true
sudo crontab -l > "$DEST/crontab-l-root.txt"
cp -p ~/.ssh/authorized_keys "$DEST/ssh-authorized_keys.txt"

{
    grep -E '^HandleLid' /etc/systemd/logind.conf
    echo
    for s in cups.service cups.socket cups.path cups-browsed.service bluetooth.service \
             ModemManager.service avahi-daemon.service avahi-daemon.socket \
             multipathd.service multipathd.socket sleep.target suspend.target \
             hibernate.target hybrid-sleep.target fleet_metrics_server.service \
             smartmontools.service lightcam.service; do
        echo "$s $(systemctl is-enabled "$s" 2>&1)"
    done
} > "$DEST/systemd-state.txt"

{
    lsblk -o NAME,SIZE,FSTYPE,UUID,MOUNTPOINT,MODEL
    echo
    ls -l /dev/disk/by-id/ | grep -E 'usb-|ata-' | awk '{print $9, $10, $11}'
} > "$DEST/disks.txt"

# 2026-12-25: more rebuild files. A missing or unreadable file is reported, not fatal.
grab() {  # grab <source> <name in $DEST>
    if content="$(sudo cat "$1" 2>/dev/null)"; then
        printf '%s\n' "$content" > "$DEST/$2"
    else
        echo "note: $1 not captured" >&2
    fi
}
grab /etc/sysctl.d/99-panic.conf "sysctl-99-panic.conf"
grab /etc/udev/rules.d/69-hdparm-apm.rules "udev-69-hdparm-apm.rules"
grab /etc/udev/rules.d/70-wifi-powersave.rules "udev-70-wifi-powersave.rules"
grab /etc/sudoers.d/90-dhm-nopasswd "sudoers-90-dhm-nopasswd"
if content="$(sudo grep -viE 'password' /etc/netplan/99-wifi.yaml)"; then
    printf '%s\n' "$content" > "$DEST/netplan-99-wifi.no-password.yaml"
else
    echo "note: /etc/netplan/99-wifi.yaml not captured" >&2
fi

echo "Snapshot complete. Review with: cd $DEST && git status"
