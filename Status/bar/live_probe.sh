#!/bin/bash
# live_probe.sh - FleetDev's fast "is it alive?" probe, the strip's early warning.
#
# Every ~2 s, tries a TCP connect to each fleet machine's probe_port (from
# Status/config.py, so the host list follows the checker). Counts consecutive
# misses per machine and writes ~/.fleetbar/live.json, which fleetbar reads and
# hands to the page. The page inverts a tile once misses reach the limit.
#
# False-alarm guards:
#   - a miss needs two connects, 0.5 s apart, to both fail
#   - normal machines need 5 misses in a row, remote-site ones 10
#   - if this loop itself stalls (gap > 12 s), streaks restart instead of counting the gap
#   - the page only dims laptops (they do sleep), shows one banner when most of the fleet
#     fails at once, and clears a warning once the checker (other machines) hears the host
#     answer
#   - every suspect/clear is logged to ~/.fleetbar/live_events.log for a shadow review
#
# Runs under launchd (com.dennis.fleetbar-live). Keep it bash + /usr/bin/nc: macOS
# gates LAN access for a launchd job on the process that opens the socket (see
# wall-image/README.md), so nc must be a direct child of a bash.
set -u

dir="$(cd "$(dirname "$0")" && pwd)"
status_dir="$(cd "$dir/.." && pwd)"
out_dir="$HOME/.fleetbar"
out="$out_dir/live.json"
events="$out_dir/live_events.log"
mkdir -p "$out_dir"
tmp="$(mktemp -d "${TMPDIR:-/tmp}/liveprobe.XXXXXX")"
trap 'rm -rf "$tmp"' EXIT
trap 'exit 0' INT TERM

log() { echo "$(date '+%F %T') $*" >> "$events"; }

# name|ip|port|class  (python only reads the config; it opens no sockets)
list="$(/usr/bin/python3 -I -c '
import sys
sys.path.insert(0, sys.argv[1])
import config
for m in config.FLEET:
    n = m["tailscale_name"]
    if n == "fleetdev":
        continue
    c = "portable" if n in config.PORTABLE_HOSTS else "remote" if n in config.REMOTE_LINK_HOSTS else "normal"
    print("%s|%s|%s|%s" % (n, m.get("tailscale_ip") or n, m.get("probe_port", 22), c))
' "$status_dir")" || { echo "live_probe: could not read config" >&2; exit 1; }

count=0
while IFS='|' read -r name ip port class; do
  [ -n "$name" ] || continue
  names[count]=$name; ips[count]=$ip; ports[count]=$port; classes[count]=$class
  case "$class" in
    remote) limit[count]=10; tmo[count]=2 ;;
    *)      limit[count]=5;  tmo[count]=1 ;;
  esac
  fails[count]=0; first[count]=0
  count=$((count + 1))
done <<EOF
$list
EOF
[ "$count" -gt 0 ] || { echo "live_probe: no hosts" >&2; exit 1; }

probe() {  # ip port seconds
  /usr/bin/nc -z -G "$3" "$1" "$2" >/dev/null 2>&1 && return 0
  sleep 0.5
  /usr/bin/nc -z -G "$3" "$1" "$2" >/dev/null 2>&1
}

log "probe started: $count hosts"
last=$(date +%s)
while true; do
  now=$(date +%s)
  reset=0
  [ $((now - last)) -gt 12 ] && reset=1
  last=$now

  i=0
  while [ "$i" -lt "$count" ]; do
    ( probe "${ips[i]}" "${ports[i]}" "${tmo[i]}" && echo 1 || echo 0 ) > "$tmp/$i" &
    i=$((i + 1))
  done
  wait

  json="{\"updated\":$now,\"hosts\":{"
  i=0
  while [ "$i" -lt "$count" ]; do
    result="$(cat "$tmp/$i" 2>/dev/null)"
    if [ "$result" = 1 ]; then
      if [ "${fails[i]}" -ge "${limit[i]}" ]; then
        log "CLEAR   ${names[i]} (${classes[i]}) after $((now - first[i]))s"
      fi
      fails[i]=0; first[i]=0
    elif [ "$reset" = 1 ]; then
      fails[i]=0; first[i]=0
    else
      [ "${fails[i]}" -eq 0 ] && first[i]=$now
      fails[i]=$((fails[i] + 1))
      [ "${fails[i]}" -eq "${limit[i]}" ] && log "SUSPECT ${names[i]} (${classes[i]}) ${fails[i]} misses since $(date -r "${first[i]}" '+%T')"
    fi
    [ "$i" -gt 0 ] && json="$json,"
    json="$json\"${names[i]}\":{\"c\":\"${classes[i]}\",\"f\":${fails[i]},\"t\":${limit[i]},\"ff\":${first[i]}}"
    i=$((i + 1))
  done
  json="$json}}"

  printf '%s\n' "$json" > "$out.tmp" && mv "$out.tmp" "$out"
  sleep 1
done
