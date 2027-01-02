#!/opt/homebrew/bin/bash
# Created: 2026-08-30 UTC — denniss-2nd-macbook-air (mb2) service health monitor, modeled
# on DennissMacBookAir/mb-health-monitor.sh (itself modeled on
# MathesMacMini/mathes-mac-mini-health-monitor.sh) but scoped to what actually runs on
# THIS box. mb2 is NOT a mirror of mb: as of 2026-08-30, `launchmgr status` showed
# com.dennis.search-adv-web, com.dennis.search-shows-web, and com.dennis.tmdb-explorer
# loaded here too, all permanently exit-78 (EX_CONFIG) with empty logs and no process —
# their ProgramArguments pointed at `.venv/bin/python` under repo subdirs that were never
# set up on this box (no venv present at all). Those three were confirmed dead, unloaded,
# and their plists removed from ~/Library/LaunchAgents on this box (never wire them back in
# here without first creating the matching .venv on mb2). No comfy-fleet-http/-scan here
# either — that pair only runs on mb.
#
# Services covered here (all launchd KeepAlive, confirmed actually running 2026-08-30):
#   fleet-metrics-server (9100, serves this box's own heartbeat/metrics files)
#   heartbeat-writer    (writes those files — no HTTP endpoint of its own)
#   (travel-http removed 2026-12-25 -- decommissioned here; fleetdev serves it)
#
# Run via launchd every 5 min (see com.dennis.mb2-health-monitor.plist). Alerts on
# first detection and every 30 min while a condition persists; sends all-clear when
# it resolves; silent when everything's healthy. Missing vs down distinction per
# service (mirrors mb/mmm/WBU): missing = process not found (crashed/quit), down =
# process running but its own HTTP endpoint isn't answering (hung).

HOST="denniss-2nd-macbook-air"
TO="dennyrgood@yahoo.com"
MSMTP="/opt/homebrew/bin/msmtp"
STATE_FILE="/tmp/denniss-2nd-macbook-air-monitor-state.tmp"
NOW=$(date +%s)
ALERT_INTERVAL=$((30 * 60))
FAIL_THRESHOLD=2   # consecutive 5-min samples before alerting (anti-flap on restarts)

# HEARTBEAT_WRITER has no HTTP endpoint of its own — its "down" state comes from the
# freshness check below instead of check_service's usual curl. METRICS_SERVER's own
# liveness proof IS this box's own heartbeat file being served, so that doubles as
# its check URL.
METRICS_SERVER_PROC_PATTERN="fleet_metrics_server.py"
METRICS_SERVER_URL="http://127.0.0.1:9100/heartbeat_${HOST}.txt"
HEARTBEAT_WRITER_PROC_PATTERN="onedrive_heartbeat_writer_all_macs.py"
HEARTBEAT_FILE="$HOME/fleet_monitor/heartbeat_${HOST}.txt"
HEARTBEAT_STALE_SECS=600   # writer heartbeats every 150s — 4x margin before alerting

# --- Load state (defaults to zero/inactive if file absent) ---
for svc in METRICS_SERVER HEARTBEAT_WRITER; do
    eval "MISSING_${svc}_LAST_ALERT=0; MISSING_${svc}_ACTIVE=0; MISSING_${svc}_STREAK=0"
    eval "DOWN_${svc}_LAST_ALERT=0;    DOWN_${svc}_ACTIVE=0;    DOWN_${svc}_STREAK=0"
done

EVIDENCE_LAST_ALERT=0; EVIDENCE_ACTIVE=0
[ -f "$STATE_FILE" ] && source "$STATE_FILE"

# --- Check: daily usage-evidence snapshot (com.dennis.mb2-usage-evidence, added 2026-11-24) ---
# The power log keeps physical keyboard/trackpad input for only ~1 week, so a silently failing
# snapshot job loses evidence permanently. Triggers if the newest snapshot is >26h old, logged
# errors, or is missing knowledgeC/Biome (usually means /bin/bash lost Full Disk Access).
EVIDENCE_ROOT="$HOME/Documents/usage-evidence"
EVIDENCE_MAX_AGE=$((26 * 3600))
EVIDENCE_REALERT=$((12 * 3600))
EVIDENCE_TRIGGERED=0; EVIDENCE_DETAIL=""
# Only judge COMPLETED snapshots (MANIFEST-HASH.txt is written last); one still being written is skipped,
# unless it has been in progress for over 2h (job hung).
EV_LATEST=""
for d in $(ls -d "$EVIDENCE_ROOT"/20[0-9][0-9]-*_* 2>/dev/null | sort -r); do
    if [ -f "$d/MANIFEST-HASH.txt" ]; then EV_LATEST="$d"; break; fi
    if [ $(( NOW - $(stat -f %B "$d") )) -gt 7200 ] && [ "$d" = "$(ls -d "$EVIDENCE_ROOT"/20[0-9][0-9]-*_* | sort | tail -1)" ]; then
        EVIDENCE_TRIGGERED=1; EVIDENCE_DETAIL+="Snapshot started over 2h ago and never finished: ${d}\n"
    fi
done
if [ -z "$EV_LATEST" ]; then
    EVIDENCE_TRIGGERED=1; EVIDENCE_DETAIL="No snapshots found under ${EVIDENCE_ROOT}.\n"
else
    EV_AGE=$(( NOW - $(stat -f %m "$EV_LATEST") ))
    if [ "$EV_AGE" -gt "$EVIDENCE_MAX_AGE" ]; then
        EVIDENCE_TRIGGERED=1; EVIDENCE_DETAIL+="Newest snapshot is $((EV_AGE / 3600))h old: ${EV_LATEST}\n"
    fi
    if [ -s "$EV_LATEST/errors.txt" ]; then
        EVIDENCE_TRIGGERED=1; EVIDENCE_DETAIL+="Newest snapshot logged errors:\n$(head -5 "$EV_LATEST/errors.txt")\n"
    fi
    if [ ! -s "$EV_LATEST/knowledgeC.db.gz" ] || [ "$(stat -f %z "$EV_LATEST/biome-local.tgz" 2>/dev/null || echo 0)" -lt 10000 ]; then
        EVIDENCE_TRIGGERED=1; EVIDENCE_DETAIL+="Newest snapshot is missing Screen Time (knowledgeC) or Biome data — Full Disk Access for /bin/bash may have been revoked.\n"
    fi
    # Off-site copy to FleetNAS + manifest-hash email (mb2-usage-evidence-offsite.sh, added 2027-01-02).
    # Judged 2h after the newest snapshot finished, so a copy still running isn't flagged.
    EV_OFF="$HOME/Library/Logs/mb2_usage_evidence_offsite.status"
    if [ $(( NOW - $(stat -f %m "$EV_LATEST/MANIFEST-HASH.txt") )) -gt 7200 ]; then
        if [ ! -f "$EV_OFF" ]; then
            EVIDENCE_TRIGGERED=1; EVIDENCE_DETAIL+="No FleetNAS copy / checksum email has run yet (${EV_OFF} missing).\n"
        elif [ "$(cut -d' ' -f1 "$EV_OFF")" != "OK" ]; then
            EVIDENCE_TRIGGERED=1; EVIDENCE_DETAIL+="FleetNAS copy or checksum email failed: $(cut -c1-300 "$EV_OFF")\n"
        elif [ "$(cut -d' ' -f2 "$EV_OFF")" != "$(basename "$EV_LATEST")" ]; then
            EVIDENCE_TRIGGERED=1; EVIDENCE_DETAIL+="FleetNAS copy is behind: last copied $(cut -d' ' -f2 "$EV_OFF"), newest snapshot $(basename "$EV_LATEST").\n"
        fi
    fi
fi

# --- Check: all services (process presence, then HTTP health if present) ---
declare -A MISSING_TRIGGERED DOWN_TRIGGERED
check_service() {
    local svc=$1 pattern=$2 url=$3
    if ! pgrep -f "$pattern" >/dev/null 2>&1; then
        MISSING_TRIGGERED[$svc]=1
        DOWN_TRIGGERED[$svc]=0
    else
        MISSING_TRIGGERED[$svc]=0
        if [ -z "$url" ]; then
            # No HTTP endpoint for this one (HEARTBEAT_WRITER) — "down" is decided
            # by the freshness check layered on below instead.
            DOWN_TRIGGERED[$svc]=0
        else
            CODE=$(curl -s -o /dev/null -w "%{http_code}" --max-time 5 "$url" 2>/dev/null)
            if [ "$CODE" = "200" ]; then
                DOWN_TRIGGERED[$svc]=0
            else
                DOWN_TRIGGERED[$svc]=1
            fi
        fi
    fi
}
check_service METRICS_SERVER "$METRICS_SERVER_PROC_PATTERN" "$METRICS_SERVER_URL"
check_service HEARTBEAT_WRITER "$HEARTBEAT_WRITER_PROC_PATTERN" ""

# --- Check: heartbeat-writer freshness (only meaningful if the basic check above
# didn't already find it missing) — same shape as mb/mmm's version: no HTTP endpoint
# to probe, so a hang (process alive, stuck mid-loop) can only be caught by checking
# whether HEARTBEAT_FILE is actually still being updated. ---
DOWN_DETAIL_HEARTBEAT_WRITER=""
if [ "${MISSING_TRIGGERED[HEARTBEAT_WRITER]}" -eq 0 ]; then
    if [ ! -f "$HEARTBEAT_FILE" ]; then
        DOWN_TRIGGERED[HEARTBEAT_WRITER]=1
        DOWN_DETAIL_HEARTBEAT_WRITER="${HEARTBEAT_FILE} does not exist yet.\n"
    else
        HB_AGE=$(( NOW - $(stat -f %m "$HEARTBEAT_FILE") ))
        if [ "$HB_AGE" -gt "$HEARTBEAT_STALE_SECS" ]; then
            DOWN_TRIGGERED[HEARTBEAT_WRITER]=1
            DOWN_DETAIL_HEARTBEAT_WRITER="${HEARTBEAT_FILE} last written $((HB_AGE / 60))m ago (threshold $((HEARTBEAT_STALE_SECS / 60))m).\n"
        fi
    fi
fi

# --- Evaluate each condition: alert / suppress / clear / ok ---
check_condition_streak() {
    local triggered=$1 last_alert=$2 was_active=$3 streak=$4 threshold=$5
    if [ "$triggered" -eq 1 ]; then
        streak=$(( streak + 1 ))
        if [ "$streak" -ge "$threshold" ]; then
            if [ "$was_active" -eq 0 ] || [ $(( NOW - last_alert )) -ge $ALERT_INTERVAL ]; then
                echo "alert $streak"
            else
                echo "suppress $streak"
            fi
        else
            echo "wait $streak"
        fi
    elif [ "$was_active" -eq 1 ]; then
        echo "clear 0"
    else
        echo "ok 0"
    fi
}

ALERT_BODY=""
CLEAR_BODY=""

for svc in METRICS_SERVER HEARTBEAT_WRITER; do
    # Missing (process not found)
    trig=${MISSING_TRIGGERED[$svc]}
    last=$(eval echo \$MISSING_${svc}_LAST_ALERT)
    active=$(eval echo \$MISSING_${svc}_ACTIVE)
    streak=$(eval echo \$MISSING_${svc}_STREAK)
    read verdict new_streak <<< "$(check_condition_streak $trig $last $active $streak $FAIL_THRESHOLD)"
    eval "MISSING_${svc}_STREAK=$new_streak"
    case "$verdict" in
        alert)
            eval "MISSING_${svc}_LAST_ALERT=$NOW; MISSING_${svc}_ACTIVE=1"
            ALERT_BODY+="=== ${svc} MISSING ===\n"
            ALERT_BODY+="No process matching '${svc}' found for ${new_streak} consecutive checks (~$((new_streak * 5)) min).\n\n"
            ;;
        clear)   eval "MISSING_${svc}_ACTIVE=0"
                 CLEAR_BODY+="  - ${svc} process is back\n" ;;
        suppress) eval "MISSING_${svc}_ACTIVE=1" ;;
        wait|ok) eval "MISSING_${svc}_ACTIVE=0" ;;
    esac

    # Down (process present, HTTP health check failing). 2026-09-04 fix: only evaluate
    # this at all when the service isn't ALSO missing this round. check_service() sets
    # DOWN_TRIGGERED[$svc]=0 whenever the process is gone (there's nothing to curl), but
    # treating that as a real "down" reading of 0 fed a false "<svc> is responding
    # again" CLEAR_BODY line the moment a service went from down-but-running straight to
    # missing/crashed — the exact same run that also reports it MISSING. Skipping the
    # eval entirely when missing leaves DOWN_${svc}_ACTIVE/STREAK untouched (frozen, not
    # cleared), so a real recovery still gets correctly reported once the service is
    # actually back and healthy again.
    if [ "${MISSING_TRIGGERED[$svc]}" -eq 0 ]; then
        trig=${DOWN_TRIGGERED[$svc]}
        last=$(eval echo \$DOWN_${svc}_LAST_ALERT)
        active=$(eval echo \$DOWN_${svc}_ACTIVE)
        streak=$(eval echo \$DOWN_${svc}_STREAK)
        read verdict new_streak <<< "$(check_condition_streak $trig $last $active $streak $FAIL_THRESHOLD)"
        eval "DOWN_${svc}_STREAK=$new_streak"
        case "$verdict" in
            alert)
                eval "DOWN_${svc}_LAST_ALERT=$NOW; DOWN_${svc}_ACTIVE=1"
                ALERT_BODY+="=== ${svc} NOT RESPONDING ===\n"
                if [ "$svc" = "HEARTBEAT_WRITER" ] && [ -n "$DOWN_DETAIL_HEARTBEAT_WRITER" ]; then
                    ALERT_BODY+="Present for ${new_streak} consecutive checks (~$((new_streak * 5)) min):\n$(echo -e "$DOWN_DETAIL_HEARTBEAT_WRITER")\n\n"
                else
                    ALERT_BODY+="Process is running but its HTTP endpoint did not return 200 for ${new_streak} consecutive checks.\n\n"
                fi
                ;;
            clear)   eval "DOWN_${svc}_ACTIVE=0"
                     CLEAR_BODY+="  - ${svc} is responding again\n" ;;
            suppress) eval "DOWN_${svc}_ACTIVE=1" ;;
            wait|ok) eval "DOWN_${svc}_ACTIVE=0" ;;
        esac
    fi
done

# Usage-evidence snapshot: alert on first detection, re-alert every 12h, all-clear when fixed.
if [ "$EVIDENCE_TRIGGERED" -eq 1 ]; then
    if [ "$EVIDENCE_ACTIVE" -eq 0 ] || [ $(( NOW - EVIDENCE_LAST_ALERT )) -ge $EVIDENCE_REALERT ]; then
        EVIDENCE_LAST_ALERT=$NOW
        ALERT_BODY+="=== USAGE EVIDENCE SNAPSHOT ===\n${EVIDENCE_DETAIL}\n"
    fi
    EVIDENCE_ACTIVE=1
elif [ "$EVIDENCE_ACTIVE" -eq 1 ]; then
    EVIDENCE_ACTIVE=0
    CLEAR_BODY+="  - usage-evidence snapshot is current and complete again\n"
fi

# --- Educational footer ---
FOOTER="------------------------------------------------------------------------
WHAT THESE ALERTS MEAN AND WHAT TO DO
------------------------------------------------------------------------

<SVC> MISSING:
No process matching the service's launchd command was found — it quit or
crashed. Requires ${FAIL_THRESHOLD} consecutive checks (~$((FAIL_THRESHOLD * 5)) min) before
alerting, to ride out a normal restart. All of these are launchd KeepAlive
agents, so this firing at all usually means it's crash-looping faster than
launchd can win.

What to do:
  1. launchctl list | grep com.dennis
  2. launchctl kickstart -k gui/\$(id -u)/com.dennis.<label>
  3. Check that service's own log under ~/Library/Logs/ for why it exited.

<SVC> NOT RESPONDING:
The process is running but its own HTTP endpoint isn't answering — likely hung.

What to do:
  1. curl the service's URL (see the *_URL constants at the top of this script)
  2. If hung: launchctl kickstart -k gui/\$(id -u)/com.dennis.<label>

HEARTBEAT_WRITER MISSING:
No process matching '${HEARTBEAT_WRITER_PROC_PATTERN}' found — this box's own
fleet-status heartbeat/machine_info/metrics_history files have stopped
updating, which silently blinds the fleet dashboard to this box even though
everything else here may be fine.

What to do:
  1. launchctl kickstart -k gui/\$(id -u)/com.dennis.heartbeat-writer
  2. cat ~/Library/Logs/heartbeat_writer.log — look for why it exited

HEARTBEAT_WRITER NOT RESPONDING:
The process is running but ${HEARTBEAT_FILE} hasn't been updated within
${HEARTBEAT_STALE_SECS}s (it should tick every 150s) — likely hung mid-loop.

What to do:
  1. ls -la ${HEARTBEAT_FILE}   -- confirm how stale
  2. launchctl kickstart -k gui/\$(id -u)/com.dennis.heartbeat-writer

METRICS_SERVER MISSING / NOT RESPONDING:
No process matching '${METRICS_SERVER_PROC_PATTERN}', or it's running but not
serving this box's own heartbeat file over HTTP (127.0.0.1:9100). The fleet
checker pulls from here over Tailscale — either failure mode means the fleet
dashboard can't see this box, even if HEARTBEAT_WRITER itself is fine.

What to do:
  1. curl http://127.0.0.1:9100/heartbeat_${HOST}.txt
  2. launchctl kickstart -k gui/\$(id -u)/com.dennis.fleet-metrics-server

USAGE EVIDENCE SNAPSHOT:
The daily snapshot (com.dennis.mb2-usage-evidence, noon) is late, logged errors,
or couldn't read Screen Time/Biome. The power log keeps physical keyboard/mouse
input for only ~1 week — fix within a few days or those evenings are lost.

What to do:
  1. tail ~/Library/Logs/mb2_usage_evidence.log
  2. If 'authorization denied' / 'Operation not permitted': System Settings >
     Privacy & Security > Full Disk Access — make sure /bin/bash is listed and on.
  3. launchctl kickstart gui/\$(id -u)/com.dennis.mb2-usage-evidence
  If it's the FleetNAS copy or checksum email: tail ~/Library/Logs/mb2_usage_evidence_offsite.log,
  then run Denniss2ndMacBookAir/mb2-usage-evidence-offsite.sh by hand once FleetNAS is reachable.
------------------------------------------------------------------------"

# --- Save state ---
{
    for svc in METRICS_SERVER HEARTBEAT_WRITER; do
        for k in MISSING_${svc}_LAST_ALERT MISSING_${svc}_ACTIVE MISSING_${svc}_STREAK \
                 DOWN_${svc}_LAST_ALERT DOWN_${svc}_ACTIVE DOWN_${svc}_STREAK; do
            echo "$k=$(eval echo \$$k)"
        done
    done
    echo "EVIDENCE_LAST_ALERT=$EVIDENCE_LAST_ALERT"
    echo "EVIDENCE_ACTIVE=$EVIDENCE_ACTIVE"
} > "$STATE_FILE"

# --- Send alert email ---
if [ -n "$ALERT_BODY" ]; then
    {
        echo "Subject: [${HOST}] HEALTH ALERT -- $(date '+%Y-%m-%d %H:%M')"
        echo ""
        echo -e "$ALERT_BODY"
        echo "$FOOTER"
    } | "$MSMTP" -a icloud "$TO"
fi

# --- Send all-clear email ---
if [ -n "$CLEAR_BODY" ]; then
    {
        echo "Subject: [${HOST}] ALL CLEAR -- $(date '+%Y-%m-%d %H:%M')"
        echo ""
        echo "The following conditions have resolved:"
        echo ""
        echo -e "$CLEAR_BODY"
    } | "$MSMTP" -a icloud "$TO"
fi

# --- Heartbeat (matches mb/mmm's rationale) ---
# Everything above is silent by design on a healthy run -- one line per run, always
# emitted, to plain stdout so com.dennis.mb2-health-monitor.plist's StandardOutPath
# gives positive proof the job ran vs. silently broke.
ACTIVE_COUNT=$(grep -c "_ACTIVE=1" "$STATE_FILE" 2>/dev/null || true)
ACTIVE_COUNT=${ACTIVE_COUNT:-0}
echo "$(date '+%Y-%m-%d %H:%M:%S') check complete — ${ACTIVE_COUNT} active alert(s)"
