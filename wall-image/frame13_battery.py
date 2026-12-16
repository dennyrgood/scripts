#!/usr/bin/env python3
"""The photo frame's battery level, from the readings wall_server.py keeps in
~/spectra6-frame/battery.log (one per board check-in). Mailed daily by
launchagents/com.dennis.wall-frame13-battery.plist; --status feeds the FleetDev
health monitor and nightly summary."""
import os
import statistics
import subprocess
import sys
import time
from email.message import EmailMessage


LOG = os.path.expanduser("~/spectra6-frame/battery.log")
WARN_PCT = 15
WARN_ONLY = False  # True: no daily mail, only when at or below WARN_PCT
# resting single-cell LiPo, volts to percent left (typical curve, not measured on this cell)
CURVE = [(3300, 0), (3600, 5), (3690, 10), (3730, 20), (3770, 30), (3800, 40),
         (3840, 50), (3870, 60), (3950, 70), (4020, 80), (4110, 90), (4200, 100)]


def percent(mv):
    if mv <= CURVE[0][0]:
        return 0
    for (v0, p0), (v1, p1) in zip(CURVE, CURVE[1:]):
        if mv <= v1:
            return round(p0 + (p1 - p0) * (mv - v0) / (v1 - v0))
    return 100


def readings():
    return readings_from(LOG)


def readings_from(path):
    out = []
    try:
        with open(path) as f:
            for line in f:
                try:
                    day, clock, mv = line.split()
                    t = time.mktime(time.strptime(f"{day} {clock}", "%Y-%m-%d %H:%M:%S"))
                    out.append((t, int(mv)))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def level(day):
    """(mV, percent). Single readings jump by 0.1 V or more, so take the middle
    of the latest few."""
    mv = int(statistics.median(day[-8:]))
    return mv, percent(mv)


def message(rows, now):
    """(subject, body), or None when there is nothing to send."""
    date = time.strftime("%Y-%m-%d", time.localtime(now))
    day = [mv for t, mv in rows if now - t <= 86400]
    if not day:
        last = time.strftime("%a %d %b %H:%M", time.localtime(rows[-1][0])) if rows else "never"
        return (f"⚠️ Photo frame {date} — no check-in for 24 hours",
                f"The frame has not checked in since: {last}.\n"
                "The battery may be flat, or Wi-Fi or the wall server is down.\n")
    mv, pct = level(day)
    low = pct <= WARN_PCT
    if WARN_ONLY and not low:
        return None
    # same shapes as the fleet nightly summaries
    subject = (f"⚠️ Photo frame {date} — battery about {pct}%, charge it" if low
               else f"✅ Photo frame {date} -- battery about {pct}%")
    lines = [f"About {pct}% ({mv / 1000:.2f} V). The percentage is an estimate from voltage."]
    before = [v for t, v in rows if 86400 < now - t <= 2 * 86400]
    if before:
        old = int(statistics.median(before[-8:]))
        lines.append(f"A day earlier: about {percent(old)}% ({old / 1000:.2f} V).")
    lines.append(f"Check-ins in the last 24 hours: {len(day)}.")
    return subject, "\n".join(lines) + "\n"


def status(rows, now):
    """"percent mV seconds-since-check-in", for the FleetDev health monitor and
    nightly summary; empty before the first reading."""
    if not rows:
        return ""
    mv, pct = level([v for _, v in rows])
    return f"{pct} {mv} {int(now - rows[-1][0])}"


def main():
    from frame13_outpaint import MAIL_CC, MAIL_TO, MSMTP  # needs Pillow; the web page doesn't
    if "--status" in sys.argv:
        print(status(readings(), time.time()))
        return
    made = message(readings(), time.time())
    if made is None:
        return
    msg = EmailMessage()
    msg["From"] = msg["To"] = MAIL_TO
    msg["Cc"] = MAIL_CC
    msg["Subject"], body = made
    msg.set_content(body)
    if "--print" in sys.argv:
        print(msg["Subject"], body, sep="\n")
        return
    subprocess.run([MSMTP, "--account=icloud", MAIL_TO, MAIL_CC], input=bytes(msg),
                   check=True, timeout=180)
    print(f"{time.strftime('%F %T')} sent: {msg['Subject']}", flush=True)


if __name__ == "__main__":
    main()
