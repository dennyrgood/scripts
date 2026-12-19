#!/bin/bash
# epaper_hosts.sh -- data loop for the TRMNL 7.5" host sheet (esp-firmware/trmnl_hosts).
# curl must be a direct child of bash under launchd (see README, "Local Network /
# launchd quirk"), so all fetching happens here; epaper_hosts_render.py only reads files.
cd "$(dirname "$0")" || exit 1
TS="$(command -v tailscale || echo /Applications/Tailscale.app/Contents/MacOS/tailscale)"
OUT=inbox/epaper
mkdir -p "$OUT/hosts"
SHEET="$HOME/repos/fleet-configs/Fleet/Fleet - SSH Tailscale Fleet Configs Dir Naming.xlsx"
while true; do
    seen="$(stat -f %m "$SHEET" 2>/dev/null)"
    # A failed fetch keeps the last good file, so the sheet shows last known values.
    while read -r name addr; do
        curl -fsS --max-time 6 "http://${addr}:9100/machine_info_${name}.json" \
             -o "$OUT/hosts/${name}.tmp" 2>/dev/null ||
        curl -fsS --max-time 6 "http://${addr}:9100/machine_info_${addr}.json" \
             -o "$OUT/hosts/${name}.tmp" 2>/dev/null
        if [ $? -eq 0 ]; then mv "$OUT/hosts/${name}.tmp" "$OUT/hosts/${name}.json"; fi
    done < <(venv/bin/python3 epaper_hosts_render.py --list)
    # After the fetches, which open the paths that reveal each LAN address.
    "$TS" status --json > "$OUT/ts.tmp" 2>/dev/null && mv "$OUT/ts.tmp" "$OUT/ts.json"
    ipconfig getifaddr "$(route -n get default | awk '/interface:/{print $2}')" > "$OUT/self_ip.txt" 2>/dev/null
    venv/bin/python3 epaper_hosts_render.py
    [ "${1:-}" = "--once" ] && exit 0
    # Next cycle after POLL_SECONDS, or as soon as the spreadsheet is saved.
    for ((waited = 0; waited < ${POLL_SECONDS:-900}; waited += 10)); do
        sleep 10
        [ "$(stat -f %m "$SHEET" 2>/dev/null)" != "$seen" ] && break
    done
done
