#!/usr/bin/env python3
"""mb2-usage-evidence-6months.py — companion to mb2-usage-evidence-report.py: every day of the last 6 months
(rolling, ending with the last evening that has ended), with the evening and daytime label for each day and
summary percentages by where the tracker places you.

Created 2027-01-02. It runs the main report's data-collection code (same sources, same physical/remote rules)
with an all-slots mapping, like mb2-usage-evidence-other-slots.py, so the reports can never disagree.
Same arguments as the main report. Writes <root>/reports/last-6-months-<today>.md/.csv/.docx.
"""
import calendar, csv, datetime as dt, io, os, shutil, subprocess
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
E, HID, TRACK, CLONE, ROOT = (ns[k] for k in ("E", "HID", "TRACK", "CLONE", "ROOT"))
JUMP_FIRST, pm_first, table, polish_docx = ns["JUMP_FIRST"], ns["pm_first"], ns["table"], ns["polish_docx"]
YES, USED_NR, USED_RNR, NO, NA, USED = (ns[k] for k in ("YES", "USED_NR", "USED_RNR", "NO", "NA", "USED"))

# Window: the 6 months up to and including the last evening that has ended (05:00 this morning).
LAST = min(ns["END"], (dt.datetime.now() - dt.timedelta(hours=5)).date() - dt.timedelta(days=1))
y, m = LAST.year, LAST.month - 6
if m < 1: y, m = y - 1, m + 12
FIRST = dt.date(y, m, min(LAST.day, calendar.monthrange(y, m)[1])) + dt.timedelta(days=1)

def label(d, part):
    """Same rule as the other reports: keyboard record, else active use without a remote session, else no."""
    if d < CLONE.date(): return NA, {}, []
    m, h = E.get((d, part), {}), sorted(HID.get((d, part), []))
    active = (m.get("screen_min", 0) >= 5 or m.get("app_min", 0) >= 5 or m.get("ff_keys", 0) > 0
              or m.get("ff_scroll_s", 0) > 0 or m.get("other_browser", 0) > 0)
    if h: return YES, m, h
    if active and not m.get("remote", 0):
        return (USED_NR if JUMP_FIRST and d >= JUMP_FIRST.date() else USED_RNR), m, h
    return NO, m, h

def evidence(m, h):
    ev = []
    if h: ev.append(f"keyboard/mouse {h[0]:%H:%M}–{h[-1]:%H:%M}")
    if m.get("screen_min", 0) >= 5: ev.append(f"screen {round(m['screen_min'])} min")
    if m.get("app_min", 0) >= 5: ev.append(f"apps {round(m['app_min'])} min")
    if m.get("ff_keys"): ev.append(f"{int(m['ff_keys']):,} keys")
    if m.get("ff_scroll_s"):
        s = round(m["ff_scroll_s"]); ev.append(f"scroll {round(s / 60)} min" if s >= 60 else f"scroll {s} s")
    if m.get("other_browser"): ev.append(f"{int(m['other_browser'])} browser visits")
    if m.get("git"): ev.append(f"git {int(m['git'])}")
    if m.get("claude"): ev.append(f"Claude {int(m['claude'])}")
    if m.get("remote"): ev.append("REMOTE SESSION")
    return " · ".join(ev)

rows, d = [], FIRST
while d <= LAST:
    eve, me, he = label(d, "eve")
    day, md_, hd = label(d, "day")
    rows.append({"date": d.isoformat(), "day": d.strftime("%a"), "thu_sun": d.weekday() in (3, 4, 5, 6),
                 "tracker": TRACK.get(d, ""), "evening": eve, "evening_evidence": evidence(me, he),
                 "daytime": day, "daytime_evidence": evidence(md_, hd),
                 "evening_keyboard_records": len(he), "daytime_keyboard_records": len(hd),
                 "evening_remote": int(me.get("remote", 0)), "daytime_remote": int(md_.get("remote", 0))})
    d += dt.timedelta(days=1)

os.makedirs(f"{ROOT}/reports", exist_ok=True)
base = f"{ROOT}/reports/last-6-months-{dt.date.today().isoformat()}"
with open(base + ".csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)

loc_of = lambda r: r["tracker"].split(":")[0] or "(no entry)"
pct = lambda n, t: f"{round(100 * n / t)}%" if t else "—"
LOCS = [l for l in ("S103a", "W67b", "Away", "(no entry)") if any(loc_of(r) == l for r in rows)]

md = io.StringIO()
md.write("# mb2 — the last 6 months, day by day\n\n")
md.write(f"Every day from {FIRST:%d %b %Y} to {LAST:%d %b %Y} ({len(rows)} days), with what mb2's records show for the "
         f"evening (18:00–05:00) and the daytime (05:00–18:00). Generated {dt.datetime.now():%d %b %Y %H:%M} on "
         f"{os.uname().nodename}. Same sources and rules as the evening report. The window moves forward every day.\n\n")

# --- headline: Thu–Sun evenings at S103a
md.write("## Summary\n\n")
core = [r for r in rows if r["thu_sun"] and loc_of(r) == "S103a"]
if core:
    n_used = sum(r["evening"] in USED for r in core); n_yes = sum(r["evening"] == YES for r in core)
    md.write(f"Thursday–Sunday evenings the tracker places you at S103a: **{len(core)}**. mb2 was used on "
             f"**{n_used} ({pct(n_used, len(core))})**; on **{n_yes} ({pct(n_yes, len(core))})** its own keyboard, "
             "trackpad or mouse was recorded.\n\n")
    md.write(table(["Label", "Evenings", "Share"],
                   [[x, sum(r["evening"] == x for r in core), pct(sum(r["evening"] == x for r in core), len(core))]
                    for x in (YES, USED_NR, USED_RNR, NO, NA) if any(r["evening"] == x for r in core)]))

# --- use by slot and location
md.write("Share of time slots with use of mb2 (any of the three Yes/Used labels), by where the tracker places you:\n\n")
groups = [("Thu–Sun evenings", lambda r: r["thu_sun"], "evening"),
          ("Mon–Wed evenings", lambda r: not r["thu_sun"], "evening"),
          ("Daytimes, all days", lambda r: True, "daytime")]
def cell(sel, key, loc):
    rs = [r for r in rows if sel(r) and loc_of(r) == loc]
    if not rs: return "—"
    u = sum(r[key] in USED for r in rs); k = sum(r[key] == YES for r in rs)
    return f"{u} of {len(rs)} ({pct(u, len(rs))})" + (f", {k} with keyboard/mouse" if k else "")
md.write(table(["Time slot"] + [f"Tracker: {l}" for l in LOCS],
               [[g] + [cell(sel, key, l) for l in LOCS] for g, sel, key in groups]))
md.write(table(["Days in the window"] + LOCS, [["Days"] + [sum(loc_of(r) == l for r in rows) for l in LOCS]]))

# --- labels, statement
md.write("## What the labels mean\n\n")
md.write("Each label says what mb2's own records show for that time slot; none of them is an estimate.\n\n")
md.write(f"- **{YES}** — mb2's power log recorded its own keyboard, trackpad or mouse being used. This record names the "
         "input device, so it distinguishes hands on the machine from remote control"
         + (f"; it has been preserved daily since {pm_first:%d %b %Y}.\n" if pm_first else ".\n"))
md.write(f"- **{USED_NR}** — active use (browser typing or scrolling, screen on, apps in use) while the log of incoming "
         "remote-control connections was kept, and it shows no remote session.\n")
md.write(f"- **{USED_RNR}** — active use before remote-control connections were logged"
         + (f" ({JUMP_FIRST:%d %b %Y})" if JUMP_FIRST else "") + ".\n")
md.write(f"- **{NO}** — no activity, only git/Claude activity (which could be remote), or a remote session.\n\n")
md.write("## Statement by the user\n\n")
md.write("*Not derived from the records:* I am the only person who uses this computer and the only person with physical "
         "access to the space where it is kept. Any use of it recorded here was by me.\n\n")

# --- every day
md.write("## Every day\n\n")
md.write("Thursday–Sunday dates are in bold.\n\n")
md.write(table(["Date", "Tracker", "Evening", "Evening evidence", "Daytime"],
               [[(f"**{r['day']} {r['date']}**" if r["thu_sun"] else f"{r['day']} {r['date']}"), r["tracker"] or "—",
                 r["evening"], r["evening_evidence"] or "—", r["daytime"]] for r in rows]))
md.write("Daytime evidence and the full numbers are in the accompanying CSV.\n")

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
