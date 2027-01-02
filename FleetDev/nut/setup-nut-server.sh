#!/bin/bash
# Created: 2026-11-30 -- set FleetDev up as the NUT server for UPS #3.
#
#   sudo ./setup-nut-server.sh probe     read the UPS once; changes nothing
#   sudo ./setup-nut-server.sh install   install configs + daemons, then verify
#
# Re-running install is safe: existing configs are copied to *.bak.<stamp> first,
# and a new upsd password is generated for upsd.users and upsmon.conf together.
# Neither mode shuts anything down.

set -euo pipefail

HERE="$(cd "$(dirname "$0")" && pwd)"
PREFIX="/opt/homebrew"
ETC="$PREFIX/etc/nut"
STATE="$PREFIX/var/state/ups"
DRIVER="$PREFIX/opt/nut/bin/nutdrv_qx"
UPSC="$PREFIX/opt/nut/bin/upsc"

die() { echo "error: $*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "must run as root (sudo $0 $*)"
[[ "$(scutil --get LocalHostName)" == "FleetDev" ]] || die "this script is for FleetDev only"
[[ -x "$DRIVER" ]] || die "NUT not installed (brew install nut)"

# One read of the UPS from a throwaway config dir. Leaves the output in $PROBE_LOG.
probe() {
    if pgrep -f "$DRIVER" >/dev/null 2>&1; then
        die "the driver daemon is running and holds the USB device; use: upsc ups3@127.0.0.1"
    fi
    local dir
    dir="$(mktemp -d /tmp/fd-nut-probe.XXXXXX)"
    cp "$HERE/ups.conf" "$dir/"
    PROBE_LOG="$dir/probe.log"
    # Relative state path: a unix socket path is limited to ~104 characters.
    # exec, so that $! is the driver itself and the timeout can kill it.
    (cd "$dir" && NUT_CONFPATH="$dir" NUT_STATEPATH=. NUT_ALTPIDPATH=. \
        exec "$DRIVER" -a ups3 -u root -D -d 1 >"$PROBE_LOG" 2>&1) &
    local pid=$! waited=0
    while kill -0 "$pid" 2>/dev/null && (( waited < 90 )); do
        sleep 1; waited=$((waited + 1))
    done
    kill "$pid" 2>/dev/null || true
    wait "$pid" 2>/dev/null || true
    chmod 755 "$dir"
    chmod 644 "$PROBE_LOG"

    grep -E '^(battery|device|driver\.version|input|output|ups)\.' "$PROBE_LOG" || true
    echo
    echo "full log: $PROBE_LOG"
    if grep -q '^ups\.status:' "$PROBE_LOG" && grep -q '^battery\.charge:' "$PROBE_LOG"; then
        echo "PROBE OK"
    else
        echo "--- last lines of the log:"
        tail -20 "$PROBE_LOG"
        echo "PROBE FAILED: need both ups.status and battery.charge"
        return 1
    fi
}

backup() {
    [[ -f "$1" ]] || return 0
    cp -p "$1" "$1.bak.$STAMP"
    echo "backed up $1 -> $1.bak.$STAMP"
}

# put <src> <dest> <owner:group> <mode>   (substitutes __PASSWORD__ if present)
put() {
    local content
    content="$(<"$1")"
    backup "$2"
    # printf is a builtin, so the password never appears in a process listing.
    (umask 077; printf '%s\n' "${content//__PASSWORD__/$PW}" >"$2")
    chown "$3" "$2"
    chmod "$4" "$2"
    echo "installed $2 ($3 $4)"
}

install_all() {
    # ignorelb is useless without battery.charge, so prove the UPS reports it first.
    if ! pgrep -f "$DRIVER" >/dev/null 2>&1; then
        echo "== probing UPS"
        probe || die "probe failed; nothing installed"
        echo
    fi

    STAMP="$(date +%Y%m%d-%H%M%S)"
    PW="$(openssl rand -hex 16)"
    [[ ${#PW} -eq 32 ]] || die "password generation failed"

    echo "== configs"
    put "$HERE/ups.conf"             "$ETC/ups.conf"    root:wheel  644
    put "$HERE/upsd.conf"            "$ETC/upsd.conf"   root:nobody 640
    put "$HERE/upsd.users.template"  "$ETC/upsd.users"  root:nobody 640
    put "$HERE/upsmon.conf.template" "$ETC/upsmon.conf" root:wheel  600
    put "$HERE/upssched.conf"        "$ETC/upssched.conf" root:wheel 644

    # Root driver writes its socket here; upsd (nobody) connects to it.
    mkdir -p "$STATE"
    chown root:nobody "$STATE"
    chmod 770 "$STATE"

    echo "== daemons"
    "$HERE/../../launchdaemons/install.sh"

    echo "== power settings"
    pmset -a autorestart 1
    pmset -g | grep -E 'autorestart|^ sleep' || true

    echo "== verify (waiting 30s for the daemons to settle)"
    sleep 30
    local fail=0 p
    for p in "$DRIVER" "$PREFIX/opt/nut/sbin/upsd" "$PREFIX/sbin/upsmon"; do
        if pgrep -f "$p" >/dev/null; then echo "OK    running: $p"
        else echo "FAIL  not running: $p"; fail=1; fi
    done
    if "$UPSC" ups3@127.0.0.1 ups.status 2>/dev/null; then
        "$UPSC" ups3@127.0.0.1 2>/dev/null | grep -E '^(battery|input\.voltage|ups\.(status|load))'
    else
        echo "FAIL  upsc ups3@127.0.0.1 returned nothing"; fail=1
    fi
    if lsof -nP -iTCP:3493 -sTCP:LISTEN >/dev/null; then echo "OK    listening on 3493"
    else echo "FAIL  nothing listening on 3493"; fail=1; fi
    local log
    for log in driver upsd upsmon; do
        echo "--- tail /Library/Logs/fd_nut_$log.log"
        tail -8 "/Library/Logs/fd_nut_$log.log" 2>/dev/null || true
    done
    if grep -q "ACCESS-DENIED" /Library/Logs/fd_nut_upsmon.log 2>/dev/null; then
        echo "note: ACCESS-DENIED appears in the upsmon log (check it is not from this run)"
    fi
    echo
    if (( fail )); then echo "INSTALL FINISHED WITH FAILURES"; return 1; fi
    echo "INSTALL OK"
}

case "${1:-}" in
    probe)   probe ;;
    install) install_all ;;
    *)       die "usage: sudo $0 probe|install" ;;
esac
