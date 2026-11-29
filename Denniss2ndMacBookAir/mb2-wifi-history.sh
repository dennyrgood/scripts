#!/bin/bash
# mb2-wifi-history.sh — list every Wi-Fi network this Mac knows, with the dates macOS recorded
# for it (added / joined / last auto-join), and save a copy of the raw plist as evidence.
# Needs root: the plist is root-only.   Usage: sudo mb2-wifi-history.sh
set -u
SRC=/Library/Preferences/com.apple.wifi.known-networks.plist
U=$(stat -f %Su /dev/console); H=$(dscl . -read /Users/"$U" NFSHomeDirectory | awk '{print $2}')
OUT="$H/Documents/usage-evidence/wifi-$(date +%Y-%m-%d_%H%M%S)"
mkdir -p "$OUT"
cp -p "$SRC" "$OUT/" && shasum -a 256 "$OUT/$(basename "$SRC")" > "$OUT/SHA256SUMS.txt"
/usr/bin/python3 - "$SRC" <<'EOF' | tee "$OUT/wifi-networks.txt"
import plistlib, sys, datetime as dt
d = plistlib.load(open(sys.argv[1], "rb"))
keys = ("AddedAt", "JoinedBySystemAt", "JoinedByUserAt", "LastAutoJoinAt", "UpdatedAt")
rows = []
for k, v in d.items():
    ssid = v.get("SSID", b"")
    ssid = ssid.decode(errors="replace") if isinstance(ssid, bytes) else str(ssid or k)
    dates = {x: v.get(x) for x in keys if isinstance(v.get(x), dt.datetime)}
    for b in v.get("__OSSpecific__", {}).get("BSSIDList", []) if isinstance(v.get("__OSSpecific__"), dict) else []:
        pass
    rows.append((min(dates.values()) if dates else dt.datetime.max, ssid, dates))
for first, ssid, dates in sorted(rows, key=lambda r: r[0]):
    print(f"{ssid}")
    for x, t in sorted(dates.items(), key=lambda kv: kv[1]):
        print(f"    {x:17} {t:%Y-%m-%d %H:%M} UTC")
EOF
chown -R "$U" "$OUT"
echo "Saved: $OUT"
