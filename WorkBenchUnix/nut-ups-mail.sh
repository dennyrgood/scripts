#!/bin/bash
# UPS power-event mailer for WorkBenchUnix — installed to /etc/nut/ups-mail
# Created: 2026-11-09 UTC
#
# Called by /etc/nut/upssched-cmd as:  sudo -n /etc/nut/ups-mail <event>
#
# Why a separate root helper: upssched-cmd runs as user `nut`, but /etc/msmtprc
# is 600 root (it holds the SMTP password — see RUNBOOK_msmtp-credential-rotation.md).
# The sudoers rule (nut-ups-mail.sudoers) lets `nut` run exactly this file and
# nothing else. The event name is checked against a fixed list and the message is
# built here, so `nut` can't pass arbitrary mail content through.
#
# Installed on WBU and (since 2026-12-15) CWHU. upssched-cmd skips the mail if this
# file is absent, so the shared upssched-cmd stays safe on any box without it.
#
# Events: onbatt / shutdown / online (from upssched-cmd, via sudo as `nut`),
#         teardown (from clean.ubuntu.shutdown, as root, just before poweroff),
#         test (installer check).
# `teardown` is the "it actually went down cleanly" mail: it is sent AFTER the Compose
# stacks are stopped and filesystems synced, with the teardown log as the body.

EVENT="${1:-}"
TO="dennyrgood@yahoo.com"
HOST="$(hostname)"
# UPS to report on: whatever this box's upsmon watches (WBU: ups2@localhost; CWHU:
# ups2@192.168.178.242). Falls back to the WBU value if upsmon.conf is unreadable.
UPS="$(awk '$1=="MONITOR" {print $2; exit}' /etc/nut/upsmon.conf 2>/dev/null)"
UPS="${UPS:-ups2@localhost}"

case "$EVENT" in
    onbatt)   SUBJECT="UPS ON BATTERY — shutdown timer started" ;;
    shutdown) SUBJECT="UPS SHUTTING DOWN — on-battery timer expired" ;;
    online)   SUBJECT="UPS power restored — shutdown cancelled" ;;
    teardown)
        # Only root (clean.ubuntu.shutdown) reaches this with a note: sudo strips the
        # environment, so `nut` cannot inject text through UPS_MAIL_NOTE.
        NOTE="${UPS_MAIL_NOTE:-}"
        case "$NOTE" in
            *WARNING*|*ABORTED*) SUBJECT="SHUTDOWN COMPLETE WITH WARNINGS — ${UPS_MAIL_ACTION:-poweroff} issued" ;;
            *)                   SUBJECT="SHUTDOWN COMPLETE, clean — ${UPS_MAIL_ACTION:-poweroff} issued" ;;
        esac ;;
    test)     SUBJECT="UPS mail TEST — no power event (installer check)" ;;
    *) logger -t ups-mail "Refusing unknown event '$EVENT'"; exit 2 ;;
esac

# Timer length read from the live config rather than hardcoded (see the comment
# on onbatt-shutdown in nut-upssched-cmd.sh for what a hardcoded figure cost).
TIMER="$(awk '$1=="AT" && $2=="ONBATT" && $4=="START-TIMER" {print $6}' /etc/nut/upssched.conf 2>/dev/null)"

{
    echo "To: $TO"
    echo "Subject: [${HOST}] ${SUBJECT} -- $(date '+%Y-%m-%d %H:%M')"
    echo ""
    echo "Event: $EVENT"
    [ -n "$TIMER" ] && echo "On-battery shutdown timer: ${TIMER}s ($((TIMER / 60)) min)"
    echo ""
    upsc "$UPS" 2>/dev/null | grep -E '^(ups\.status|battery\.charge|battery\.runtime|input\.voltage|ups\.load):' \
        || echo "(upsc $UPS unreadable)"
    echo ""
    if [ "$EVENT" = "teardown" ] && [ -n "${UPS_MAIL_NOTE:-}" ]; then
        echo "Teardown log (clean.ubuntu.shutdown):"
        printf '%s\n' "${UPS_MAIL_NOTE:0:3000}"
        echo ""
    fi
    echo "Log: journalctl -t upssched-cmd -t ups-mail -t nut-monitor"
} | msmtp --account=icloud "$TO"
rc=$?

logger -t ups-mail "Sent '$EVENT' mail to $TO (msmtp exit $rc)"
exit $rc
