#!/bin/bash
# Data loop for the git panel (esp-firmware/trmnl_gitpanel): every 15 min run
# fleet-git-check and draw it. The panel's keys make wall_server.py drop a
# request file here; this loop picks it up within 2 s. Bash runs ssh itself --
# see README.md, macOS Local Network quirk.
#   gitpanel.sh --once    check and draw once
export PATH="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
cd "$(dirname "$0")" || exit 1
OUT=inbox/gitpanel
mkdir -p "$OUT"

render() { ./venv/bin/python gitpanel_render.py "$@" || echo "render failed"; }

check() {
  ../fleet-git-check >"$OUT/check.new" 2>/dev/null && mv "$OUT/check.new" "$OUT/check.txt"
  date +%s >"$OUT/checked"
}

main() {
  if [ "${1:-}" = "--once" ]; then check; render --force; return; fi
  local last=0
  while true; do
    touch "$OUT/alive"
    if [ -e "$OUT/request_pull" ]; then
      echo "$(date '+%F %T') pull requested"
      render --banner "PULLING THE FLEET ..."
      ../fleet-git-pull >"$OUT/pull.txt" 2>&1
      cat "$OUT/pull.txt"
      render --banner "pulled, now checking ..."
      check
      render --force --pulled
      rm -f "$OUT/request_pull" "$OUT/request_check"
      last=$(date +%s)
    elif [ -e "$OUT/request_check" ]; then
      render --banner "CHECKING ..."
      check
      render --force
      rm -f "$OUT/request_check"
      last=$(date +%s)
    elif [ $(($(date +%s) - last)) -ge 900 ]; then
      check
      render
      last=$(date +%s)
    fi
    sleep 2
  done
}

# All on one line: a pull can update this very file while it runs.
main "$@"; exit
