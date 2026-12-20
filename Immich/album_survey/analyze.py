#!/usr/bin/env python
"""Offline analysis of cache/*.json -> cache/analysis.json (albums, candidates). No network."""
import json, os, re, math, statistics as st, collections as C, datetime as dt
HERE = os.path.dirname(os.path.abspath(__file__)); CA = os.path.join(HERE, "cache")
A = json.load(open(f"{CA}/albums.json")); S = json.load(open(f"{CA}/assets.json"))
byid = {s["id"]: s for s in S}
alb_of = C.defaultdict(list)
for a in A:
    for i in a["assetIds"]: alb_of[i].append(a["name"])
for s in S: s["day"] = s["t"][:10]; s["inal"] = s["id"] in alb_of

PHONE = re.compile(r"apple|iphone|samsung|google|pixel|huawei|oneplus|motorola|xiaomi|lg ", re.I)
def is_camera(s):
    mk = (s["make"] or "") + " " + (s["model"] or "")
    return bool(s["make"] or s["model"]) and not PHONE.search(mk)
def hav(a, b, c, d):
    p = math.pi/180; x = math.sin((c-a)*p/2)**2 + math.cos(a*p)*math.cos(c*p)*math.sin((d-b)*p/2)**2
    return 12742*math.asin(math.sqrt(x))
def pct(v, p): v = sorted(v); return v[min(len(v)-1, int(p*(len(v)-1)))]
def top(cnt, n=3): return "; ".join(f"{k} ({v})" for k, v in cnt.most_common(n))

# ---------- albums
NAME = re.compile(r"^(\d{4}) (\d{2})( \d{2})?( ?- | )")
albums = []
for a in A:
    m = [byid[i] for i in a["assetIds"] if i in byid]
    days = sorted(x["day"] for x in m)
    gps = [x for x in m if x["lat"] is not None]
    row = {"name": a["name"], "count": len(m), "first": days[0] if days else "", "last": days[-1] if days else "",
           "p5": pct(days, .05) if days else "", "p95": pct(days, .95) if days else "",
           "gps_share": round(len(gps)/len(m), 2) if m else 0,
           "countries": top(C.Counter(x["country"] for x in gps if x["country"])),
           "cities": top(C.Counter(x["city"] for x in gps if x["city"])),
           "cameras": top(C.Counter(x["model"] for x in m if x["model"])),
           "camera_nogps": sum(1 for x in m if x["lat"] is None and is_camera(x)),
           "videos": sum(1 for x in m if x["type"] == "VIDEO"), "shared": a["shared"]}
    if days:
        d0 = dt.date.fromisoformat(days[0]); d1 = dt.date.fromisoformat(days[-1])
        row["span_days"] = (d1-d0).days
        row["span95_days"] = (dt.date.fromisoformat(row["p95"])-dt.date.fromisoformat(row["p5"])).days
        mid = days[len(days)//2]
    nm = NAME.match(a["name"]); flags = []
    if not nm:
        flags.append("name breaks 'YYYY MM[ DD] - title' pattern")
    elif days:
        ny, nmo = int(nm.group(1)), int(nm.group(2))
        my, mmo = int(mid[:4]), int(mid[5:7])
        if abs((my-ny)*12 + (mmo-nmo)) > 1: flags.append(f"name date {ny}-{nmo:02d} vs median photo {mid[:7]}")
    if nm and nm.group(3) is None and re.match(r"^\d{4} \d{2}", a["name"]) is None: pass
    if len(m) == 0: flags.append("empty")
    if 0 < len(m) <= 3: flags.append("tiny (<=3)")
    if days and row["span95_days"] > 60: flags.append(f"long span (5-95%: {row['span95_days']}d)")
    if days and row["span_days"] > 400 and row["span95_days"] <= 60: flags.append(f"outlier dates (full span {row['span_days']}d)")
    if re.match(r"^\d{4}$|^\d{4}s", a["name"]) or a["name"].startswith(("0 -", "19")) and not nm: pass
    row["flags"] = " | ".join(flags)
    albums.append(row)

# ---------- homes
cells = C.defaultdict(lambda: C.defaultdict(set)); pos = C.defaultdict(list)
for s in S:
    if s["lat"] is None: continue
    c = (round(s["lat"]), round(s["lon"])); cells[s["day"][:4]][c].add(s["day"]); pos[c].append((s["lat"], s["lon"]))
center = {c: (st.median(p[0] for p in v), st.median(p[1] for p in v)) for c, v in pos.items()}
homes = {}
for y, d in cells.items():
    h = {c for c, v in d.items() if len(v) >= 30}
    h.add(max(d, key=lambda c: len(d[c])))
    if int(y) >= 2017: h.add((52, 5))   # inferred override: Amsterdam is home from 2017 (2021 would otherwise pick PA)
    homes[y] = sorted(h)
# ---------- away days
gpsdays = C.defaultdict(list)
for s in S:
    if s["lat"] is not None: gpsdays[s["day"]].append(s)
away = {}
for d, L in gpsdays.items():
    la = st.median(x["lat"] for x in L); lo = st.median(x["lon"] for x in L)
    hs = homes.get(d[:4], [])
    dist = min((hav(la, lo, *center[h]) for h in hs), default=0)
    if dist > 100: away[d] = (la, lo, dist, L)
D = dt.date.fromisoformat
runs = []; cur = []
for d in sorted(away):
    if cur and (D(d)-D(cur[-1])).days > 2: runs.append(cur); cur = []
    cur.append(d)
if cur: runs.append(cur)

def album_overlap(ids, d0, d1):
    cnt = C.Counter(n for i in ids for n in alb_of.get(i, []))
    best = cnt.most_common(3)
    near = []
    lo = D(d0)-dt.timedelta(days=3); hi = D(d1)+dt.timedelta(days=3)
    for r in albums:
        if r["count"] and r["p5"] and D(r["p5"]) <= hi and D(r["p95"]) >= lo and r["span95_days"] <= 60: near.append(r["name"])
    return best, near

cands = []
def make(kind, d0, d1, assets, places):
    ids = [x["id"] for x in assets]; inal = [x for x in assets if x["inal"]]
    best, near = album_overlap(ids, d0, d1)
    gps = [x for x in assets if x["lat"] is not None]; ng = [x for x in assets if x["lat"] is None]
    ngcam = [x for x in ng if is_camera(x)]
    pad = [x for x in S if x["lat"] is None and is_camera(x) and (D(d0)-dt.timedelta(days=1)).isoformat() <= x["day"] <= (D(d1)+dt.timedelta(days=1)).isoformat()]
    unal = [x for x in assets if not x["inal"]]
    share = len(inal)/len(assets) if assets else 0
    mid = sum(1 for x in assets if x["t"][11:19] == "00:00:00")/len(assets)
    cands.append({"kind": kind, "start": d0, "end": d1, "days": (D(d1)-D(d0)).days+1, "photos": len(assets),
        "unalbumed": len(unal), "in_other_album": len(inal), "pct_in_album": round(100*share), "gps": len(gps), "no_gps": len(ng),
        "camera_no_gps": len(ngcam), "camera_no_gps_pm1day": len(pad),
        "places": places, "cameras": top(C.Counter(x["model"] for x in assets if x["model"]), 4),
        "albums_holding_these": "; ".join(f"{n} ({c})" for n, c in best), "nearby_albums": "; ".join(near[:5]),
        "status": "uncovered" if share < .2 else ("partly covered" if share < .7 else "mostly in albums"),
        "midnight_share": round(mid, 2), "ids": ids, "unal_ids": [x["id"] for x in unal]})

trip_days = set()
for r in runs:
    d0, d1 = r[0], r[-1]
    g = [x for d in r for x in away[d][3]]
    if len(g) < 5: continue
    # all assets in window: gps away photos + no-gps photos on window days (+ any gps photos on window days)
    win = [s for s in S if d0 <= s["day"] <= d1 and (s["lat"] is None or s["day"] in away)]
    cn = C.Counter((x["country"] or "?") + "/" + (x["city"] or "?") for x in g)
    ctry = C.Counter(x["country"] for x in g if x["country"])
    place = top(ctry, 3) + " | " + top(C.Counter(x["city"] for x in g if x["city"]), 4)
    make("trip", d0, d1, win, place)
    for i in range((D(d1)-D(d0)).days+1): trip_days.add((D(d0)+dt.timedelta(days=i)).isoformat())

# ---------- events: unalbumed bursts outside trip windows
perday = C.defaultdict(list)
for s in S:
    if not s["inal"] and s["day"] not in trip_days: perday[s["day"]].append(s)
dd = sorted(d for d, L in perday.items() if len(L) >= 8)
groups = []; cur = []
for d in dd:
    if cur and (D(d)-D(cur[-1])).days > 1: groups.append(cur); cur = []
    cur.append(d)
if cur: groups.append(cur)
for g in groups:
    d0, d1 = g[0], g[-1]
    allday = [s for s in S if d0 <= s["day"] <= d1 and s["day"] not in trip_days]
    un = sum(len(perday[d]) for d in g)
    if un < 25: continue
    gp = [x for x in allday if x["lat"] is not None]
    pl = (top(C.Counter(x["city"] for x in gp if x["city"]), 3) or "(no GPS)") + (" | " + top(C.Counter(x["country"] for x in gp if x["country"]), 2) if gp else "")
    k = "event" if (D(d1)-D(d0)).days <= 2 else "multi-day burst"
    make(k, d0, d1, allday, pl)

cands.sort(key=lambda c: -c["photos"])
json.dump({"albums": albums, "cands": cands, "homes": {y: [list(map(int, h)) for h in v] for y, v in homes.items()}}, open(f"{CA}/analysis.json", "w"))
print("albums", len(albums), "cands", len(cands), C.Counter(c["kind"] for c in cands))
print("unalbumed total", sum(1 for s in S if not s["inal"]), "in >=2 albums", sum(1 for v in alb_of.values() if len(v) > 1))
