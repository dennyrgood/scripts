#!/opt/homebrew/bin/bash
# Created: 2026-08-30 UTC — denniss-macbook-air (mb) service health monitor, modeled on
# MathesMacMini/mathes-mac-mini-health-monitor.sh but scoped to what actually runs on
# THIS box: the local web services in `launchmgr status`. Does NOT port mmm's
# Plex/Syncthing/NUT-UPS checks — none of those run here.
#
# 2026-09-20: dropped the comfy-fleet-scan freshness check. The scan agent
# (com.dennis.comfy-fleet-scan) isn't loaded on this box anymore -- it moved to
# fleetdev, and the plist stays in the repo (launchagents/) as a backup in case
# it's ever moved back here, but leave that plist alone. This monitor kept
# alerting "COMFY FLEET SCAN STALE" for a job that's intentionally not running
# here. mb-nightly-summary.sh has its own comfy-fleet-scan freshness check;
# revisit that one too if it starts firing for the same reason.
#
# 2026-12-25: comfy-fleet-http, search-adv-web, search-shows-web, tmdb-explorer and
# travel-http were decommissioned on this box (plists moved to
# ~/Library/LaunchAgents-disabled/; fleetdev runs comfy/tmdb/travel, search* retired
# fleet-wide), so their checks -- and the COMFY_HTTP auto-heal -- were removed here.
#
# Services covered here (all launchd KeepAlive):
#   fleet-metrics-server (9100, serves this box's own heartbeat/metrics files)
#   heartbeat-writer    (writes those files — no HTTP endpoint of its own)
#
# Run via launchd every 5 min (see com.dennis.mb-health-monitor.plist). Alerts on
# first detection and every 30 min while a condition persists; sends all-clear when
# it resolves; silent when everything's healthy. Missing vs down distinction per
# service (mirrors mmm/WBU): missing = process not found (crashed/quit), down =
# process running but its own HTTP endpoint isn't answering (hung).

HOST="denniss-macbook-air"
TO="dennyrgood@yahoo.com"
MSMTP="/opt/homebrew/bin/msmtp"
STATE_FILE="/tmp/denniss-macbook-air-monitor-state.tmp"
NOW=$(date +%s)
ALERT_INTERVAL=$((30 * 60))
FAIL_THRESHOLD=2   # consecutive 5-min samples before alerting (anti-flap on restarts)

# 2026-10-19: METRICS_SERVER stalls ~20s at random since Internet Sharing went on
# (Oct 17); even with per-run retries, two unlucky runs in a row still flapped.
FAIL_THRESHOLD_METRICS_SERVER=3   # ~15 min
threshold_for() {
    local svc=$1 override
    override=$(eval echo \$FAIL_THRESHOLD_${svc})
    echo "${override:-$FAIL_THRESHOLD}"
}

# HEARTBEAT_WRITER has no HTTP endpoint of its own — its "down" state comes from the
# freshness check below instead of check_service's usual curl. FLEET_METRICS's own
# liveness proof IS this box's own heartbeat file being served, so that doubles as
# its check URL.
METRICS_SERVER_PROC_PATTERN="fleet_metrics_server.py"
METRICS_SERVER_URL="http://127.0.0.1:9100/heartbeat_${HOST}.txt"
HEARTBEAT_WRITER_PROC_PATTERN="onedrive_heartbeat_writer_all_macs.py"
HEARTBEAT_FILE="$HOME/fleet_monitor/heartbeat_${HOST}.txt"
HEARTBEAT_STALE_SECS=600   # writer heartbeats every 150s — 4x margin before alerting
# 2026-11-08: launchd fires this job right after any wake, including a 45s lid-closed
# DarkWake, when the heartbeat file is still as old as the sleep was and the writer's
# time.sleep loop hasn't caught up yet -> false "NOT RESPONDING". kern.waketime is
# updated on dark wakes too, so skip the freshness check this long after any wake.
HEARTBEAT_WAKE_GRACE_SECS=300

SERVICES="METRICS_SERVER HEARTBEAT_WRITER"

# --- Load state (defaults to zero/inactive if file absent) ---
for svc in $SERVICES; do
    eval "MISSING_${svc}_LAST_ALERT=0; MISSING_${svc}_ACTIVE=0; MISSING_${svc}_STREAK=0"
    eval "DOWN_${svc}_LAST_ALERT=0;    DOWN_${svc}_ACTIVE=0;    DOWN_${svc}_STREAK=0"
done

[ -f "$STATE_FILE" ] && source "$STATE_FILE"

# --- Check: all services (process presence, then HTTP health if present) ---
declare -A MISSING_TRIGGERED DOWN_TRIGGERED DOWN_DETAIL_HTTP
# 2026-10-18: on a non-200, log *why* (HTTP code, curl exit, elapsed) to this script's
# log and carry it into the alert body. Two self-resolving METRICS_SERVER outages
# (Oct 17 12:36, Oct 18 10:14) couldn't be diagnosed after the fact because only a
# pass/fail was kept. curl exit 28 = hit --max-time, 7 = connection refused,
# 0 with a non-200 code = server answered with an error (e.g. 404 on the file).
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
            # 2026-10-19: up to 3 tries per run. Since Oct 17 (Internet Sharing on, cruise
            # wifi) ~1 in 3 launchd-run METRICS_SERVER probes hit the 5s timeout at random
            # while interactive probes answer in ms; two unlucky runs in a row = alert, the
            # next good one = all-clear, i.e. an email pair every ~30 min. A hung server
            # fails all 3 tries, so real outages still alert.
            local out rc elapsed try
            for try in 1 2 3; do
                out=$(curl -s -o /dev/null -w "%{http_code} %{time_total}" --max-time 5 "$url" 2>/dev/null)
                rc=$?
                CODE=${out%% *}
                elapsed=${out##* }
                [ "$CODE" = "200" ] && break
                [ "$try" -lt 3 ] && sleep 2
            done
            if [ "$CODE" = "200" ]; then
                [ "$try" -gt 1 ] && echo "$(date '+%Y-%m-%d %H:%M:%S') ${svc} probe ok on try ${try}"
                DOWN_TRIGGERED[$svc]=0
            else
                DOWN_TRIGGERED[$svc]=1
                DOWN_DETAIL_HTTP[$svc]="HTTP ${CODE:-none}, curl exit ${rc}, ${elapsed:-?}s -- ${url}"
                echo "$(date '+%Y-%m-%d %H:%M:%S') ${svc} probe failed: ${DOWN_DETAIL_HTTP[$svc]}"
            fi
        fi
    fi
}
check_service METRICS_SERVER "$METRICS_SERVER_PROC_PATTERN" "$METRICS_SERVER_URL"
check_service HEARTBEAT_WRITER "$HEARTBEAT_WRITER_PROC_PATTERN" ""

# --- Check: heartbeat-writer freshness (only meaningful if the basic check above
# didn't already find it missing) — same shape as mmm's version: no HTTP endpoint
# to probe, so a hang (process alive, stuck mid-loop) can only be caught by checking
# whether HEARTBEAT_FILE is actually still being updated. ---
DOWN_DETAIL_HEARTBEAT_WRITER=""
if [ "${MISSING_TRIGGERED[HEARTBEAT_WRITER]}" -eq 0 ]; then
    if [ ! -f "$HEARTBEAT_FILE" ]; then
        DOWN_TRIGGERED[HEARTBEAT_WRITER]=1
        DOWN_DETAIL_HEARTBEAT_WRITER="${HEARTBEAT_FILE} does not exist yet.\n"
    else
        HB_AGE=$(( NOW - $(stat -f %m "$HEARTBEAT_FILE") ))
        WAKE_EPOCH=$(sysctl -n kern.waketime 2>/dev/null | sed -n 's/.*sec = \([0-9]*\),.*/\1/p')
        SINCE_WAKE=$(( NOW - ${WAKE_EPOCH:-0} ))
        if [ "$HB_AGE" -gt "$HEARTBEAT_STALE_SECS" ] && [ "$SINCE_WAKE" -ge "$HEARTBEAT_WAKE_GRACE_SECS" ]; then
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

for svc in $SERVICES; do
    # Missing (process not found)
    trig=${MISSING_TRIGGERED[$svc]}
    last=$(eval echo \$MISSING_${svc}_LAST_ALERT)
    active=$(eval echo \$MISSING_${svc}_ACTIVE)
    streak=$(eval echo \$MISSING_${svc}_STREAK)
    read verdict new_streak <<< "$(check_condition_streak $trig $last $active $streak $(threshold_for $svc))"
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
        read verdict new_streak <<< "$(check_condition_streak $trig $last $active $streak $(threshold_for $svc))"
        eval "DOWN_${svc}_STREAK=$new_streak"
        case "$verdict" in
            alert)
                eval "DOWN_${svc}_LAST_ALERT=$NOW; DOWN_${svc}_ACTIVE=1"
                ALERT_BODY+="=== ${svc} NOT RESPONDING ===\n"
                if [ "$svc" = "HEARTBEAT_WRITER" ] && [ -n "$DOWN_DETAIL_HEARTBEAT_WRITER" ]; then
                    ALERT_BODY+="Present for ${new_streak} consecutive checks (~$((new_streak * 5)) min):\n$(echo -e "$DOWN_DETAIL_HEARTBEAT_WRITER")\n\n"
                else
                    ALERT_BODY+="Process is running but its HTTP endpoint did not return 200 for ${new_streak} consecutive checks.\n"
                    ALERT_BODY+="Latest probe: ${DOWN_DETAIL_HTTP[$svc]}\n"
                    ALERT_BODY+="(earlier probes: grep '${svc} probe failed' ~/Library/Logs/mb_health_monitor.log)\n\n"
                fi
                ;;
            clear)   eval "DOWN_${svc}_ACTIVE=0"
                     CLEAR_BODY+="  - ${svc} is responding again\n" ;;
            suppress) eval "DOWN_${svc}_ACTIVE=1" ;;
            wait|ok) eval "DOWN_${svc}_ACTIVE=0" ;;
        esac
    fi
done

# --- Educational footer ---
FOOTER="------------------------------------------------------------------------
WHAT THESE ALERTS MEAN AND WHAT TO DO
------------------------------------------------------------------------

<SVC> MISSING:
No process matching the service's launchd command was found — it quit or
crashed. Requires ${FAIL_THRESHOLD} consecutive checks (~$((FAIL_THRESHOLD * 5)) min) before
alerting (METRICS_SERVER uses ${FAIL_THRESHOLD_METRICS_SERVER}), to ride out a normal restart.
All of these are launchd KeepAlive agents, so this firing at all usually means
it's crash-looping faster than launchd can win.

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
------------------------------------------------------------------------"

# --- Save state ---
{
    for svc in $SERVICES; do
        for k in MISSING_${svc}_LAST_ALERT MISSING_${svc}_ACTIVE MISSING_${svc}_STREAK \
                 DOWN_${svc}_LAST_ALERT DOWN_${svc}_ACTIVE DOWN_${svc}_STREAK; do
            echo "$k=$(eval echo \$$k)"
        done
    done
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

# --- Heartbeat (matches mmm's rationale) ---
# Everything above is silent by design on a healthy run -- one line per run, always
# emitted, to plain stdout so com.dennis.mb-health-monitor.plist's StandardOutPath
# gives positive proof the job ran vs. silently broke.
ACTIVE_COUNT=$(grep -c "_ACTIVE=1" "$STATE_FILE" 2>/dev/null || true)
ACTIVE_COUNT=${ACTIVE_COUNT:-0}
echo "$(date '+%Y-%m-%d %H:%M:%S') check complete — ${ACTIVE_COUNT} active alert(s)"
