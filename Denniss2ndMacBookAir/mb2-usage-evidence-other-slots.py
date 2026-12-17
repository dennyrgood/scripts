#!/usr/bin/env python3
"""mb2-usage-evidence-other-slots.py — companion to mb2-usage-evidence-report.py: use of mb2 OUTSIDE
Thursday–Sunday evenings (all daytimes 05:00–18:00, and Mon–Wed evenings), cross-checked with the tracker.

It runs the main report's data-collection code (same sources, same physical/remote rules) with a different
time-slot mapping, so the two reports can never disagree about what a record means.
Same arguments as the main report. Writes <root>/reports/other-slots-<today>.md/.csv/.docx.
"""
import csv, datetime as dt, io, os, shutil, subprocess
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
src = open(os.path.join(HERE, "mb2-usage-evidence-report.py")).read()
COLLECT = src[:src.index("# ---------- assemble")]
HELPERS = (src[src.index("def table("):src.index("loc_of = lambda")] +
           src[src.index("def polish_docx"):src.index('base = f"{ROOT}/reports/report-')])
assert "EVENING_OVERRIDE" in COLLECT, "main report no longer accepts a slot override"

ns = {"__name__": "collect"}
def slot(t):
    """(date, 'day'|'eve') for any time after the clone; evenings run 18:00–04:59 and belong to the start date."""
    if t < ns["CLONE"]: return None
    if 5 <= t.hour < 18: d, part = t.date(), "day"
    else: d, part = (t.date() if t.hour >= 18 else t.date() - dt.timedelta(days=1)), "eve"
    return (d, part) if ns["START"] <= d <= ns["END"] else None
ns["EVENING_OVERRIDE"] = slot
exec(compile(COLLECT, "mb2-usage-evidence-report.py", "exec"), ns)
exec(compile(HELPERS, "mb2-usage-evidence-report.py", "exec"), ns)
E, HID, TRACK, CLONE, START, END, ROOT = (ns[k] for k in ("E", "HID", "TRACK", "CLONE", "START", "END", "ROOT"))
JUMP_FIRST, pm_first, table, polish_docx = ns["JUMP_FIRST"], ns["pm_first"], ns["table"], ns["polish_docx"]
YES, USED_NR, USED_RNR, NO, USED = (ns[k] for k in ("YES", "USED_NR", "USED_RNR", "NO", "USED"))

KIND = {"day": "daytime", "eve": "evening"}
rows, d = [], max(START, CLONE.date())
while d <= END:
    for part in ("day", "eve"):
        # skip a slot that hasn't ended yet (daytime ends 18:00, evening 05:00 next day)
        if dt.datetime.combine(d, dt.time(18)) + (dt.timedelta(hours=11) if part == "eve" else dt.timedelta()) > dt.datetime.now(): continue
        m, h = E.get((d, part), {}), sorted(HID.get((d, part), []))
        standard = part == "eve" and d.weekday() in (3, 4, 5, 6)
        active = (m.get("screen_min", 0) >= 5 or m.get("app_min", 0) >= 5 or m.get("ff_keys", 0) > 0
                  or m.get("ff_scroll_s", 0) > 0 or m.get("other_browser", 0) > 0)
        remote_log_kept = bool(JUMP_FIRST) and d >= JUMP_FIRST.date()
        phys = YES if h else (USED_NR if remote_log_kept else USED_RNR) if active and not m.get("remote", 0) else NO
        loc = TRACK.get(d, "")
        ev = []
        if h: ev.append(f"keyboard/trackpad {h[0]:%H:%M}–{h[-1]:%H:%M}")
        if m.get("screen_min", 0) >= 5: ev.append(f"screen {round(m['screen_min'])} min")
        if m.get("app_min", 0) >= 5: ev.append(f"apps {round(m['app_min'])} min")
        if m.get("ff_keys"): ev.append(f"{int(m['ff_keys']):,} keys")
        if m.get("ff_scroll_s"): ev.append(f"scroll {round(m['ff_scroll_s'])} s")
        if m.get("other_browser"): ev.append(f"{int(m['other_browser'])} browser visits")
        if m.get("remote"): ev.append("REMOTE SESSION")
        rows.append({"date": d.isoformat(), "day": d.strftime("%a"), "slot": KIND[part],
                     "group": ("Thu–Sun" if d.weekday() in (3, 4, 5, 6) else "Mon–Wed") + " " + KIND[part],
                     "standard": standard, "tracker": loc, "physically_used": phys,
                     "evidence": " · ".join(ev), "remote": int(m.get("remote", 0)),
                     "ff_keys": int(m.get("ff_keys", 0)), "ff_scroll_s": round(m.get("ff_scroll_s", 0)),
                     "other_browser": int(m.get("other_browser", 0)), "screen_min": round(m.get("screen_min", 0)),
                     "app_min": round(m.get("app_min", 0)), "hid_records": len(h)})
    d += dt.timedelta(days=1)

os.makedirs(f"{ROOT}/reports", exist_ok=True)
base = f"{ROOT}/reports/other-slots-{dt.date.today().isoformat()}"
with open(base + ".csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)

loc_of = lambda r: r["tracker"].split(":")[0] or "(no entry)"
used = lambda r: r["physically_used"] in USED
md = io.StringIO()
md.write("# mb2 — use outside Thursday–Sunday evenings\n\n")
md.write(f"Companion to the evening report. All daytimes (05:00–18:00) and Monday–Wednesday evenings (18:00–05:00), "
         f"{max(START, CLONE.date()):%d %b %Y} to {END:%d %b %Y}. Generated {dt.datetime.now():%d %b %Y %H:%M} "
         f"on {os.uname().nodename}. Same sources and rules as the evening report.\n\n")

md.write("## Summary\n\n")
md.write("Share of time slots with use of mb2 (any of the three Yes/Used labels), by where the tracker places you that day. "
         "Thursday–Sunday evenings are included for comparison.\n\n")
groups = ["Thu–Sun evening", "Thu–Sun daytime", "Mon–Wed evening", "Mon–Wed daytime"]
cnt = defaultdict(lambda: [0, 0, 0])  # keyboard recorded, other use, total
for r in rows:
    c = cnt[(r["group"], loc_of(r))]; c[2] += 1
    if r["physically_used"] == YES: c[0] += 1
    elif used(r): c[1] += 1
def cell(c):
    if not c[2]: return "—"
    s = f"{c[0] + c[1]} of {c[2]} ({round(100 * (c[0] + c[1]) / c[2])}%)"
    return s + (f", {c[0]} with keyboard/mouse recorded" if c[0] else "")
locs = [l for l in ("S103a", "W67b", "Away", "(no entry)") if any(cnt[(g, l)][2] for g in groups)]
md.write(table(["Time slot"] + [f"Tracker: {l}" for l in locs], [[g] + [cell(cnt[(g, l)]) for l in locs] for g in groups]))

md.write("## How to read this\n\n")
md.write("- The labels mean the same as in the evening report and say what mb2's records show, not an estimate: "
         f"*{YES}* = mb2's power log recorded its own keyboard/trackpad/mouse; *{USED_NR}* = active use (browser typing or "
         "scrolling, screen, apps) while the remote-connection log was kept and shows none; "
         f"*{USED_RNR}* = active use before remote connections were logged.\n")
if JUMP_FIRST:
    md.write(f"- Remote-control sessions are only logged from {JUMP_FIRST:%d %b %Y}. A remote session also produces browser "
             "typing on mb2, which is why the earlier use is labelled *remote not ruled out*. The list of days the tracker "
             "places you elsewhere shows this happening, almost all of it before that date.\n")
if pm_first:
    md.write(f"- The keyboard/mouse record has only been preserved since {pm_first:%d %b %Y}.\n")
md.write("\n")

def lst(title, sel, cols):
    body = [r for r in rows if not r["standard"] and used(r) and sel(r)]
    md.write(f"## {title} ({len(body)})\n\n")
    if body:
        md.write(table(cols, [[f"{r['day']} {r['date']}", r["slot"]] + ([r["tracker"]] if "Tracker" in cols else [])
                              + [r["physically_used"], r["evidence"]]
                              for r in body]))
    else: md.write("None.\n\n")
lst("Use on days the tracker places you at S103a", lambda r: loc_of(r) == "S103a",
    ["Date", "Slot", "Physically used", "Evidence"])
lst("Use on days the tracker places you elsewhere", lambda r: loc_of(r) != "S103a",
    ["Date", "Slot", "Tracker", "Physically used", "Evidence"])
md.write("Full per-slot numbers (including slots with no use) are in the accompanying CSV.\n")

open(base + ".md", "w").write(md.getvalue())
docx_ok = False
pandoc = shutil.which("pandoc") or "/opt/homebrew/bin/pandoc"
if os.path.exists(pandoc):
    r = subprocess.run([pandoc, base + ".md", "-f", "gfm", "-o", base + ".docx"], capture_output=True, text=True)
    docx_ok = r.returncode == 0
    if docx_ok: polish_docx(base + ".docx")
    else: print("pandoc failed:", r.stderr)
print(md.getvalue())
print(f"Saved: {base}.md, .csv" + (", .docx" if docx_ok else ""))
shutil.rmtree(ns["TMP"], ignore_errors=True)
