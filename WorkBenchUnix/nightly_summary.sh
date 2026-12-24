#!/bin/bash
# /home/dhm/repos/scripts/WorkBenchUnix/nightly_summary.sh
# 2026-07-01 20:00 UTC
# Daily health summary email — tails all backup logs, checks health monitor
# freshness and active alerts, sends via msmtp.
# 2026-07-03 09:00 UTC — added TLDR block
# 2026-07-03 09:30 UTC — switched grep -v to -vE for alternation
# 2026-07-03 11:00 UTC — replaced fragile word-scan STATUS check with per-log success-string check
# 2026-07-05 HH:MM UTC — added 6-hour staleness check for CWHU sync log
# 2026-07-12 UTC — renamed subject "Backup Summary" -> "Health Summary".
#                  Added wbu-health-monitor watchdog: freshness (>15 min = NOT OK),
#                  active alerts by name in TLDR, state file dumped at bottom.
#                  Corrected header path from /srv/immich/scripts/ to actual cron location.
# 2026-07-23 UTC — added system-health section after an unrecoverable rcu_preempt
#                  stall + hard reset: (1) NVMe SMART one-liner, (2) unclean-reboot
#                  post-mortem (auto-dumps the prior boot's rcu/oom/lockup/error
#                  lines, keyed by explicit boot ID to dodge post-crash clock skew),
#                  (3) kernel crash-capture (/sys/fs/pstore) dump. Each contributes
#                  a TLDR line and can flip STATUS to NOT OK. Pairs with the
#                  kernel.panic_on_rcu_stall sysctl (99-wbu-crash-capture.conf).
# 2026-08-03 UTC — added the two daily FleetNAS Immich backups (db 05:00, images
#                  05:20, both well finished by the 06:30 send). Unlike the
#                  Friday-only Mac Mini logs these are daily, so they get the
#                  full treatment: tail + TLDR line, success-string check, and a
#                  24h staleness check that catches a missed night on the very
#                  next email.
# 2026-08-03 UTC — every TLDR log line now carries a relative age "[3d ago]". The
#                  subject gate reports only the single highest-priority failure,
#                  so a stale log was invisible whenever another check won the
#                  gate — which is exactly what happened on the first FleetNAS
#                  email: a 3-day-old db log displayed its cheerful "complete"
#                  last line while the images check owned the subject.
# 2026-09-13 UTC — added the Immich assets & trash block (TLDR line, daily counts TSV,
#                  two subject alerts) after an intentional cleanup expired out of
#                  Immich's trash with no warning. Tidied the body: manual-only export
#                  logs listed only when present, CWHU sync_errors only when it holds
#                  more than docker compose progress, monitor state only non-zero
#                  entries, UPS cut to the fields that change. NO_MAIL=1 prints the
#                  message instead of sending it, for testing.
# 2026-12-24 — a night CWHU skipped because the two machines run different Immich
#                  versions gets its own subject, checked last so a skip that goes on
#                  for days can't hide another fault.

TO="dennyrgood@yahoo.com"
LINES=5
MONITOR_STATE="/tmp/wbu-monitor-state.tmp"
MONITOR_STALE_SECS=900   # 15 minutes; cron runs monitor every 5 min

MACMINI_DB=$(ls -1t /home/dhm/.cache/export-sync/macmini_db_*.log 2>/dev/null | head -1)
MACMINI_IMG=$(ls -1t /home/dhm/.cache/export-sync/macmini_images_*.log 2>/dev/null | head -1)
CWHU_SYNC=$(ls -1t /home/dhm/.cache/cwhu-warm-sync/sync_log_*.txt 2>/dev/null | head -1)
CWHU_ERRORS=$(ls -1t /home/dhm/.cache/cwhu-warm-sync/sync_errors_*.txt 2>/dev/null | head -1)
CWHU_SKIPPED=0
[ -f "$CWHU_SYNC" ] && tail -5 "$CWHU_SYNC" | grep -q "Warm-sync SKIPPED" && CWHU_SKIPPED=1
# FleetNAS logs are per-run and timestamped, so pick the newest of each. The `:-`
# fallback matters: these strings are used as EXPECTED/LABEL array keys below, and
# an empty key would collide between the two and print an empty name in the subject.
FLEETNAS_DB=$(ls -1t /home/dhm/.cache/fleetnas-sync/fleetnas_db_*.log 2>/dev/null | head -1)
FLEETNAS_DB=${FLEETNAS_DB:-/home/dhm/.cache/fleetnas-sync/fleetnas_db_NONE.log}
FLEETNAS_IMG=$(ls -1t /home/dhm/.cache/fleetnas-sync/fleetnas_images_*.log 2>/dev/null | head -1)
FLEETNAS_IMG=${FLEETNAS_IMG:-/home/dhm/.cache/fleetnas-sync/fleetnas_images_NONE.log}
# Integrity checks run weekly/monthly and log per run, so pick the newest of
# each. The `:-` fallback keeps the arrays valid before the first ever run.
SRC_INTEGRITY=$(ls -1t /home/dhm/.cache/immich-integrity/source_integrity_*.log 2>/dev/null | head -1)
SRC_INTEGRITY=${SRC_INTEGRITY:-/home/dhm/.cache/immich-integrity/source_integrity_NONE.log}
AUDIT_NAS=$(ls -1t /home/dhm/.cache/mirror-audit/fleetnas_audit_*.log 2>/dev/null | head -1)
AUDIT_NAS=${AUDIT_NAS:-/home/dhm/.cache/mirror-audit/fleetnas_audit_NONE.log}
AUDIT_MM=$(ls -1t /home/dhm/.cache/mirror-audit/macmini_audit_*.log 2>/dev/null | head -1)
AUDIT_MM=${AUDIT_MM:-/home/dhm/.cache/mirror-audit/macmini_audit_NONE.log}

# docker compose writes its progress ("Container immich_redis Started") to stderr, so a
# healthy warm-sync always leaves a non-empty sync_errors file, and its last line sat in
# the TLDR looking like an error. List the file only when it holds something else.
if [ -n "$CWHU_ERRORS" ] && ! grep -qvE '^[[:space:]]*$|^[[:space:]]*(\[\+\]|Container|Network|Volume|Image)[[:space:]]' "$CWHU_ERRORS"; then
    CWHU_ERRORS=""
fi

LOGS=(
    # "/var/log/immich-backup-c.log"  # 2026-07-22: backup-c drive retired (repeat failures), cron disabled — see WorkBenchUnix/backup_immich.sh comment
    "/var/log/immich-dump-for-cwhu.log"
    "/var/log/immich-restic.log"
    "/var/log/syncthing-offsite.log"
    "$SRC_INTEGRITY"
    "$AUDIT_NAS"
    "$AUDIT_MM"
    "$MACMINI_DB"
    "$MACMINI_IMG"
    "$CWHU_SYNC"
    "$FLEETNAS_DB"
    "$FLEETNAS_IMG"
)
[ -n "$CWHU_ERRORS" ] && LOGS+=("$CWHU_ERRORS")
# The export pipeline is manual-only (see the WBU crontab comments), so its logs exist
# only after a hand run. Listed unconditionally they put five "(file not found)" lines
# in every email.
for LOG in /home/dhm/.cache/immich-export/export_{archive,flat_to_amsterdamdesktop,multi_to_amsterdamdesktop,flat_to_macmini,multi_to_macmini}.log; do
    [ -f "$LOG" ] && LOGS+=("$LOG")
done

BODY=""
for LOG in "${LOGS[@]}"; do
    BODY+="=== $LOG ===\n"
    if [ -f "$LOG" ]; then
        BODY+="$(tail -$LINES $LOG)\n"
    else
        BODY+="(file not found)\n"
    fi
    BODY+="\n"
done

# --- Append health monitor state file to bottom of body ---
# Only non-zero entries: the file is ~40 counters sitting at 0 on a healthy night, and
# a firing or recently-fired alert is exactly the line that got lost among them.
BODY+="=== $MONITOR_STATE (non-zero entries) ===\n"
if [ -f "$MONITOR_STATE" ]; then
    MONITOR_NONZERO=$(grep -vE '=0$' "$MONITOR_STATE")
    BODY+="${MONITOR_NONZERO:-(all zero: nothing firing, streaking, or recently alerted)}\n"
else
    BODY+="(file not found)\n"
fi
BODY+="\n"

# --- Evaluate health monitor freshness ---
# Empty MONITOR_FRESH_LINE means healthy (nothing to add to TLDR beyond the OK line).
MONITOR_FRESH_LINE=""
MONITOR_FRESH_BAD=0
if [ -f "$MONITOR_STATE" ]; then
    MONITOR_AGE=$(( $(date +%s) - $(stat -c %Y "$MONITOR_STATE") ))
    if [ "$MONITOR_AGE" -gt "$MONITOR_STALE_SECS" ]; then
        MONITOR_FRESH_LINE="  wbu-health-monitor: ⚠️ stale (last-run $((MONITOR_AGE / 60))m ago; threshold $((MONITOR_STALE_SECS / 60))m)"
        MONITOR_FRESH_BAD=1
    else
        MONITOR_FRESH_LINE="  wbu-health-monitor: last-run $((MONITOR_AGE / 60))m ago ✓"
    fi
else
    MONITOR_FRESH_LINE="  wbu-health-monitor: ⚠️ state file missing ($MONITOR_STATE)"
    MONITOR_FRESH_BAD=1
fi

# --- Extract active alerts from state file ---
# Any line matching *_ACTIVE=1 means that condition is currently firing.
MONITOR_ACTIVE_LINE=""
MONITOR_ACTIVE_BAD=0
if [ -f "$MONITOR_STATE" ]; then
    ACTIVE_ALERTS=$(grep '_ACTIVE=1$' "$MONITOR_STATE" | sed 's/_ACTIVE=1$//' | paste -sd', ' -)
    if [ -n "$ACTIVE_ALERTS" ]; then
        MONITOR_ACTIVE_LINE="  wbu-health-monitor: ⚠️ active alerts: ${ACTIVE_ALERTS}"
        MONITOR_ACTIVE_BAD=1
    else
        MONITOR_ACTIVE_LINE="  wbu-health-monitor: no active alerts ✓"
    fi
fi

# ============================================================================
# System-health checks (added 2026-07-23). This script runs from root's crontab,
# so `nvme`, /sys/fs/pstore, and full journalctl are all readable here.
# Each block sets: a *_BAD flag (feeds STATUS), a *_TLDR line, and appends detail
# to BODY. None use `set -e`; a failing probe degrades to "(unavailable)".
# ============================================================================

# --- NVMe SMART health (#3) ---
# Text output is parsed (not JSON) because the critical_warning field type varies
# across nvme-cli versions; the human-readable "key : value" layout is stable.
NVME_DEV="/dev/nvme0"
SMART_BAD=0
SMART_TLDR="  nvme-smart: (unavailable)"
SMART_BLOCK="(nvme smart-log unavailable)"
if command -v nvme >/dev/null 2>&1 && [ -e "$NVME_DEV" ]; then
    SMART_TXT=$(nvme smart-log "$NVME_DEV" 2>/dev/null)
    if [ -n "$SMART_TXT" ]; then
        smart_get() { echo "$SMART_TXT" | awk -F: -v k="$1" 'index($0,k)==1 {gsub(/^[ \t]+/,"",$2); print $2; exit}'; }
        cw=$(smart_get "critical_warning")
        pu=$(smart_get "percentage_used")
        asp=$(smart_get "available_spare")
        aspt=$(smart_get "available_spare_threshold")
        me=$(smart_get "media_errors")
        us=$(smart_get "unsafe_shutdowns")
        # Normalize to bare integers for comparison (strip %, hex prefixes, words).
        cwn=$(echo "$cw"  | grep -oE '[0-9]+' | head -1); cwn=${cwn:-0}
        pun=$(echo "$pu"  | grep -oE '[0-9]+' | head -1); pun=${pun:-0}
        aspn=$(echo "$asp" | grep -oE '[0-9]+' | head -1); aspn=${aspn:-100}
        asptn=$(echo "$aspt" | grep -oE '[0-9]+' | head -1); asptn=${asptn:-0}
        men=$(echo "$me"  | grep -oE '[0-9]+' | head -1); men=${men:-0}
        [ "$cwn" -ne 0 ]        && SMART_BAD=1   # any critical warning bit set
        [ "$men" -gt 0 ]        && SMART_BAD=1   # media/data-integrity errors
        [ "$pun" -ge 90 ]       && SMART_BAD=1   # endurance nearly exhausted
        [ "$aspn" -le "$asptn" ] && SMART_BAD=1  # spare blocks at/below threshold
        SMART_TLDR="  nvme-smart: crit_warn=${cwn} used=${pun}% spare=${aspn}% media_err=${men} unsafe_shutdowns=${us}"
        [ "$SMART_BAD" -eq 1 ] && SMART_TLDR="⚠️${SMART_TLDR}" || SMART_TLDR="${SMART_TLDR} ✓"
        SMART_BLOCK="critical_warning:        ${cw}\npercentage_used:         ${pu}\navailable_spare:         ${asp} (threshold ${aspt})\nmedia_errors:            ${me}\nunsafe_shutdowns:        ${us}"
    fi
fi
BODY+="=== NVMe SMART ($NVME_DEV) ===\n${SMART_BLOCK}\n\n"

# --- Kernel crash capture / pstore (#1, reporting half) ---
# With kernel.panic_on_rcu_stall=1 (99-wbu-crash-capture.conf), a stall/panic
# writes a backtrace here that survives the reboot. Anything present == a crash
# was captured and should be reviewed.
PSTORE_DIR="/sys/fs/pstore"
PSTORE_BAD=0
PSTORE_TLDR="  pstore: empty ✓"
PSTORE_BLOCK="(none — no kernel crash captured)"
if [ -d "$PSTORE_DIR" ]; then
    PS_FILES=$(ls -1 "$PSTORE_DIR" 2>/dev/null)
    if [ -n "$PS_FILES" ]; then
        PSTORE_BAD=1
        PS_N=$(echo "$PS_FILES" | grep -c .)
        PSTORE_TLDR="⚠️  pstore: ${PS_N} captured crash record(s) — a kernel panic/oops was recorded"
        PSTORE_BLOCK="Records present:\n${PS_FILES}\n"
        PS_NEWEST=$(ls -1t "$PSTORE_DIR"/dmesg-* 2>/dev/null | head -1)
        if [ -n "$PS_NEWEST" ]; then
            PSTORE_BLOCK+="\n--- ${PS_NEWEST} (tail) ---\n$(tail -40 "$PS_NEWEST" 2>/dev/null)\n"
        fi
        PSTORE_BLOCK+="\nAfter reviewing, clear with:  sudo rm -f ${PSTORE_DIR}/*"
    fi
fi
BODY+="=== Kernel crash capture ($PSTORE_DIR) ===\n${PSTORE_BLOCK}\n\n"

# --- Unclean-reboot post-mortem (#2) ---
# If the PREVIOUS boot ended within the last 24h WITHOUT a clean-shutdown marker,
# dump its kernel crash signatures + last error-priority lines. Keyed by explicit
# boot ID (not `-b -1`) because post-crash clock skew can make the relative offset
# resolve to the wrong boot.
REBOOT_BAD=0
REBOOT_TLDR="  last-reboot: none/clean in last 24h ✓"
REBOOT_BLOCK="(no unclean reboot detected in the last 24h)"
PREV_BOOT_ID=$(journalctl --list-boots --no-pager 2>/dev/null | awk '$1=="-1"{print $2; exit}')
if [ -n "$PREV_BOOT_ID" ]; then
    PREV_LAST_EPOCH=$(journalctl --boot="$PREV_BOOT_ID" --no-pager -n1 -o short-unix 2>/dev/null | awk '{print int($1)}')
    NOW_EPOCH=$(date +%s)
    if [ -n "$PREV_LAST_EPOCH" ] && [ $(( NOW_EPOCH - PREV_LAST_EPOCH )) -lt 86400 ]; then
        PREV_TAIL=$(journalctl --boot="$PREV_BOOT_ID" --no-pager 2>/dev/null | tail -25)
        if ! echo "$PREV_TAIL" | grep -qE "systemd-shutdown|Reached target.*(Shutdown|Reboot|Power-Off|Halt)|Deactivated swap|Unmounted"; then
            REBOOT_BAD=1
            SIGS=$(journalctl --boot="$PREV_BOOT_ID" -k --no-pager 2>/dev/null | grep -iE "rcu.*stall|soft lockup|hung_task|blocked for more than|invoked oom-killer|Out of memory|Kernel panic|I/O error|EXT4-fs error|mce:|Hardware Error" | tail -15)
            ERRS=$(journalctl --boot="$PREV_BOOT_ID" -p err --no-pager 2>/dev/null | tail -15)
            REBOOT_TLDR="⚠️  last-reboot: UNCLEAN shutdown detected (prev boot ended $(date -d @${PREV_LAST_EPOCH} '+%Y-%m-%d %H:%M'))"
            REBOOT_BLOCK="Previous boot ${PREV_BOOT_ID} ended UNCLEANLY at $(date -d @${PREV_LAST_EPOCH} '+%Y-%m-%d %H:%M') (no clean-shutdown marker in its final entries).\n\n"
            REBOOT_BLOCK+="--- kernel crash signatures (rcu/lockup/oom/io/mce) ---\n${SIGS:-(none found)}\n\n"
            REBOOT_BLOCK+="--- last 15 error-priority lines from that boot ---\n${ERRS:-(none)}"
        fi
    fi
fi
BODY+="=== Unclean-reboot post-mortem ===\n${REBOOT_BLOCK}\n\n"

# --- UPS / NUT (added 2026-08-04) ---
# WBU became the NUT server for UPS #2 on 2026-08-04, and WorkBenchUnix,
# ChatWorkhorseUnix, ChatWorkhorse and ImageBeast all take their shutdown signal
# from it. Real-time faults — driver dead, replace-battery — are wbu-health-monitor's
# job and already surface through the active-alerts line above; this block is the
# nightly view instead: what the UPS says right now, and whether we ran on battery
# overnight.
#
# On-battery events are deliberately NOT a real-time alert. A brief flicker would
# page for nothing, and during a genuine outage the box may be shutting down before
# the mail leaves. But "we were on battery at 3am and you slept through it" is worth
# knowing over coffee, so it is counted here.
UPS_BAD=0
UPS_REASON=""
UPS_TLDR="  ups: (unavailable)"
UPS_BLOCK="(upsc returned nothing for ups2@localhost — see wbu-health-monitor alerts)"
UPS_OUT=$(upsc ups2@localhost 2>/dev/null)
if [ -n "$UPS_OUT" ]; then
    U_STATUS=$(printf '%s\n' "$UPS_OUT" | awk -F': ' '$1=="ups.status"{print $2}')
    U_CHARGE=$(printf '%s\n' "$UPS_OUT" | awk -F': ' '$1=="battery.charge"{print $2}')
    U_LOAD=$(printf '%s\n'   "$UPS_OUT" | awk -F': ' '$1=="ups.load"{print $2}')
    # grep -c exits 1 on zero matches; || true keeps that from emptying the variable.
    ONBATT_N=$(journalctl -u nut-monitor --since '24 hours ago' --no-pager 2>/dev/null \
               | grep -c 'running on battery' || true)
    ONBATT_N=${ONBATT_N:-0}
    UPS_TLDR="  ups: ${U_STATUS} charge=${U_CHARGE}% load=${U_LOAD}% on-battery-events-24h=${ONBATT_N}"
    case " $U_STATUS " in
        *" OB "*) UPS_BAD=1; UPS_REASON="UPS on battery";      UPS_TLDR="⚠️${UPS_TLDR} — ON BATTERY NOW" ;;
        *" RB "*) UPS_BAD=1; UPS_REASON="UPS replace battery"; UPS_TLDR="⚠️${UPS_TLDR} — REPLACE BATTERY" ;;
        *)        if [ "$ONBATT_N" -gt 0 ]; then
                      UPS_TLDR="${UPS_TLDR} (ran on battery in the last 24h)"
                  else
                      UPS_TLDR="${UPS_TLDR} ✓"
                  fi ;;
    esac
    # The full upsc dump is ~45 driver/config lines; keep the ones that change.
    UPS_BLOCK=$(printf '%s\n' "$UPS_OUT" | grep -E '^(ups\.status|battery\.charge|battery\.runtime|battery\.voltage|ups\.load|input\.voltage|output\.voltage|ups\.beeper\.status):')
else
    UPS_BAD=1
    UPS_REASON="UPS unreadable"
    UPS_TLDR="⚠️  ups: unreadable (upsc ups2@localhost returned nothing)"
fi
BODY+="=== UPS (ups2@localhost) ===\n${UPS_BLOCK}\n\n"

# --- Immich assets & trash expiry (added 2026-09-13) ---
# Immich empties its trash with a nightly job at 00:00 in the container's timezone,
# permanently deleting anything trashed more than trash.days (default 30) ago, and says
# nothing when it does. On 2026-09-13 a deliberate Aug 13-15 duplicate cleanup started
# expiring -- 1,276 assets gone overnight, 2,275 more due the next two nights -- and the
# only thing that noticed was FleetNAS's --max-delete guard.
#
# Subject-line alerts, both at more than IMMICH_ALERT_N assets:
#   1. permanent deletions in the last 24h the trash purge does NOT explain: a
#      force-delete that skipped the trash, or anything outside Immich's normal flow.
#      "Explained" = what yesterday's row saw due at the midnight in between, so the
#      first night after install has no baseline and skips it. Never acknowledged away.
#   2. a purge due within 3 days -- the heads-up while one-click restore still works.
#      Suppressed while ACK_UNTIL in CLEANUP_ACK_FILE covers today; TLDR still shows it.
IMMICH_TZ="Europe/Amsterdam"   # immich_server's TZ; the purge runs at its midnight
IMMICH_ALERT_N=50
IMMICH_COUNTS="/home/dhm/.cache/immich-counts/counts.tsv"
CLEANUP_ACK_FILE="/home/dhm/.config/immich-cleanup-ack"
IMMICH_BAD=0;      IMMICH_REASON=""
PURGE_WARN_BAD=0;  PURGE_WARN_REASON=""
IMMICH_TLDR="⚠️  immich assets: unavailable (query to immich_postgres failed)"
IMMICH_BLOCK="(query to immich_postgres failed)"
IMMICH_ROW=$(docker exec -i immich_postgres psql -U postgres -d immich -tA -F' ' 2>/dev/null <<SQL
WITH cfg AS (
  SELECT coalesce((SELECT (value::jsonb->'trash'->>'days')::int FROM system_metadata WHERE key='system-config'), 30) AS days),
t AS (
  SELECT (date_trunc('day', (a."deletedAt" + make_interval(days => cfg.days)) AT TIME ZONE '$IMMICH_TZ') + interval '1 day')::date AS purge_on
  FROM asset a CROSS JOIN cfg WHERE a.status = 'trashed'),
today AS (SELECT (now() AT TIME ZONE '$IMMICH_TZ')::date AS d)
SELECT (SELECT count(*) FROM asset WHERE status = 'active'),
       (SELECT count(*) FROM asset WHERE status = 'trashed'),
       (SELECT days FROM cfg),
       coalesce((SELECT min(purge_on)::text FROM t), '-'),
       (SELECT count(*) FROM t WHERE purge_on = (SELECT min(purge_on) FROM t)),
       (SELECT count(*) FROM t, today WHERE purge_on <= today.d + 1),
       (SELECT count(*) FROM t, today WHERE purge_on <= today.d + 3),
       (SELECT count(*) FROM asset_audit WHERE "deletedAt" > now() - interval '24 hours');
SQL
)
if [ -n "$IMMICH_ROW" ]; then
    read -r I_ACTIVE I_TRASHED I_DAYS I_NEXT_ON I_NEXT_N I_DUE1 I_DUE3 I_HARD24 <<< "$IMMICH_ROW"
    I_TODAY=$(TZ="$IMMICH_TZ" date +%F)
    I_YESTERDAY=$(TZ="$IMMICH_TZ" date -d yesterday +%F)
    I_PREV=$(awk -v d="$I_YESTERDAY" '$1==d' "$IMMICH_COUNTS" 2>/dev/null | tail -1)

    D_ACTIVE=""; D_TRASHED=""; I_UNEXPLAINED=""
    if [ -n "$I_PREV" ]; then
        read -r _ P_ACTIVE P_TRASHED P_DUE1 _ <<< "$I_PREV"
        D_ACTIVE=$(( I_ACTIVE - P_ACTIVE ));    [ "$D_ACTIVE" -ge 0 ] && D_ACTIVE="+$D_ACTIVE"
        D_TRASHED=$(( I_TRASHED - P_TRASHED )); [ "$D_TRASHED" -ge 0 ] && D_TRASHED="+$D_TRASHED"
        I_UNEXPLAINED=$(( I_HARD24 - P_DUE1 )); [ "$I_UNEXPLAINED" -lt 0 ] && I_UNEXPLAINED=0
    fi

    IMMICH_TLDR="  immich assets: active ${I_ACTIVE}${D_ACTIVE:+ (${D_ACTIVE})}, trash ${I_TRASHED}${D_TRASHED:+ (${D_TRASHED})}"
    if [ "$I_TRASHED" -gt 0 ]; then
        # Day arithmetic in UTC: a 23h spring-forward day would otherwise round to 0.
        I_DAYS_TO=$(( ( $(TZ=UTC date -d "$I_NEXT_ON" +%s) - $(TZ=UTC date -d "$I_TODAY" +%s) ) / 86400 ))
        case "$I_DAYS_TO" in
            0|1) I_WHEN="tonight" ;;
            *)   I_WHEN="in ${I_DAYS_TO}d" ;;
        esac
        IMMICH_TLDR+=", next purge ${I_WHEN}: ${I_NEXT_N}"
    fi
    if [ -z "$I_UNEXPLAINED" ]; then
        IMMICH_TLDR+=", deleted 24h: ${I_HARD24} (no baseline yet)"
    elif [ "$I_UNEXPLAINED" -gt 0 ]; then
        IMMICH_TLDR+=", deleted 24h: ${I_HARD24} (${I_UNEXPLAINED} NOT by trash purge)"
    elif [ "$I_HARD24" -gt 0 ]; then
        IMMICH_TLDR+=", deleted 24h: ${I_HARD24} (all by trash purge)"
    else
        IMMICH_TLDR+=", deleted 24h: 0"
    fi

    if [ -n "$I_UNEXPLAINED" ] && [ "$I_UNEXPLAINED" -gt "$IMMICH_ALERT_N" ]; then
        IMMICH_BAD=1
        IMMICH_REASON="${I_UNEXPLAINED} Immich assets permanently deleted outside the trash purge"
    fi
    I_ACK_UNTIL=$(grep -oP '^ACK_UNTIL=\K[0-9]{8}' "$CLEANUP_ACK_FILE" 2>/dev/null)
    if [ "$I_DUE3" -gt "$IMMICH_ALERT_N" ]; then
        if [ -n "$I_ACK_UNTIL" ] && [ "$(date +%Y%m%d)" -le "$I_ACK_UNTIL" ]; then
            IMMICH_TLDR+=" [cleanup acknowledged until ${I_ACK_UNTIL}]"
        else
            PURGE_WARN_BAD=1
            PURGE_WARN_REASON="${I_DUE3} trashed Immich assets purge within 3 days"
        fi
    fi
    if [ "$IMMICH_BAD" -eq 1 ] || [ "$PURGE_WARN_BAD" -eq 1 ]; then
        IMMICH_TLDR="⚠️${IMMICH_TLDR}"
    else
        IMMICH_TLDR+=" ✓"
    fi

    # One row per day; a rerun replaces that day's row instead of adding another.
    mkdir -p "$(dirname "$IMMICH_COUNTS")"
    {
        if [ -f "$IMMICH_COUNTS" ]; then
            awk -v d="$I_TODAY" '$1!=d' "$IMMICH_COUNTS"
        else
            printf '# date\tactive\ttrashed\tdue_next_midnight\thard_deleted_24h\n'
        fi
        printf '%s\t%s\t%s\t%s\t%s\n' "$I_TODAY" "$I_ACTIVE" "$I_TRASHED" "$I_DUE1" "$I_HARD24"
    } > "$IMMICH_COUNTS.tmp" && mv "$IMMICH_COUNTS.tmp" "$IMMICH_COUNTS"

    IMMICH_BLOCK="active=${I_ACTIVE}  trashed=${I_TRASHED}  trash.days=${I_DAYS}\n"
    IMMICH_BLOCK+="next purge: ${I_NEXT_ON} (${I_NEXT_N} assets)  due by tonight: ${I_DUE1}  due within 3d: ${I_DUE3}\n"
    IMMICH_BLOCK+="permanently deleted in last 24h: ${I_HARD24}  not explained by the purge: ${I_UNEXPLAINED:-n/a (no row for ${I_YESTERDAY})}\n\n"
    IMMICH_BLOCK+="$(tail -8 "$IMMICH_COUNTS")"
fi
BODY+="=== Immich assets & trash ===\n${IMMICH_BLOCK}\n\n"

# --- Build TLDR (age + last line of each log, plus monitor watchdog lines) ---
# Age is shown because the last line alone can't be read for staleness: a log that
# ends in "... complete ===" looks green at a glance whether it ran an hour ago or
# last Tuesday. The STATUS gate below only ever surfaces ONE failure in the subject,
# so without an age here a stale log stays invisible whenever some other check wins
# that gate. No threshold judgement is applied per line — the logs have genuinely
# different expected cadences (daily, Friday-only, manual-only), so the age is
# reported plainly and the reader judges it.
fmt_age() {
    local secs=$1
    if   [ "$secs" -lt 3600 ];   then echo "$((secs / 60))m"
    elif [ "$secs" -lt 172800 ]; then echo "$((secs / 3600))h"   # keep hours up to 48h: "25h" says more than "1d"
    else echo "$((secs / 86400))d"
    fi
}

# --- Purpose-built TLDR lines for the two backup layers (2026-08-25) --------
# The generic loop below prints "<filename>: [age] <last line>", which is fine
# for a dozen mirror jobs but buries the two facts that now matter most: is the
# local repo verified, and is the off-site copy keeping up. These get named
# lines with a pass/fail glyph like the hardware checks above, and are skipped
# in the generic loop so they are not printed twice.
#
# On failure the line carries the REASON, not just a cross: both scripts log it
# as "PROBLEM:" or "FAILED:" on their way out, so the email says what broke
# without needing the full body below.
RESTIC_LOG="/var/log/immich-restic.log"
OFFSITE_LOG="/var/log/syncthing-offsite.log"

build_backup_tldr() {
    local log="$1" label="$2" marker="$3" detail_re="$4"
    local age detail reason
    if [ ! -f "$log" ]; then
        echo "  ${label}: never run (no $log)"
        return
    fi
    age=$(fmt_age $(( $(date +%s) - $(stat -c %Y "$log") )))
    if tail -5 "$log" | grep -q "$marker"; then
        detail=$(tail -5 "$log" | grep -oP "$detail_re" | tail -1)
        echo "  ${label}: [${age} ago] ${detail:-verified} ✓"
    else
        reason=$(tail -8 "$log" | grep -oP '(?<=PROBLEM: ).*|(?<=FAILED: ).*' | tail -1)
        echo "  ${label}: ⚠️ [${age} ago] ${reason:-did not complete}"
    fi
}

# The off-site line needs three states, not two. A tick means "a complete
# off-site copy exists"; an hourglass means "healthy, but not there yet". They
# are different facts and collapsing them into one tick overstates the
# protection actually in place -- at 4% seeded there is no off-site backup at
# all. The hourglass deliberately does NOT set OK=0: nothing is broken, so the
# subject line stays reserved for things that need acting on.
build_offsite_tldr() {
    local log="$OFFSITE_LOG" label="off-site (s3g)"
    local age line state detail reason
    if [ ! -f "$log" ]; then
        echo "  ${label}: never run (no $log)"
        return
    fi
    age=$(fmt_age $(( $(date +%s) - $(stat -c %Y "$log") )))
    line=$(tail -5 "$log" | grep -F "SYNCTHING OFFSITE OK" | tail -1)
    if [ -z "$line" ]; then
        reason=$(tail -8 "$log" | grep -oP '(?<=PROBLEM: ).*|(?<=FAILED: ).*' | tail -1)
        echo "  ${label}: ⚠️ [${age} ago] ${reason:-did not complete}"
        return
    fi
    state=$(printf '%s' "$line" | grep -oP '(?<=OK \[)[a-z]+(?=\])')
    detail=$(printf '%s' "$line" | grep -oP '(?<=\().*(?=\))')
    case "$state" in
        current)  echo "  ${label}: [${age} ago] ${detail} ✓" ;;
        seeding)  echo "  ${label}: ⏳ [${age} ago] ${detail}" ;;
        catchup)  echo "  ${label}: ⏳ [${age} ago] ${detail}" ;;
        # Older log lines predate the [state] token; report plainly rather
        # than guessing at a glyph.
        *)        echo "  ${label}: [${age} ago] ${detail:-ok}" ;;
    esac
}

# The two monthly content audits. Their success marker is "MIRROR AUDIT OK", but
# on a mismatch the last line is the diffs path and there is no PROBLEM:/FAILED:
# line for build_backup_tldr to pick up -- the finding is the "RESULT:" line,
# ~25 lines up. Before this the generic loop printed that diffs path with no
# glyph, so on 2026-09-16 the subject said "Mac Mini content audit did not
# complete" while its TLDR line looked perfectly normal.
build_audit_tldr() {
    local log="$1" label="$2"
    local age detail reason
    if [ ! -f "$log" ]; then
        echo "  ${label}: never run (no $(basename "$log"))"
        return
    fi
    age=$(fmt_age $(( $(date +%s) - $(stat -c %Y "$log") )))
    detail=$(tail -5 "$log" | grep -oP '(?<=MIRROR AUDIT OK \().*(?=\))' | tail -1)
    if [ -n "$detail" ]; then
        echo "  ${label}: [${age} ago] ${detail} ✓"
    else
        reason=$(grep -oP '(?<=FAILED: ).*|(?<=RESULT: ).*' "$log" | tail -1)
        echo "  ${label}: ⚠️ [${age} ago] ${reason:-did not complete}"
    fi
}

RESTIC_TLDR=$(build_backup_tldr "$RESTIC_LOG" "restic backup" \
    "RESTIC BACKUP VERIFIED OK" 'snapshots retained.*')
OFFSITE_TLDR=$(build_offsite_tldr)

TLDR="============================= TLDR ===============================\n"
TLDR+="${REBOOT_TLDR}\n"
TLDR+="${PSTORE_TLDR}\n"
TLDR+="${SMART_TLDR}\n"
TLDR+="${UPS_TLDR}\n"
TLDR+="${RESTIC_TLDR}\n"
TLDR+="${OFFSITE_TLDR}\n"
TLDR+="${IMMICH_TLDR}\n"
TLDR+="$(build_audit_tldr "$AUDIT_NAS" "FleetNAS content audit")\n"
TLDR+="$(build_audit_tldr "$AUDIT_MM" "Mac Mini content audit")\n"
NOW_TLDR=$(date +%s)
for LOG in "${LOGS[@]}"; do
    # Already reported above with a purpose-built line.
    case "$LOG" in "$RESTIC_LOG"|"$OFFSITE_LOG"|"$AUDIT_NAS"|"$AUDIT_MM") continue ;; esac
    if [ -f "$LOG" ]; then
        AGE=$(fmt_age $(( NOW_TLDR - $(stat -c %Y "$LOG") )))
        TLDR+="  $(basename "$LOG"): [${AGE} ago] $(tail -1 "$LOG")\n"
    else
        TLDR+="  $(basename "$LOG"): (file not found)\n"
    fi
done
TLDR+="${MONITOR_FRESH_LINE}\n"
TLDR+="${MONITOR_ACTIVE_LINE}\n"
TLDR+="===================================================================\n\n"
BODY="${TLDR}${BODY}"

# --- Determine OK / NOT OK ---
# OK is the gate (1 = still healthy, checks below only fire while it's 1, so the
# highest-priority failure keeps the subject). REASON is the human phrase shown
# in the subject — deliberately NOT a raw filename. Emoji conveys pass/fail, so
# the subject reads: "<emoji> WorkBenchUnix nightly <date> — <REASON>".
OK=1
REASON="all healthy"

# --- Top-priority signals (2026-07-23): a real hardware/kernel fault — captured
# kernel crash, unclean reboot, or an NVMe SMART warning — outranks every softer
# warning (stale sync, backup-log strings, monitor freshness) for the SUBJECT
# line. Those are the headlines. Everything still appears in the TLDR/body
# regardless of what wins the subject. ---
if [ "$PSTORE_BAD" -eq 1 ]; then
    OK=0; REASON="kernel crash captured"
elif [ "$REBOOT_BAD" -eq 1 ]; then
    OK=0; REASON="unclean reboot in last 24h"
elif [ "$SMART_BAD" -eq 1 ]; then
    OK=0; REASON="NVMe SMART warning"
elif [ "$UPS_BAD" -eq 1 ]; then
    # Below the hardware/kernel headlines but above the log-string checks: an
    # unreadable UPS means this box and three others have no shutdown signal at all,
    # which outranks a stale backup log.
    OK=0; REASON="$UPS_REASON"
fi

# Permanent deletions the trash purge doesn't explain. A data-loss signal, so it sits
# right under the hardware headlines and is never acknowledged away.
if [ "$OK" -eq 1 ] && [ "$IMMICH_BAD" -eq 1 ]; then
    OK=0; REASON="$IMMICH_REASON"
fi

# Check each log for its expected success string rather than scanning for bad words.
# sync_errors_*.txt is intentionally excluded — docker compose noise, no success string.
# Mac Mini logs are intentionally excluded — Friday-only, expected to be stale other days.
# Guarded on OK so it can't clobber a higher-priority fault above. LABEL maps each
# log to a human name so the subject never shows a raw timestamped filename.
declare -A EXPECTED=(
    # ["/var/log/immich-backup-c.log"]="Backup to /mnt/backup-c finished."  # 2026-07-22: backup-c drive retired (repeat failures), cron disabled
    ["/var/log/immich-dump-for-cwhu.log"]="Dump for CWHU complete."
    # Emitted only after backup AND forget AND check all succeed -- see
    # backup_immich_to_restic.sh. A finished-the-script banner would not do:
    # a corrupted blob or a failed integrity check must not read as success.
    ["/var/log/immich-restic.log"]="RESTIC BACKUP VERIFIED OK"
    # The restic marker above proves the LOCAL repo is good and says nothing
    # about the off-site copy. This one covers replication to s3g: daemon up,
    # s3g seen within 24h, no folder errors, and -- if data is still
    # outstanding -- actually moving. Deliberately NOT "100% synced": that
    # would fail nightly for days during a seed and train you to ignore it.
    ["/var/log/syncthing-offsite.log"]="SYNCTHING OFFSITE OK"
    # Content-integrity checks. These compare against an INDEPENDENT record —
    # Immich's ingest checksum, and WBU's actual bytes — rather than against
    # size and mtime, which is what let a corrupted file sit on FleetNAS
    # unnoticed from June to 2026-08-28.
    ["$SRC_INTEGRITY"]="IMMICH SOURCE INTEGRITY OK"
    ["$AUDIT_NAS"]="MIRROR AUDIT OK"
    ["$AUDIT_MM"]="MIRROR AUDIT OK"
    ["$CWHU_SYNC"]="Warm-sync complete."
    ["$FLEETNAS_DB"]="Postgres dump sync to FleetNAS complete"
    # Deliberately NOT the trailing "=== Live image sync ... complete ===" banner:
    # that line prints even when the post-sync verification found drift, so it says
    # only "the script reached the end", not "the backup is good". The 0-differences
    # line is the real success signal. It sits 2 lines above the banner — inside the
    # tail -5 window the checker uses.
    ["$FLEETNAS_IMG"]="FleetNAS matches WBU exactly"
)
declare -A LABEL=(
    ["/var/log/immich-dump-for-cwhu.log"]="CWHU DB dump"
    ["/var/log/immich-restic.log"]="restic repo backup"
    ["/var/log/syncthing-offsite.log"]="off-site replication"
    ["$SRC_INTEGRITY"]="source integrity"
    ["$AUDIT_NAS"]="FleetNAS content audit"
    ["$AUDIT_MM"]="Mac Mini content audit"
    ["$CWHU_SYNC"]="CWHU warm-sync"
    ["$FLEETNAS_DB"]="FleetNAS DB backup"
    ["$FLEETNAS_IMG"]="FleetNAS image backup"
)
# A skipped CWHU night is not a failed one; it gets its own subject at the very end.
[ "$CWHU_SKIPPED" -eq 1 ] && unset "EXPECTED[$CWHU_SYNC]"
if [ "$OK" -eq 1 ]; then
    for LOG in "${!EXPECTED[@]}"; do
        if [ ! -f "$LOG" ]; then
            OK=0; REASON="${LABEL[$LOG]:-$(basename "$LOG")} log missing"
            break
        fi
        if ! tail -5 "$LOG" | grep -q "${EXPECTED[$LOG]}"; then
            OK=0; REASON="${LABEL[$LOG]:-$(basename "$LOG")} did not complete"
            break
        fi
    done
fi

# --- Staleness check for CWHU sync log (lives on remote machine, can go stale) ---
# Also guarded so a fresh fault outranks a stale-sync warning in the subject.
#
# 2026-08-29: raised 6h -> 24h. The warm-sync runs once a day at 04:00 and this
# email goes at 06:30, so a healthy log is ~2.5h old -- but at 6h the check only
# passed when the summary ran at its scheduled time. Every manual run after
# about 10:00 reported "CWHU warm-sync stale" for a sync that had completed
# normally that morning, which is how a real fault gets lost in familiar noise.
#
# 24h matches the FleetNAS pair below and gives the same property: one missed
# night puts the log at ~26h and is caught by the very next email.
if [ "$OK" -eq 1 ] && [ -f "$CWHU_SYNC" ]; then
    FILE_AGE=$(( $(date +%s) - $(stat -c %Y "$CWHU_SYNC") ))
    if [ "$FILE_AGE" -gt 86400 ]; then  # 24 hours
        OK=0; REASON="CWHU warm-sync stale ($((FILE_AGE / 3600))h)"
    fi
fi

# --- Staleness check for the daily FleetNAS backups ---
# A success string alone can't tell "ran fine this morning" from "ran fine last
# Tuesday and the cron has been dead since" — the newest log still ends in success
# either way. 24h is the exact right threshold here: both jobs run ~05:00-05:20 and
# this email goes at 06:30, so a healthy log is ~1-1.5h old, and one missed night
# puts it at ~25h — caught on the very next email with margin to spare.
if [ "$OK" -eq 1 ]; then
    for LOG in "$FLEETNAS_DB" "$FLEETNAS_IMG" "/var/log/immich-restic.log" "/var/log/syncthing-offsite.log"; do
        [ -f "$LOG" ] || continue   # missing case already handled by the EXPECTED loop
        FILE_AGE=$(( $(date +%s) - $(stat -c %Y "$LOG") ))
        if [ "$FILE_AGE" -gt 86400 ]; then
            OK=0; REASON="${LABEL[$LOG]:-$(basename "$LOG")} stale ($((FILE_AGE / 3600))h)"
            break
        fi
    done
fi

# --- Staleness for the weekly/monthly integrity checks ---
# Deliberately NOT in the 24h loop above: those run daily, these do not, and a
# weekly log is legitimately six days old. But a check that quietly stops
# running is exactly as dangerous as one that fails, so each gets a threshold
# matched to its own cadence with a generous margin for a missed run.
if [ "$OK" -eq 1 ]; then
    declare -A INTEGRITY_MAX=(
        ["$SRC_INTEGRITY"]=1209600     # weekly  -> 14d
        ["$AUDIT_NAS"]=4838400         # monthly -> 56d
        ["$AUDIT_MM"]=4838400          # monthly -> 56d
    )
    for LOG in "${!INTEGRITY_MAX[@]}"; do
        [ -f "$LOG" ] || continue      # never run yet; the EXPECTED loop reports it
        FILE_AGE=$(( $(date +%s) - $(stat -c %Y "$LOG") ))
        if [ "$FILE_AGE" -gt "${INTEGRITY_MAX[$LOG]}" ]; then
            OK=0; REASON="${LABEL[$LOG]:-$(basename "$LOG")} stale ($((FILE_AGE / 86400))d)"
            break
        fi
    done
fi

# --- Upcoming trash purge (heads-up) ---
# Below every backup and staleness check: nothing is broken yet, but a purge is the
# last point at which a restore from Immich's trash is one click.
if [ "$OK" -eq 1 ] && [ "$PURGE_WARN_BAD" -eq 1 ]; then
    OK=0; REASON="$PURGE_WARN_REASON"
fi

# --- Health monitor watchdog contributes to STATUS ---
# Only override if still OK; don't clobber a more specific existing failure.
if [ "$OK" -eq 1 ]; then
    if [ "$MONITOR_FRESH_BAD" -eq 1 ]; then
        OK=0; REASON="health monitor stale/missing"
    elif [ "$MONITOR_ACTIVE_BAD" -eq 1 ]; then
        OK=0; REASON="active health alerts"
    fi
fi

if [ "$OK" -eq 1 ] && [ "$CWHU_SKIPPED" -eq 1 ]; then
    OK=0; REASON="CWHU copy skipped, Immich versions differ"
fi

if [ "$OK" -eq 1 ]; then EMOJI="✅"; else EMOJI="⚠️"; fi
SUBJECT="${EMOJI} WorkBenchUnix nightly $(date '+%Y-%m-%d') — ${REASON}"

{
    echo "To: $TO"
    echo "Subject: $SUBJECT"
    # 2026-08-31 UTC — Cc self, nightly-summary only — see DennissMacBookAir's version
    # for the full rationale (feeds a separate daily digest script).
    echo "Cc: dennis.mathes@icloud.com"
    echo ""
    echo -e "$BODY"
} | if [ -n "$NO_MAIL" ]; then cat; else msmtp --account=icloud "$TO" dennis.mathes@icloud.com; fi
