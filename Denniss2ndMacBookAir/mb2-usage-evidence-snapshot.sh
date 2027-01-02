#!/bin/bash
# mb2-usage-evidence-snapshot.sh — preserve records of local, physical use of this Mac
# before macOS rotates them away. Copies (never modifies) the sources and writes
# SHA-256 manifests so later tampering is detectable.
#
# Sources and how long macOS keeps them:
#   pmset -g log + /var/log/powermanagement/*.asl   ~1 week   physical HID input (built-in keyboard,
#                                                              trackpad, USB receiver) vs JumpConnect remote
#   unified log (loginwindow/coreauthd/biometrics)  ~days     screen unlocks, Touch ID / password
#                                                    ~days     copy of the power log's input events (powerd)
#   knowledgeC.db                                    ~4 weeks  Screen Time app usage, display backlit
#   Biome (App.InFocus, Screen.Sharing, BT, Wi-Fi)   ~4 weeks  foreground app, screen-sharing sessions
#   Jump Desktop logs (Service/Agent/access/Viewer)  varies    incoming remote sessions (to exclude) + outgoing
#   Firefox moz_places_metadata                      long      per-page key presses / typing / scrolling
#                                                              (local only, not synced)
#   Firefox places.sqlite (weekly, --full)           years     history (includes Firefox Sync visits!)
#   last, git reflogs, ~/.claude history             varies    local terminal / git / Claude activity
#
# Layout under ROOT (default ~/Documents/usage-evidence):
#   rolling/<source>/<file>   dated log files, copied once (never overwritten), hashed in rolling/SHA256SUMS.log
#   <YYYY-MM-DD_HHMMSS>/      per-run snapshot with its own SHA256SUMS.txt
#   manifest-hash-log.txt     one line per run: stamp + hash of that run's manifest
#
# Usage: mb2-usage-evidence-snapshot.sh [--full] [ROOT]
#   --full  also copy the whole Firefox history DB and Claude transcripts (automatic on Mondays)
set -u
PATH=/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin
FULL=0
[ "${1:-}" = "--full" ] && { FULL=1; shift; }
[ "$(date +%u)" = 1 ] && FULL=1
ROOT="${1:-$HOME/Documents/usage-evidence}"
STAMP=$(date +%Y-%m-%d_%H%M%S)
D="$ROOT/$STAMP"
R="$ROOT/rolling"
mkdir -p "$D" "$R"
cd "$D" || exit 1
ERR="$D/errors.txt"

# Copy a file into rolling/<sub>/ once; record its hash the first time.
# With a 3rd arg "gz" the copy is stored gzipped: the log gets the hash of the ORIGINAL file (verifiable by
# `gunzip -c f.gz | shasum -a 256`) and of the .gz itself.
roll() {  # roll <sub> <file> [gz]
  local sub="$1" f="$2" b; b=$(basename "$2")
  mkdir -p "$R/$sub"
  if [ "${3:-}" = gz ]; then
    [ -e "$R/$sub/$b.gz" ] || [ -e "$R/$sub/$b" ] && return
    local h; h=$(shasum -a 256 "$f" | awk '{print $1}') || return
    gzip -9 -c "$f" > "$R/$sub/$b.gz.tmp" 2>>"$ERR" && touch -r "$f" "$R/$sub/$b.gz.tmp" && mv "$R/$sub/$b.gz.tmp" "$R/$sub/$b.gz" &&
      (cd "$R" && echo "$h  $sub/$b" >> SHA256SUMS.log && shasum -a 256 "$sub/$b.gz" >> SHA256SUMS.log)
  elif [ ! -e "$R/$sub/$b" ]; then
    cp -p "$f" "$R/$sub/$b" 2>>"$ERR" && (cd "$R" && shasum -a 256 "$sub/$b" >> SHA256SUMS.log)
  fi
}

{
  echo "snapshot_time: $(date '+%Y-%m-%d %H:%M:%S %z')"
  echo "mode: $([ $FULL = 1 ] && echo full || echo daily)"
  echo "hostname: $(hostname)"
  echo "user: $(id -un)"
  system_profiler SPHardwareDataType 2>/dev/null | grep -E "Model Name|Model Identifier|Serial Number|Hardware UUID"
  sw_vers
  echo "timezone: $(readlink /etc/localtime)"
  echo "uptime: $(uptime)"
} > 00-machine-info.txt
# Clone evidence: ByHost prefs are keyed by hardware UUID; the oldest one for THIS Mac's UUID marks when
# the user data (cloned from mb, UUID 240539F0-...) first ran on this hardware.
( cd "$HOME/Library/Preferences/ByHost" && stat -f '%SB  born  %N' -t '%Y-%m-%d %H:%M:%S' * | sort ) > byhost-birthtimes.txt 2>>"$ERR"

# --- power log: physical input vs remote ---
# The full text log duplicates the .asl files kept in rolling/ (and can be 100s of MB when iCloud's cloudd floods it),
# so it is only kept on --full runs; the activity extract is kept every run.
pmset -g log > pmset-log.txt 2>>"$ERR"
grep -E "Display is turned|UserIsActive|JumpConnect|Wake from|Sleep  " pmset-log.txt > pmset-activity-extract.txt
if [ $FULL = 1 ]; then gzip -9 pmset-log.txt; else rm -f pmset-log.txt; fi
# Completed daily .asl files (skip today's, still being written)
TODAY=$(date +%Y.%m.%d)
for f in /private/var/log/powermanagement/*.asl; do
  [ -f "$f" ] && [ "$(basename "$f" .asl)" != "$TODAY" ] && roll powermanagement "$f" gz
done

# --- unified log: unlocks, auth, HID activity (last 2 days; overlapping runs are fine) ---
/usr/bin/log show --last 2d --style compact --predicate \
  'process == "loginwindow" OR process == "coreauthd" OR process == "biometrickitd" OR (process == "powerd" AND eventMessage CONTAINS[c] "unlocked")' \
  2>>"$ERR" | gzip -9 > unifiedlog-unlock-auth-2d.txt.gz

# Second copy of the power log's input events (keyboard/trackpad/mouse vs JumpConnect), last 3 days. Covers the current
# day, whose .asl isn't copied until it is complete: a macOS update wiped /var/log/powermanagement on 2026-12-19.
/usr/bin/log show --last 3d --predicate 'process == "powerd" AND eventMessage CONTAINS "UserIsActive"' \
  2>>"$ERR" | gzip -9 > powerd-activity-3d.txt.gz

# --- Screen Time / Biome ---
KDB="$HOME/Library/Application Support/Knowledge/knowledgeC.db"
[ -f "$KDB" ] && sqlite3 -readonly "$KDB" ".backup '$D/knowledgeC.db'" 2>>"$ERR" && gzip -9 knowledgeC.db
B="$HOME/Library/Biome/streams/restricted"
tar czf biome-local.tgz -C "$B" \
  $(cd "$B" && for s in App.InFocus Screen.Sharing Device.Wireless.Bluetooth Device.Wireless.WiFi _DKEvent.Wifi.Connection App.WebApp.InFocus Notification.Usage; do [ -d "$s/local" ] && echo "$s/local"; done) 2>>"$ERR"

# --- Jump Desktop logs (completed dated files once; access.log each run) ---
for f in "/Library/Logs/Jump Desktop"/Service_*.log "$HOME/Library/Logs/Jump Desktop"/Agent_*.log \
         "$HOME/Library/Containers/com.p5sys.jump.mac.viewer/Data/Library/Logs/Jump Desktop"/Viewer_*.log; do
  [ -f "$f" ] || continue
  case "$f" in *"$(date +%Y_%m_%d)"*) continue;; esac
  roll jump-desktop "$f"
done
cp -p "/Library/Logs/Jump Desktop/access.log" jump-access.log 2>>"$ERR"

# --- Firefox: local interaction metadata (keys/typing/scroll), every run ---
for P in "$HOME/Library/Application Support/Firefox/Profiles/"*/; do
  [ -f "$P/places.sqlite" ] || continue
  n=$(basename "$P")
  tmp=$(mktemp -d)
  # Firefox holds an exclusive lock while running, so copy the DB + WAL and read the copy
  cp "$P/places.sqlite" "$tmp/p.sqlite" 2>>"$ERR" || { rm -rf "$tmp"; continue; }
  [ -f "$P/places.sqlite-wal" ] && cp "$P/places.sqlite-wal" "$tmp/p.sqlite-wal"
  sqlite3 "$tmp/p.sqlite" "pragma wal_checkpoint(TRUNCATE);" >/dev/null 2>>"$ERR"
  # -csv must come before -header: since macOS 27.3 (sqlite 3.54) a later -csv switches the header off again
  sqlite3 -csv -header "$tmp/p.sqlite" "
    select datetime(m.created_at/1000,'unixepoch','localtime') started_local,
           datetime(m.updated_at/1000,'unixepoch','localtime') updated_local,
           m.total_view_time/1000 view_s, m.typing_time/1000 typing_s, m.key_presses,
           m.scrolling_time/1000 scrolling_s, m.scrolling_distance, p.url
    from moz_places_metadata m join moz_places p on p.id=m.place_id order by m.created_at;" \
    2>>"$ERR" | gzip -9 > "firefox-$n-interactions.csv.gz"
  if [ $FULL = 1 ]; then gzip -9 -c "$tmp/p.sqlite" > "firefox-$n-places.sqlite.gz"; fi
  rm -rf "$tmp"
done

# --- logins, git, Claude ---
last > last.txt 2>&1
tar czf git-reflogs.tgz -C "$HOME/repos" $(cd "$HOME/repos" && ls -d */.git/logs 2>/dev/null) 2>>"$ERR"
[ -f "$HOME/.claude/history.jsonl" ] && cp -p "$HOME/.claude/history.jsonl" claude-history.jsonl
if [ $FULL = 1 ]; then
  [ -d "$HOME/.claude/projects" ] && tar czf claude-projects-transcripts.tgz -C "$HOME/.claude" projects 2>/dev/null
  [ -f "$HOME/.zsh_history" ] && cp -p "$HOME/.zsh_history" zsh_history.txt
  # Other browsers' history (local vs synced visits are distinguishable in these)
  [ -f "$HOME/Library/Safari/History.db" ] && gzip -9 -c "$HOME/Library/Safari/History.db" > safari-History.db.gz 2>>"$ERR"
  for H in "$HOME/Library/Application Support/Microsoft Edge/"*/History "$HOME/Library/Application Support/Google/Chrome/"*/History; do
    [ -f "$H" ] || continue
    b=$(echo "$H" | sed -E 's|.*Application Support/||; s|/History$||; s|[ /]|_|g')
    gzip -9 -c "$H" > "history-$b.sqlite.gz" 2>>"$ERR"
  done
fi

# --- Daily report (added 2026-11-24): regenerate from everything saved so far. reports/ keeps one set
# per date; a copy also goes into this snapshot so it's covered by the same checksum manifest. ---
# BRP tracker: keep a dated copy with each snapshot (shows what the tracker said that day) and have the reports read
# that copy. Newest BRP_Hoofdverblijf_Tracker*.xlsx in the Spuistraat folder, ignoring "old"/"copy" versions.
TDIR="$HOME/Library/CloudStorage/OneDrive-Personal/DropBoxReplacement/MathesDropBox/0PrintDelete/DHM Specific/Spuistraat"
# Local canonical copy (added 2026-11-29): each run refreshes it from OneDrive (folder set to "Always Keep on This
# Device"); if that fails the reports use the last good local copy and the error triggers a health alert.
LOCAL_T="$HOME/Documents/BRP-tracker/BRP_Hoofdverblijf_Tracker.xlsx"
PULL="$(dirname "$0")/mb2-tracker-pull.sh"
PULL_OK=0
for try in 1 2 3; do   # may be mid-save in Excel/OneDrive
  PULL_OUT=$("$PULL" 2>&1) && { PULL_OK=1; break; }
  sleep 30
done
[ $PULL_OK = 1 ] || echo "tracker copy from OneDrive failed, reports used the local copy from $(stat -f '%Sm' -t '%Y-%m-%d %H:%M' "$LOCAL_T" 2>/dev/null || echo NONE): $PULL_OUT" >> "$ERR"
echo "$PULL_OUT" > tracker-pull.log
OD_T=$(ls -t "$TDIR"/BRP_Hoofdverblijf_Tracker*.xlsx 2>/dev/null | grep -viE '(^|[^a-z])(old|copy)([^a-z]|$)' | head -1)
if [ -f "$LOCAL_T" ]; then TSRC="$LOCAL_T"; else TSRC="$OD_T"; fi
TARG=()
if [ -n "$TSRC" ]; then
  for try in 1 2 3 4 5 6; do   # may be mid-save in Excel/OneDrive
    cp -p "$TSRC" "tracker-$(basename "$TSRC")" 2>/dev/null && [ "$(head -c 2 "tracker-$(basename "$TSRC")")" = PK ] && break
    sleep 20
  done
  TCOPY="tracker-$(basename "$TSRC")"
  if [ "$(head -c 2 "$TCOPY" 2>/dev/null)" != PK ]; then
    # OneDrive made it cloud-only ("dataless") and a background job may not download it: fall back to the newest
    # readable copy from an earlier snapshot, and flag it so the health monitor alerts.
    rm -f "$TCOPY"
    PREV=$(ls -t "$ROOT"/20*/tracker-*.xlsx 2>/dev/null | while read -r f; do [ "$(head -c 2 "$f")" = PK ] && { echo "$f"; break; }; done)
    echo "tracker not readable (cloud-only in OneDrive? set 'Always Keep on This Device'): $TSRC" >> "$ERR"
    if [ -n "$PREV" ]; then
      TCOPY="tracker-PREVIOUS-$(basename "$(dirname "$PREV")")-$(basename "$PREV" | sed 's/^tracker-//')"
      cp -p "$PREV" "$TCOPY" && echo "reports used the earlier tracker copy $PREV" >> "$ERR"
    fi
  fi
  [ "$(head -c 2 "$TCOPY" 2>/dev/null)" = PK ] && TARG=(--tracker "$D/$TCOPY")
else
  echo "no BRP tracker found in $TDIR" >> "$ERR"
fi

REPORT="$(dirname "$0")/mb2-usage-evidence-report.py"
if [ -f "$REPORT" ]; then
  if python3 "$REPORT" --root "$ROOT" ${TARG[@]+"${TARG[@]}"} > report-run.log 2>&1; then
    for ext in md csv docx; do
      f="$ROOT/reports/report-$(date +%Y-%m-%d).$ext"
      [ -f "$f" ] && cp -p "$f" .
    done
  else
    echo "report generation failed (see report-run.log)" >> "$ERR"
  fi
fi
# Companion report: use outside Thu-Sun evenings (added 2026-11-25)
OTHER="$(dirname "$0")/mb2-usage-evidence-other-slots.py"
if [ -f "$OTHER" ]; then
  if python3 "$OTHER" --root "$ROOT" ${TARG[@]+"${TARG[@]}"} > other-slots-run.log 2>&1; then
    for ext in md csv docx; do
      f="$ROOT/reports/other-slots-$(date +%Y-%m-%d).$ext"
      [ -f "$f" ] && cp -p "$f" .
    done
  else
    echo "other-slots report failed (see other-slots-run.log)" >> "$ERR"
  fi
fi

# Rolling last-6-months report, every day listed (added 2027-01-02)
SIX="$(dirname "$0")/mb2-usage-evidence-6months.py"
if [ -f "$SIX" ]; then
  if python3 "$SIX" --root "$ROOT" ${TARG[@]+"${TARG[@]}"} > last-6-months-run.log 2>&1; then
    for ext in md csv docx; do
      f="$ROOT/reports/last-6-months-$(date +%Y-%m-%d).$ext"
      [ -f "$f" ] && cp -p "$f" .
    done
  else
    echo "last-6-months report failed (see last-6-months-run.log)" >> "$ERR"
  fi
fi

[ -s "$ERR" ] || rm -f "$ERR"
shasum -a 256 * > SHA256SUMS.txt
shasum -a 256 SHA256SUMS.txt | awk '{print $1}' > MANIFEST-HASH.txt
echo "$STAMP $(cat MANIFEST-HASH.txt)" >> "$ROOT/manifest-hash-log.txt"
echo "Saved: $D ($(du -sh "$D" | cut -f1))"
[ -f "$ERR" ] && { echo "Errors:"; cat "$ERR"; }

# Off-site copy to FleetNAS + daily manifest-hash email (added 2027-01-02). Runs after the
# manifest, so it can't write into this snapshot; its result goes to
# ~/Library/Logs/mb2_usage_evidence_offsite.status, which mb2-health-monitor.sh checks.
OFFSITE="$(dirname "$0")/mb2-usage-evidence-offsite.sh"
[ -x "$OFFSITE" ] && "$OFFSITE" "$ROOT" >> "$HOME/Library/Logs/mb2_usage_evidence_offsite.log" 2>&1
exit 0
