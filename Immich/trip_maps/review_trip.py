#!/usr/bin/env python
"""Review page for ANY album (generalised from review_2026_10.py). Flags: no GPS (with proposed place by time), GPS with no country,
no camera model, GPS jumps, date outliers (day isolated >3 days from the rest), GPS in a country that is not the album's main one.
Read-only. Uses album_survey/cache json (no refetch); GETs only missing thumbnails (sequential) into THUMBDIR.
usage: review_trip.py "ALBUM NAME" THUMBDIR OUT.html   (refuses to overwrite OUT)"""
import sys, os, json, math, base64, html, time, requests
HERE = os.path.dirname(os.path.abspath(__file__)); CA = os.path.join(HERE, "..", "album_survey", "cache")
NAME, TD, OUT = sys.argv[1], sys.argv[2], sys.argv[3]; os.makedirs(TD, exist_ok=True)
if os.path.exists(OUT): sys.exit("exists: " + OUT)
_all = json.load(open(f"{CA}/albums.json"))   # NAME may be "ALBUM A|ALBUM B": members are merged; "...@START..END" also adds photos in that date range that are in NO album
NAME, _, _win = NAME.partition("@")
al = dict(assetIds=sorted({i for n_ in NAME.split("|") for a in _all if a["name"] == n_ for i in a["assetIds"]}))
S = {s["id"]: s for s in json.load(open(f"{CA}/assets.json"))}
if _win:
    _w0, _w1 = _win.split(".."); _inal = {i for a in _all for i in a["assetIds"]}
    al["assetIds"] = sorted(set(al["assetIds"]) | {i for i, x in S.items() if _w0 <= x["t"][:10] <= _w1 and i not in _inal})
P = sorted((S[i] for i in al["assetIds"] if i in S), key=lambda s: s["t"])
def hav(a, b, c, d):
    p = math.pi/180; x = math.sin((c-a)*p/2)**2 + math.cos(a*p)*math.cos(c*p)*math.sin((d-b)*p/2)**2
    return 12742*math.asin(math.sqrt(x))
from datetime import datetime as D
T = lambda s: D.fromisoformat(s["t"][:19])
G = [s for s in P if s["lat"] is not None]
flag = {}   # id -> list of reasons
def add(s, r): flag.setdefault(s["id"], []).append(r)
near = {}; alt12 = {}
for s in P:
    if s["lat"] is None:
        add(s, "no GPS")
        b = [g for g in G if T(g) <= T(s)]; a = [g for g in G if T(g) > T(s)]
        b = b[-1] if b else None; a = a[0] if a else None
        near[s["id"]] = (b, a)
        if (s["model"] or "").startswith("DSC-HX80"):   # 2018 README: stored time + 12 h fits for this camera
            t12 = T(s)+__import__("datetime").timedelta(hours=12); b2 = [g for g in G if T(g) <= t12]; a2 = [g for g in G if T(g) > t12]
            alt12[s["id"]] = (b2[-1] if b2 else None, a2[0] if a2 else None, t12)
    elif not s["country"]:
        add(s, "GPS but no country (at sea?)")
    if not s["model"]: add(s, "no camera model (screenshot/composite?)")
days = sorted({s["t"][:10] for s in P}); import datetime as _d
DD = lambda x: _d.date.fromisoformat(x)
for s in P:
    d0 = DD(s["t"][:10]); near_ = [x for x in days if x != s["t"][:10] and abs((DD(x)-d0).days) <= 3]
    if not near_ and len(days) > 1: add(s, "date outlier (no other photos within 3 days)")
import collections as _c
mainc = _c.Counter(s["country"] for s in G if s["country"]).most_common(1)
if mainc:
    for s in G:
        if s["country"] == "Netherlands" and mainc[0][0] != "Netherlands": add(s, "GPS in Netherlands (home?)")
# GPS jumps: speed from previous geotagged photo > 60 km/h (cruise ~40 km/h) and gap < 12h, or >900 km/h
for i, g in enumerate(G[1:], 1):
    p = G[i-1]; h = (T(g)-T(p)).total_seconds()/3600; k = hav(p["lat"], p["lon"], g["lat"], g["lon"])
    if k > 150 and h < 3 and k/max(h, .05) > 900: add(g, f"GPS jump {k:.0f} km in {h:.1f} h from previous")
key = open(os.path.expanduser("~/.config/immich/tools.key")).read().strip()
def thumb(i):
    for d in (TD, os.path.join(CA, "thumbs")):
        f = f"{d}/{i}.img"
        if os.path.exists(f): return open(f, "rb").read()
    r = requests.get(f"http://workbenchunix:2283/api/assets/{i}/thumbnail?size=thumbnail", headers={"x-api-key": key}, timeout=60)
    r.raise_for_status(); open(f"{TD}/{i}.img", "wb").write(r.content); time.sleep(.15); return r.content
def place(s): return ", ".join(x for x in (s["city"], s["country"]) if x) or f"{s['lat']:.2f},{s['lon']:.2f}" if s["lat"] is not None else "-"
rows = [s for s in P if s["id"] in flag]
o = [f"<meta charset=utf-8><title>Review: {html.escape(NAME)}</title><style>body{{font:14px sans-serif;margin:16px}}.r{{display:inline-block;width:250px;vertical-align:top;margin:6px;padding:6px;border:1px solid #ccc;border-radius:4px}}img{{width:240px}}small{{color:#555}}h3{{margin-top:24px}}</style>",
     f"<h2>Review page: {html.escape(NAME)}</h2><p>{len(P)} photos in album, {len(G)} with GPS, {len(rows)} flagged below. Read-only; each thumbnail links to Immich. 'Proposed' = nearest geotagged photo in time (before / after).</p>"]
groups = {}
for s in rows: groups.setdefault(s["t"][:10], []).append(s)
for day in sorted(groups):
    o.append(f"<h3>{day} ({len(groups[day])})</h3>")
    for s in groups[day]:
        pr = ""
        if s["id"] in near:
            b, a = near[s["id"]]
            f = lambda g, w: f"{w}: {place(g)} ({abs((T(s)-T(g)).total_seconds())/3600:.1f} h)" if g else f"{w}: none"
            pr = f"<br>Proposed: {f(b,'before')}<br>{f(a,'after')}"
        if s["id"] in alt12:
            b2, a2, t12 = alt12[s["id"]]; g2 = lambda g, w: f"{w}: {place(g)} ({abs((t12-T(g)).total_seconds())/3600:.1f} h)" if g else f"{w}: none"
            pr += f"<br><i>If +12 h clock fix ({t12.strftime('%m-%d %H:%M')}):</i><br>{g2(b2,'before')}<br>{g2(a2,'after')}"
        o.append(f'<div class=r><a href="http://workbenchunix:2283/photos/{s["id"]}"><img src="data:image/jpeg;base64,{base64.b64encode(thumb(s["id"])).decode()}"></a><br><b>{s["t"][11:19]}</b> {html.escape(s["model"] or "?")}<br><small>{html.escape("; ".join(flag[s["id"]]))}<br>{html.escape(place(s))}{pr}</small></div>')
open(OUT, "w").write("\n".join(o)); print(len(rows), "flagged of", len(P))
