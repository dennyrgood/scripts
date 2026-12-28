#!/bin/bash
# rebuild-install-packages.sh - package step of rebuilding wbu on a blank Ubuntu 24.04.
# Created: 2026-12-28. Used by fleet-configs/WorkBenchUnix/REBUILD_WBU.md (step 3).
#
#   ./WorkBenchUnix/rebuild-install-packages.sh        (as dhm; it calls sudo itself)
#
# Adds the Docker, Tailscale and NVIDIA container package sources, installs everything
# wbu uses from apt, and hooks the NVIDIA runtime into Docker. Safe to run again.
# restic and Syncthing are not here: they have their own install scripts.
# The list comes from `apt-mark showmanual` on wbu, without what Ubuntu brings itself;
# compare with apt-manual-packages.txt in fleet-configs if something seems missing.
set -euo pipefail
export DEBIAN_FRONTEND=noninteractive

[ "$(id -u)" -ne 0 ] || { echo "Run this as dhm, not with sudo."; exit 1; }
. /etc/os-release
[ "$VERSION_ID" = 24.04 ] || { echo "Written for Ubuntu 24.04, this is $VERSION_ID."; exit 1; }

# On a server or cloud install, adding the desktop packages cut the network off for good
# (seen 2026-12-28 on the test machine). wbu itself uses NetworkManager, not networkd.
if systemctl is-enabled -q systemd-networkd 2>/dev/null; then
    echo "This looks like Ubuntu Server (systemd-networkd is on). Install Ubuntu Desktop instead,"
    echo "or you lose the network. To go on anyway: ALLOW_SERVER=1 $0"
    [ "${ALLOW_SERVER:-}" = 1 ] || exit 1
fi

KEYS=/usr/share/keyrings
LISTS=/etc/apt/sources.list.d
NV=https://nvidia.github.io/libnvidia-container

echo "===== package sources ====="
sudo apt-get update -qq
sudo apt-get install -y -qq ca-certificates curl gpg
sudo install -d -m 0755 /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=amd64 signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu noble stable" |
    sudo tee "$LISTS/docker.list" >/dev/null
sudo curl -fsSL https://pkgs.tailscale.com/stable/ubuntu/noble.noarmor.gpg -o "$KEYS/tailscale-archive-keyring.gpg"
echo "deb [signed-by=$KEYS/tailscale-archive-keyring.gpg] https://pkgs.tailscale.com/stable/ubuntu noble main" |
    sudo tee "$LISTS/tailscale.list" >/dev/null
curl -fsSL "$NV/gpgkey" | sudo gpg --dearmor --yes -o "$KEYS/nvidia-container-toolkit-keyring.gpg"
curl -fsSL "$NV/stable/deb/nvidia-container-toolkit.list" |
    sed "s#deb https://#deb [signed-by=$KEYS/nvidia-container-toolkit-keyring.gpg] https://#g" |
    sudo tee "$LISTS/nvidia-container-toolkit.list" >/dev/null
sudo apt-get update -qq

PACKAGES=(
    # Docker (Immich, web tools)
    docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
    # graphics card, for Immich machine learning
    nvidia-driver-580 nvidia-container-toolkit
    # network, file sharing, mail, UPS
    tailscale openssh-server samba smbclient cifs-utils msmtp msmtp-mta mailutils
    nut-client nut-server
    # disks and health checks
    smartmontools nvme-cli ntfs-3g exfatprogs sysstat
    # used by the scripts (bzip2: install-restic.sh)
    git bzip2 zstd rsync python3-requests python3.12-venv libimage-exiftool-perl
    # remote desktop (Jump Desktop -> xrdp -> XFCE)
    ubuntu-desktop-minimal xfce4 xfce4-goodies xrdp dbus-x11
    # handy
    btop iotop net-tools nmap speedtest-cli
)
echo "===== installing ${#PACKAGES[@]} packages (several minutes) ====="
sudo -E apt-get install -y -qq "${PACKAGES[@]}"

echo "===== Docker ====="
sudo usermod -aG docker "$USER"
sudo nvidia-ctk runtime configure --runtime=docker
sudo systemctl restart docker

echo "===== start without the desktop, as on wbu (RDP still works) ====="
sudo systemctl set-default multi-user.target

echo
echo "PACKAGES OK. Reboot now: it loads the NVIDIA driver and your docker group."
