#!/bin/bash
# Created: 2026-12-24. Makes a VirtualBox CLONE of cwhu safe to run as a throwaway test VM
# (first use: immich-v3-test). Run it ON THE CLONE, once, before relying on the clone:
#
#   sudo ./isolate_test_clone.sh --check    test the guards and show the plan, change nothing
#   sudo ./isolate_test_clone.sh            do it (asks you to type the new name)
#
# A clone starts out believing it is cwhu. This script stops it acting as cwhu:
#   1. cron, anacron and the UPS client: stopped and masked
#      (cron is the 04:00 restore, the heartbeat, the health monitor and the 07:00 mail)
#   2. Tailscale's saved identity (cwhu's): deleted, and Tailscale started again logged out, so
#      the clone can join as a new machine with `sudo tailscale up`. NEVER `tailscale logout`
#      before this has run: the identity is shared, so that could log out the real cwhu.
#   3. SSH private keys, saved git logins and the mail settings: deleted
#   4. the names of WorkBenchUnix point at the clone itself, so an Immich script run here
#      talks to the clone's Immich and not to the live library
#   5. the machine is renamed
# Immich, its photos and its database are not touched.
#
# It refuses to run on the real cwhu (network card address or home-network address) and on
# anything that is not a VirtualBox VM.
set -euo pipefail

NEW_NAME="immich-v3-test"
REAL_CWHU_MAC="08:00:27:61:57:75"
OLD_NAME="ChatWorkhorseUnix"
UNITS=(cron.service anacron.service anacron.timer nut-monitor.service)
TS_STATE=/var/lib/tailscale/tailscaled.state
TS_DONE=/var/lib/tailscale/isolate_test_clone.done   # exists once cwhu's identity is gone
WBU_NAMES="workbenchunix workbenchunix.tailb73767.ts.net wbu"
SECRETS=(/home/dhm/.ssh/id_* /root/.ssh/id_* /home/dhm/.git-credentials /root/.git-credentials
         /home/dhm/.config/gh/hosts.yml /etc/msmtprc /home/dhm/.msmtprc /root/.msmtprc)

die() { echo "REFUSED: $*"; exit 1; }

CHECK=0
case "${1:-}" in
    "") ;;
    --check) CHECK=1 ;;
    *) echo "Unknown option: $1"; exit 2 ;;
esac

# ---------- guards ----------
[ "$(id -u)" = 0 ] || die "run with sudo"
[ "$(systemd-detect-virt || true)" = oracle ] || die "this is not a VirtualBox VM"
NAME=$(hostname)
case "$NAME" in
    "$OLD_NAME"|"$NEW_NAME") ;;
    *) die "this machine is called $NAME, not a clone of $OLD_NAME" ;;
esac
LINKS=$(ip -o link)
grep -qi 'link/ether 08:00:27' <<< "$LINKS" || die "no VirtualBox network card found"
if grep -qi "$REAL_CWHU_MAC" <<< "$LINKS"; then
    die "this has the REAL cwhu's network card address ($REAL_CWHU_MAC)"
fi
ADDRS=$(ip -o -4 addr)
if grep -q 'inet 192\.168\.178\.' <<< "$ADDRS"; then
    die "this VM is on the home network (bridged). Set its adapter to NAT first"
fi

echo "Guards passed: $NAME is a clone, not the real cwhu."
echo "Will stop and mask: ${UNITS[*]}"
echo "Will delete, on this clone only:"
FOUND=()
for f in "${SECRETS[@]}"; do
    if [ -e "$f" ]; then FOUND+=("$f"); echo "  $f"; fi
done
[ "${#FOUND[@]}" -gt 0 ] || echo "  (nothing left to delete)"
# After the first run the Tailscale identity here is the clone's own, so later runs keep it.
RESET_TS=0
if [ ! -e "$TS_DONE" ]; then
    RESET_TS=1
    echo "Will delete cwhu's Tailscale identity here, so this can join as a new machine"
fi
echo "Will point at this clone: $WBU_NAMES"
echo "Will rename it to: $NEW_NAME"
if [ "$CHECK" = 1 ]; then echo "Check only: nothing changed."; exit 0; fi

read -r -p "Type $NEW_NAME to go ahead: " ANSWER
[ "$ANSWER" = "$NEW_NAME" ] || die "not confirmed, nothing changed"

# ---------- changes ----------
for u in "${UNITS[@]}"; do
    systemctl disable --now "$u" 2>/dev/null || true   # may already be off or absent
    systemctl mask "$u"
done
if [ "$RESET_TS" = 1 ]; then
    systemctl stop tailscaled.service
    systemctl is-active --quiet tailscaled.service && die "Tailscale is still running, stopping here"
    rm -f -- "$TS_STATE"
    [ ! -e "$TS_STATE" ] || die "cwhu's Tailscale identity is still there: $TS_STATE"
    touch "$TS_DONE"
fi

if [ "${#FOUND[@]}" -gt 0 ]; then rm -f -- "${FOUND[@]}"; fi

hostnamectl set-hostname "$NEW_NAME"
# Drop our own block from an earlier run, then add it again. cat, not mv: keeps the file's owner and mode.
HOSTS_NEW=$(sed '/# isolate_test_clone$/d' /etc/hosts)
{
    echo "127.0.0.1 $WBU_NAMES # isolate_test_clone"
    echo "127.0.1.1 $NEW_NAME # isolate_test_clone"
    echo "$HOSTS_NEW"
} > /etc/hosts.new
cat /etc/hosts.new > /etc/hosts
rm -f /etc/hosts.new
# Only now, with the old identity gone and the new name set, may Tailscale run again.
systemctl unmask tailscaled.service
systemctl enable --now tailscaled.service

# ---------- verify ----------
BAD=0
for u in "${UNITS[@]}"; do
    state=$(systemctl is-enabled "$u" 2>/dev/null || true)
    if [ "$state" != masked ] || systemctl is-active --quiet "$u"; then echo "PROBLEM: $u is $state"; BAD=1; fi
done
for f in "${SECRETS[@]}"; do
    if [ -e "$f" ]; then echo "PROBLEM: still there: $f"; BAD=1; fi
done
getent hosts workbenchunix | grep -q '^127\.0\.0\.1 ' || { echo "PROBLEM: workbenchunix does not point here"; BAD=1; }
[ "$(hostname)" = "$NEW_NAME" ] || { echo "PROBLEM: the name did not change"; BAD=1; }
systemctl is-active --quiet tailscaled.service || { echo "PROBLEM: Tailscale did not start"; BAD=1; }
[ "$BAD" = 0 ] || { echo "NOT SAFE YET: see the problems above."; exit 1; }
echo "DONE. This clone is isolated. Reboot it, then run this again with --check:"
echo "it should list nothing left to delete."
echo "To put it on Tailscale as a new machine: sudo tailscale up"
