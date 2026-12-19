#!/usr/bin/env python3
"""mb2-usage-evidence-report.py — one row per Thu/Fri/Sat/Sun evening, combining every
record of use of this Mac: live sources plus everything mb2-usage-evidence-snapshot.sh has saved.

An "evening" is 18:00 to 04:59 the next morning, filed under the date it started.

Columns (strongest evidence first):
  hid_local     physical input on THIS machine's keyboard/trackpad/USB receiver/BT HID (power log)
                -> first-last time and number of input records
  remote        incoming remote-control activity (JumpConnect in power log, or Jump access.log)
  unlocks       screen unlocks triggered by local user activity (unified log extracts)
  screen_min    display backlit minutes (Screen Time knowledgeC)
  app_min       foreground app minutes (Screen Time knowledgeC)
  other_browser local (non-synced) Safari/Edge/Chrome visits on this Mac
  ff_keys / ff_scroll_s   key presses / scrolling seconds typed into Firefox on this Mac (not synced)
  git, claude   git reflog entries / Claude Code prompts made on this Mac
  grade         A = physical input recorded; B = screen/app use or Firefox typing on this Mac;
                C = only git/Claude activity (local or remote); - = nothing

Usage: mb2-usage-evidence-report.py [--from YYYY-MM-DD] [--to YYYY-MM-DD] [--root DIR]
Writes <root>/reports/report-<today>.md and .csv, prints the markdown.
"""
import argparse, csv, datetime as dt, glob, gzip, io, json, os, re, shutil, sqlite3, subprocess, tempfile
from collections import defaultdict

HOME = os.path.expanduser("~")
ap = argparse.ArgumentParser()
ap.add_argument("--from", dest="start", default="2026-01-01")
ap.add_argument("--to", dest="end", default=dt.date.today().isoformat())
ap.add_argument("--clone", default="2026-01-28 22:10",
                help="when mb2 was cloned from mb (first ByHost plist for mb2's hardware UUID). Records before this "
                     "were copied from mb and are NOT evidence of mb2 use")
ap.add_argument("--root", default=f"{HOME}/Documents/usage-evidence")
ap.add_argument("--tracker", default=None,
                help="BRP tracker .xlsx (Data sheet: A=date, C=S103a, D=W67b, E=Away, F=Notes). Default: the most recently "
                     "modified BRP_Hoofdverblijf_Tracker*.xlsx in the Spuistraat folder, ignoring names with 'old' or 'copy'")
a = ap.parse_args()
TRACKER_DIR = (f"{HOME}/Library/CloudStorage/OneDrive-Personal/DropBoxReplacement/MathesDropBox/"
               "0PrintDelete/DHM Specific/Spuistraat")
if not a.tracker:
    _c = [f for f in glob.glob(f"{TRACKER_DIR}/BRP_Hoofdverblijf_Tracker*.xlsx")
          if not re.search(r"\bold\b|\bcopy\b", os.path.basename(f), re.I) and not os.path.basename(f).startswith("~$")]
    a.tracker = max(_c, key=os.path.getmtime) if _c else f"{TRACKER_DIR}/BRP_Hoofdverblijf_Tracker.xlsx"
START, END = dt.date.fromisoformat(a.start), dt.date.fromisoformat(a.end)
ROOT = a.root
TMP = tempfile.mkdtemp()

CLONE = dt.datetime.strptime(a.clone, "%Y-%m-%d %H:%M")
def evening(t):
    """Map a local datetime to the evening (date) it belongs to, or None if daytime / not Thu-Sun / pre-clone."""
    if t < CLONE:
        return None
    if 5 <= t.hour < 18:
        return None
    d = t.date() if t.hour >= 18 else t.date() - dt.timedelta(days=1)
    if d.weekday() not in (3, 4, 5, 6) or not (START <= d <= END):
        return None
    return d
YES, USED_NR, USED_RNR = "Yes – keyboard/mouse recorded", "Used – no remote session", "Used – remote not ruled out"
NO, NA = "No physical use recorded", "n/a – before mb2"
LABELS, USED = [YES, USED_NR, USED_RNR, NO, NA], (YES, USED_NR, USED_RNR)
# mb2-usage-evidence-other-slots.py runs the collection code below with its own time-slot mapping
evening = globals().get("EVENING_OVERRIDE", evening)

E = defaultdict(lambda: defaultdict(float))   # evening -> metric -> value
HID = defaultdict(list)                        # evening -> [times of local HID records]
sources_seen = defaultdict(set)

# ---------- power log: live pmset text, saved pmset texts, saved .asl ----------
def classify(name, proc):
    s = f"{name} {proc}"
    if re.search(r"JumpConnect|Jump Desktop|screensharing|ARDAgent", s): return "remote"
    if "nxevent" in s: return "synthetic"
    if re.search(r"AppleHIDKeyboardEventDriver|AppleMultitouchDevice|product:Apple Internal|Wireless Receiver|"
                 r"AppleUserHIDEventService|Bluetooth LE HID|kIOHIDSystemActivityTickle", s): return "local"
    return None

pm_events = set()  # (datetime, kind)
line_re = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) [+-]\d{4} Assertions\s+PID \d+\((\w+)\) (Created|TurnedOn|Summary|TimedOut|Released) UserIsActive\s+\"([^\"]*)")
def scan_pmset_text(text):
    for ln in text.splitlines():
        m = line_re.match(ln)
        if m:
            k = classify(m.group(4), m.group(2))
            if k: pm_events.add((dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"), k))
try:
    scan_pmset_text(subprocess.run(["pmset", "-g", "log"], capture_output=True, text=True).stdout)
    sources_seen["power log"].add("live")
except Exception: pass
for f in glob.glob(f"{ROOT}/*/pmset-log.txt*"):
    with (gzip.open(f, "rt", errors="replace") if f.endswith(".gz") else open(f, errors="replace")) as fh:
        scan_pmset_text(fh.read())
    sources_seen["power log"].add("snapshots")

def asl_fields(rec):
    out, depth, cur = {}, 0, ""
    for ch in rec:
        if ch == "[":
            depth += 1
            if depth == 1: cur = ""; continue
        elif ch == "]":
            depth -= 1
            if depth == 0:
                k, _, v = cur.partition(" "); out[k] = v; continue
        if depth >= 1: cur += ch
    return out
# Parsed events per archived .asl are cached (the archive files never change; parsing a cloudd-flooded day takes minutes)
CACHE = f"{ROOT}/rolling/.parsed-cache"; os.makedirs(CACHE, exist_ok=True)
for f in sorted(glob.glob(f"{ROOT}/rolling/powermanagement/*.asl") + glob.glob(f"{ROOT}/rolling/powermanagement/*.asl.gz")):
    cf = f"{CACHE}/{os.path.basename(f)}.v1.json"
    if os.path.exists(cf) and os.path.getmtime(cf) >= os.path.getmtime(f):
        for t, k in json.load(open(cf)): pm_events.add((dt.datetime.fromtimestamp(t), k))
        sources_seen["power log"].add(".asl archive"); continue
    src_f = f
    if f.endswith(".gz"):  # stored compressed; syslog needs a plain file
        with gzip.open(f) as src, open(f"{TMP}/p.asl", "wb") as dst: shutil.copyfileobj(src, dst)
        src_f = f"{TMP}/p.asl"
    found = []
    p = subprocess.Popen(["syslog", "-f", src_f, "-F", "raw"], stdout=subprocess.PIPE, text=True, errors="replace")
    for rec in p.stdout:
        if "UserIsActive" not in rec: continue
        x = asl_fields(rec.rstrip("\n"))
        if x.get("AssertType") != "UserIsActive" or x.get("Action") not in ("Created", "TurnedOn", "Summary", "TimedOut", "Released"): continue
        k = classify(x.get("AssertName", ""), x.get("ProcessName", ""))
        if k and x.get("Time", "").isdigit(): found.append((int(x["Time"]), k))
    if p.wait() == 0:
        json.dump(found, open(cf, "w"))
    for t, k in found: pm_events.add((dt.datetime.fromtimestamp(t), k))
    sources_seen["power log"].add(".asl archive")
# Unified-log copy of the same powerd events: fills days whose power log was lost (macOS update 2026-12-19).
# Events the power log already has (same kind within 2 s) are skipped so they aren't counted twice.
ul_re = re.compile(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\S* .*? Process (.+?)\.\d+ (Created|TurnedOn|Summary|TimedOut|Released) UserIsActive "([^"]*)')
ul_events = set()
for f in glob.glob(f"{ROOT}/*/powerd-activity-*.txt.gz") + glob.glob(f"{ROOT}/rolling/unifiedlog/powerd-activity-*.txt.gz"):
    with gzip.open(f, "rt", errors="replace") as fh:
        for ln in fh:
            m = ul_re.match(ln)
            k = classify(m.group(4), m.group(2)) if m else None
            if k: ul_events.add((dt.datetime.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"), k))
    sources_seen["power log"].add("unified log")
pm_events |= {(t, k) for t, k in ul_events
              if not any((t + dt.timedelta(seconds=s), k) in pm_events for s in range(-2, 3))}
pm_first = min((t for t, _ in pm_events), default=None)
for t, k in pm_events:
    d = evening(t)
    if not d: continue
    if k == "local": HID[d].append(t)
    elif k == "remote": E[d]["remote"] += 1

# ---------- Jump Desktop incoming sessions ----------
jump_lines = set()
for f in glob.glob(f"{ROOT}/*/jump-access.log") + ["/Library/Logs/Jump Desktop/access.log"]:
    try: jump_lines.update(open(f, errors="replace").read().splitlines())
    except OSError: pass
jump_first = None
for ln in jump_lines:
    m = re.match(r"(\d\d/\d\d/\d\d \d\d:\d\d:\d\d)\s+Incomming Connection Established", ln)
    if m:
        t = dt.datetime.strptime(m.group(1), "%m/%d/%y %H:%M:%S")
        jump_first = min(jump_first or t, t)
        d = evening(t)
        if d: E[d]["remote"] += 1
for ln in jump_lines:
    m = re.match(r"(\d\d/\d\d/\d\d \d\d:\d\d:\d\d)", ln)
    if m:
        t = dt.datetime.strptime(m.group(1), "%m/%d/%y %H:%M:%S"); jump_first = min(jump_first or t, t)

JUMP_FIRST = jump_first

# ---------- unlocks from saved unified-log extracts ----------
unlocks = set()
for f in glob.glob(f"{ROOT}/*/unifiedlog-unlock-auth-*.txt.gz"):
    with gzip.open(f, "rt", errors="replace") as fh:
        for ln in fh:
            if "start an unlock with 'active user'" in ln:
                unlocks.add(dt.datetime.strptime(ln[:19], "%Y-%m-%d %H:%M:%S"))
for t in unlocks:
    d = evening(t)
    if d: E[d]["unlocks"] += 1

# ---------- Screen Time knowledgeC: live + every saved copy, de-duplicated ----------
kc_rows = set()
def read_kc(path):
    try:
        c = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        for r in c.execute("select ZSTREAMNAME, ZVALUEINTEGER, ZSTARTDATE, ZENDDATE from ZOBJECT "
                           "where ZSTREAMNAME in ('/app/usage','/display/isBacklit')"):
            kc_rows.add(r)
        c.close()
    except sqlite3.Error: pass
live_kc = f"{HOME}/Library/Application Support/Knowledge/knowledgeC.db"
try:  # needs Full Disk Access; without it, fall back to the saved copies below
    shutil.copy(live_kc, f"{TMP}/kc.db")
    for ext in ("-wal", "-shm"):
        if os.path.exists(live_kc + ext): shutil.copy(live_kc + ext, f"{TMP}/kc.db{ext}")
    read_kc(f"{TMP}/kc.db")
except OSError: pass
for i, f in enumerate(glob.glob(f"{ROOT}/*/knowledgeC.db*")):
    p = f"{TMP}/kc{i}.db"
    with (gzip.open(f) if f.endswith(".gz") else open(f, "rb")) as src, open(p, "wb") as dst: shutil.copyfileobj(src, dst)
    read_kc(p)
MAC_EPOCH = 978307200
kc_first = None
for stream, val, s, e in kc_rows:
    if s is None or e is None: continue
    t = dt.datetime.fromtimestamp(s + MAC_EPOCH)
    kc_first = min(kc_first or t, t)
    d = evening(t)
    if not d: continue
    mins = (e - s) / 60
    if stream == "/display/isBacklit" and val == 1: E[d]["screen_min"] += mins
    elif stream == "/app/usage": E[d]["app_min"] += mins

# ---------- Firefox local interactions (not synced): live + saved CSVs ----------
ff = {}
for P in glob.glob(f"{HOME}/Library/Application Support/Firefox/Profiles/*/places.sqlite"):
    p = f"{TMP}/ff.sqlite"; shutil.copy(P, p)
    if os.path.exists(P + "-wal"): shutil.copy(P + "-wal", p + "-wal")
    c = sqlite3.connect(p)
    for cr, kp, sc in c.execute("select created_at, key_presses, scrolling_time from moz_places_metadata"):
        ff[cr] = (kp or 0, (sc or 0) / 1000)
    c.close()
# Fixed column list, not DictReader: the 2026-12-19 12:00 snapshot has no header line (macOS 27.3 sqlite3 change)
FF_COLS = ["started_local", "updated_local", "view_s", "typing_s", "key_presses", "scrolling_s", "scrolling_distance", "url"]
for f in glob.glob(f"{ROOT}/*/firefox-*-interactions.csv.gz"):
    with gzip.open(f, "rt") as fh:
        for row in csv.reader(fh):
            if row == FF_COLS: continue
            r = dict(zip(FF_COLS, row))
            t = dt.datetime.strptime(r["started_local"], "%Y-%m-%d %H:%M:%S")
            key = int(t.timestamp() * 1000)
            if not any(abs(key - k) < 1000 for k in (key,) if k in ff):
                ff.setdefault(key, (int(r["key_presses"] or 0), float(r["scrolling_s"] or 0)))
for cr, (kp, sc) in ff.items():
    d = evening(dt.datetime.fromtimestamp(cr / 1000))
    if d:
        E[d]["ff_keys"] += kp; E[d]["ff_scroll_s"] += sc; E[d]["ff_pages"] += 1

# ---------- other browsers: LOCAL visits only (Safari origin=0; Chromium rows absent from visit_source) ----------
def browser_visits(src, query, conv):
    if not os.path.exists(src): return
    p = f"{TMP}/b.db"
    try:
        shutil.copy(src, p)
        if os.path.exists(src + "-wal"): shutil.copy(src + "-wal", p + "-wal")
        c = sqlite3.connect(p)
        for (v,) in c.execute(query):
            d = evening(conv(v))
            if d: E[d]["other_browser"] += 1
        c.close()
    except (OSError, sqlite3.Error): pass
    for ext in ("", "-wal"):
        if os.path.exists(p + ext): os.remove(p + ext)
browser_visits(f"{HOME}/Library/Safari/History.db", "select visit_time from history_visits where origin=0",
               lambda v: dt.datetime.fromtimestamp(v + MAC_EPOCH))
for H in glob.glob(f"{HOME}/Library/Application Support/Microsoft Edge/*/History") + \
         glob.glob(f"{HOME}/Library/Application Support/Google/Chrome/*/History"):
    browser_visits(H, "select visit_time from visits where id not in (select id from visit_source)",
                   lambda v: dt.datetime.fromtimestamp(v / 1e6 - 11644473600))

# ---------- git reflogs + Claude prompts ----------
seen = set()
for g in glob.glob(f"{HOME}/repos/*/.git/logs/HEAD") + glob.glob(f"{HOME}/repos/*/.git/logs/refs/heads/*"):
    for m in re.finditer(r"> (\d{10}) ", open(g, errors="replace").read()):
        ts = int(m.group(1))
        if (g.split("/.git")[0], ts) in seen: continue
        seen.add((g.split("/.git")[0], ts))
        d = evening(dt.datetime.fromtimestamp(ts))
        if d: E[d]["git"] += 1
ch = f"{HOME}/.claude/history.jsonl"
if os.path.exists(ch):
    for ln in open(ch, errors="replace"):
        try: ts = json.loads(ln).get("timestamp")
        except ValueError: continue
        if ts:
            d = evening(dt.datetime.fromtimestamp(ts / 1000))
            if d: E[d]["claude"] += 1

# ---------- BRP tracker: where the user was each day (stdlib xlsx read, no openpyxl) ----------
def read_tracker(path):
    import zipfile, xml.etree.ElementTree as ET
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}
    z = zipfile.ZipFile(path)
    ss = [''.join(t.text or '' for t in si.iter('{%s}t' % ns["m"]))
          for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns)] if "xl/sharedStrings.xml" in z.namelist() else []
    wb = ET.fromstring(z.read("xl/workbook.xml"))
    rmap = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
    sheet = next(sh for sh in wb.find("m:sheets", ns) if sh.get("name") == "Data")
    tgt = rmap[sheet.get("{%s}id" % ns["r"])].lstrip("/"); tgt = tgt if tgt.startswith("xl/") else "xl/" + tgt
    out = {}
    for row in ET.fromstring(z.read(tgt)).find("m:sheetData", ns):
        cells = {}
        for c in row:
            v = c.find("m:v", ns)
            if v is None: continue
            cells[re.sub(r"\d", "", c.get("r"))] = ss[int(v.text)] if c.get("t") == "s" else v.text
        if not cells.get("A", "").isdigit(): continue
        day = dt.date(1899, 12, 30) + dt.timedelta(days=int(cells["A"]))
        if cells.get("C") == "1": out[day] = "S103a"
        elif cells.get("D") == "1": out[day] = "W67b"
        elif cells.get("E") == "1": out[day] = "Away" + (":" + cells["F"] if cells.get("F") else "")
    return out
# The tracker lives in OneDrive and may be mid-save (Excel/OneDrive) at the moment we read it: retry, and fail the run
# rather than silently produce a report without tracker data (the snapshot logs that as an error -> health alert).
import time
for _try in range(6):
    try:
        TRACK = read_tracker(a.tracker); break
    except Exception as ex:
        _err = ex; time.sleep(20)
else:
    raise SystemExit(f"tracker not read after retries: {a.tracker}: {_err}")

# ---------- assemble ----------
rows, d = [], START
# An evening is only reported once it is over (05:00 next morning): the noon run must not list tonight as "no use".
END = min(END, (dt.datetime.now() - dt.timedelta(hours=5)).date() - dt.timedelta(days=1))
while d <= END:
    if d.weekday() in (3, 4, 5, 6):
        m, h = E.get(d, {}), sorted(HID.get(d, []))
        hid = f"{h[0]:%H:%M}–{h[-1]:%H:%M} ({len(h)})" if h else ""
        if h: grade = "A"
        elif m.get("screen_min", 0) >= 5 or m.get("app_min", 0) >= 5 or m.get("ff_keys", 0) > 0 or m.get("ff_scroll_s", 0) > 0 or m.get("other_browser", 0) > 0: grade = "B"
        elif m.get("git", 0) or m.get("claude", 0): grade = "C"
        else: grade = "-"
        loc = TRACK.get(d, "")
        if d < CLONE.date():
            grade, check = "n/a", "pre-mb2 (records are mb's, copied in clone)"
        elif loc == "S103a": check = "ok" if grade in ("A", "B") else "GAP" if grade == "-" else "weak"
        elif loc: check = "ok" if grade == "-" else "ACTIVE-WHILE-" + loc.split(":")[0].upper()
        else: check = ""
        # Physically used: factual labels (what the records show, not a judgement)
        if grade == "n/a": phys, basis = NA, "Before mb2 existed (cloned from mb)"
        elif h: phys, basis = YES, "Keyboard/trackpad/mouse use logged on mb2"
        elif grade == "B" and not m.get("remote", 0):
            phys = USED_RNR if not JUMP_FIRST or d < JUMP_FIRST.date() else USED_NR
            basis = ("Screen/app use on mb2" if m.get("screen_min", 0) >= 5 or m.get("app_min", 0) >= 5
                     else "Browser typing/scrolling on mb2")
        elif grade == "B": phys, basis = NO, "Remote session logged; no physical-input record"
        elif grade == "C": phys, basis = NO, "Git/Claude activity only (could be remote)"
        else: phys, basis = NO, "No activity recorded"
        rows.append({"evening": d.isoformat(), "day": d.strftime("%a"), "tracker": loc, "physically_used": phys, "basis": basis, "check": check, "grade": grade, "hid_local": hid,
                     "remote": int(m.get("remote", 0)), "unlocks": int(m.get("unlocks", 0)),
                     "screen_min": round(m.get("screen_min", 0)), "app_min": round(m.get("app_min", 0)),
                     "ff_keys": int(m.get("ff_keys", 0)), "ff_scroll_s": round(m.get("ff_scroll_s", 0)), "other_browser": int(m.get("other_browser", 0)),
                     "git": int(m.get("git", 0)), "claude": int(m.get("claude", 0))})
    d += dt.timedelta(days=1)

os.makedirs(f"{ROOT}/reports", exist_ok=True)
stamp = dt.date.today().isoformat()
with open(f"{ROOT}/reports/report-{stamp}.csv", "w", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=list(rows[0].keys())); w.writeheader(); w.writerows(rows)

def evidence(r):
    """Compact human-readable evidence summary for one evening (full numbers are in the CSV)."""
    parts = []
    if r["hid_local"]: parts.append("keyboard/mouse " + r["hid_local"].split(" (")[0])
    if r["screen_min"]: parts.append(f"screen {r['screen_min']} min")
    if r["app_min"]: parts.append(f"apps {r['app_min']} min")
    if r["ff_keys"]: parts.append(f"{r['ff_keys']:,} keys")
    if r["ff_scroll_s"]: parts.append(f"scroll {round(r['ff_scroll_s']/60)} min" if r["ff_scroll_s"] >= 60 else f"scroll {r['ff_scroll_s']} s")
    if r["other_browser"]: parts.append(f"{r['other_browser']} browser visits")
    if r["git"]: parts.append(f"git {r['git']}")
    if r["claude"]: parts.append(f"Claude {r['claude']}")
    if r["unlocks"]: parts.append(f"unlocks {r['unlocks']}")
    if r["remote"]: parts.append("REMOTE SESSION")
    return " · ".join(parts)

def table(header, body):
    out = "| " + " | ".join(header) + " |\n|" + "---|" * len(header) + "\n"
    for row in body: out += "| " + " | ".join(str(c) for c in row) + " |\n"
    return out + "\n"

loc_of = lambda r: r["tracker"].split(":")[0] or "(no entry)"
md = io.StringIO()
md.write(f"# mb2 — evening use at Spuistraat\n\n")
md.write(f"Thursday–Sunday evenings (18:00–05:00), {START:%d %b %Y} to {END:%d %b %Y}. "
         f"Generated {dt.datetime.now():%d %b %Y %H:%M} on {os.uname().nodename}.\n\n")

md.write("## Summary\n\n")
pu = defaultdict(lambda: defaultdict(int))
for r in rows: pu[loc_of(r)][r["physically_used"]] += 1
md.write(table(["Tracker location"] + LABELS,
               [[k] + [pu[k][x] for x in LABELS] for k in ("S103a", "W67b", "Away", "(no entry)") if k in pu]))
mo = defaultdict(lambda: defaultdict(int))
for r in rows:
    if loc_of(r) == "S103a": mo[r["evening"][:7]][r["physically_used"]] += 1
md.write("Evenings at S103a, by month:\n\n")
md.write(table(["Month"] + LABELS,
               [[dt.date.fromisoformat(k + "-01").strftime("%b %Y")] + [c[x] for x in LABELS] for k, c in sorted(mo.items())]))

md.write("## What the labels mean\n\n")
md.write("Each label says what mb2's own records show for that evening; none of them is an estimate.\n\n")
md.write(f"- **{YES}** — mb2's power log recorded its own keyboard, trackpad or mouse being used. This record names the "
         "input device, so it distinguishes hands on the machine from remote control. macOS keeps it for about a week; "
         + (f"it has been preserved daily since {pm_first:%d %b %Y}.\n" if pm_first else "it has not been preserved yet.\n"))
md.write(f"- **{USED_NR}** — mb2 recorded active use (typing or scrolling in the browser, screen on, apps in use), and the log of "
         "incoming remote-control connections, which was being kept by then, shows no remote session. Only the record of which "
         "keyboard or mouse was used is missing, because macOS had already discarded it.\n")
md.write(f"- **{USED_RNR}** — mb2 recorded active use, but this was before remote-control connections were logged"
         + (f" ({JUMP_FIRST:%d %b %Y})" if JUMP_FIRST else "") + ", so the records cannot show whether the use was at the "
         "machine or remote.\n")
md.write(f"- **{NO}** — no activity, only git/Claude activity (which could be remote), or a remote session.\n")
md.write(f"- **{NA}** — before {CLONE:%d %b %Y}, when mb2 was cloned from mb; earlier records on mb2 were copied from mb and are excluded.\n\n")
md.write("Notes:\n\n")
md.write("- The typing/scrolling counts are recorded only on the machine where they happen and are not synced from other devices.\n")
_since = [r for r in rows if pm_first and r["evening"] >= f"{pm_first:%Y-%m-%d}" and r["physically_used"] in USED]
_yes = sum(r["physically_used"] == YES for r in _since)
if _since:
    md.write(f"- Since the keyboard/mouse record has been preserved ({pm_first:%d %b %Y}), {_yes} of {len(_since)} evenings "
             "on which mb2 was used show physical input on it.\n")
md.write("- The records show the Mac was used; on their own they do not show who used it (see the statement below).\n\n")

md.write("## Statement by the user\n\n")
md.write("*Not derived from the records:* I am the only person who uses this computer and the only person with physical "
         "access to the space where it is kept. Any use of it recorded here was by me.\n\n")

md.write("## Evenings needing explanation\n\n")
odd = [r for r in rows if r["check"].startswith("ACTIVE-WHILE")]
gap = [r for r in rows if r["check"] == "GAP"]
if odd:
    md.write("Activity on mb2 on an evening the tracker places you elsewhere:\n\n")
    md.write(table(["Evening", "Tracker", "Physically used", "Evidence"],
                   [[f"{r['day']} {r['evening']}", r["tracker"], r["physically_used"], evidence(r)] for r in odd]))
if gap:
    md.write("At S103a per the tracker, but no activity recorded on mb2: " +
             ", ".join(f"{r['day']} {r['evening']}" for r in gap) + ".\n\n")

md.write("## Sources\n\n")
src = [f"Physical keyboard/mouse input (macOS power log, plus the system log's copy of the same events): from {pm_first:%d %b %Y}" if pm_first else "Physical input: none",
       f"Screen Time (app use, screen on): from {kc_first:%d %b %Y}" if kc_first else "",
       f"Remote-control connections (Jump Desktop): from {jump_first:%d %b %Y}" if jump_first else "",
       f"Screen unlocks (system log extracts): from {min(unlocks):%d %b %Y}" if unlocks else "",
       f"Browser typing/scrolling on this Mac (Firefox, not synced): used from {CLONE:%d %b %Y}" if ff else "",
       "Git and Claude Code activity on this Mac",
       f"Where you were each day: {os.path.basename(a.tracker)}",
       "Every source is preserved daily with SHA-256 checksums in ~/Documents/usage-evidence/ on mb2."]
md.write("".join(f"- {x}\n" for x in src if x) + "\n")

md.write("## Every evening\n\n")
md.write(table(["Evening", "Tracker", "Physically used", "Basis", "Evidence"],
               [[f"{r['day']} {r['evening']}", r["tracker"] or "—", r["physically_used"], r["basis"], evidence(r) or "—"] for r in rows]))
md.write("Full per-evening numbers are in the accompanying CSV.\n")


def polish_docx(path):
    """Direct formatting Google Docs keeps (it ignores Word table styles): A4 landscape, full-width tables
    with borders, column widths sized to content, bold shaded header row repeated on each page."""
    import zipfile
    zin = zipfile.ZipFile(path); files = {n: zin.read(n) for n in zin.namelist()}; zin.close()
    x = files["word/document.xml"].decode()
    PAGE_W = 16838 - 2 * 1000  # A4 landscape minus margins (twips)
    borders = ('<w:tblBorders>' + ''.join(f'<w:{e} w:val="single" w:sz="4" w:space="0" w:color="999999"/>'
               for e in ("top", "left", "bottom", "right", "insideH", "insideV")) + '</w:tblBorders>')
    def fix_table(m):
        t = m.group(0)
        rows = re.findall(r"<w:tr>.*?</w:tr>", t, re.S)
        ncol = t.count("<w:gridCol ")
        lens = [4] * ncol
        for r in rows:
            for i, c in enumerate(re.findall(r"<w:tc>.*?</w:tc>", r, re.S)[:ncol]):
                lens[i] = max(lens[i], min(60, len("".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", c)))))
        widths = [max(700, int(PAGE_W * l / sum(lens))) for l in lens]
        t = re.sub(r"<w:tblGrid>.*?</w:tblGrid>",
                   "<w:tblGrid>" + "".join(f'<w:gridCol w:w="{w}" />' for w in widths) + "</w:tblGrid>", t, flags=re.S)
        t = t.replace('<w:tblW w:type="auto" w:w="0" />', '<w:tblW w:type="pct" w:w="5000" />' + borders, 1)
        if rows:
            hdr = rows[0]
            new = hdr.replace("<w:tcPr />", '<w:tcPr><w:shd w:val="clear" w:color="auto" w:fill="E8E8E8"/></w:tcPr>')
            new = new.replace("<w:r><w:t", "<w:r><w:rPr><w:b/></w:rPr><w:t")
            t = t.replace(hdr, new, 1)
        # per-cell widths so importers that ignore tblGrid still size columns
        def cellw(rm):
            cells = re.findall(r"<w:tc>.*?</w:tc>", rm.group(0), re.S); out = rm.group(0)
            for i, c in enumerate(cells[:ncol]):
                out = out.replace(c, c.replace("<w:tcPr />", f'<w:tcPr><w:tcW w:w="{widths[i]}" w:type="dxa"/></w:tcPr>', 1)
                                     .replace("<w:tcPr><w:shd", f'<w:tcPr><w:tcW w:w="{widths[i]}" w:type="dxa"/><w:shd', 1), 1)
            return out
        return re.sub(r"<w:tr>.*?</w:tr>", cellw, t, flags=re.S)
    x = re.sub(r"<w:tbl>.*?</w:tbl>", fix_table, x, flags=re.S)
    x = x.replace("</w:footnotePr>", '</w:footnotePr><w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>'
                  '<w:pgMar w:top="1000" w:right="1000" w:bottom="1000" w:left="1000" w:header="600" w:footer="600" w:gutter="0"/>', 1)
    files["word/document.xml"] = x.encode()
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for n, b in files.items(): z.writestr(n, b)

base = f"{ROOT}/reports/report-{stamp}"
open(base + ".md", "w").write(md.getvalue())
# Word version for Google Docs / Word import (pandoc), landscape-friendly small table text
docx_ok = False
pandoc = shutil.which("pandoc") or "/opt/homebrew/bin/pandoc"
if os.path.exists(pandoc):
    r = subprocess.run([pandoc, base + ".md", "-f", "gfm", "-o", base + ".docx"], capture_output=True, text=True)
    docx_ok = r.returncode == 0
    if docx_ok: polish_docx(base + ".docx")
    if not docx_ok: print("pandoc failed:", r.stderr)
print(md.getvalue())
print(f"Saved: {base}.md, .csv" + (", .docx" if docx_ok else ""))
shutil.rmtree(TMP, ignore_errors=True)
