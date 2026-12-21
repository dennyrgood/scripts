#!/usr/bin/env python
"""Review page for album '2026 10 - Virgin Cruise, Shippensburg, Dollywood' (Oct 11 - Nov 11 2026).
Read-only. Uses album_survey/cache json (no refetch); GETs only missing thumbnails (sequential) into a thumb dir.
usage: review_2026_10.py THUMBDIR OUT.html"""
import sys, os, json, math, base64, html, time, requests
HERE = os.path.dirname(os.path.abspath(__file__)); CA = os.path.join(HERE, "..", "album_survey", "cache")
TD, OUT = sys.argv[1], sys.argv[2]; os.makedirs(TD, exist_ok=True)
NAME = "2026 10 - Virgin Cruise, Shippensburg, Dollywood"
al = [a for a in json.load(open(f"{CA}/albums.json")) if a["name"] == NAME][0]
S = {s["id"]: s for s in json.load(open(f"{CA}/assets.json"))}
P = sorted((S[i] for i in al["assetIds"] if i in S), key=lambda s: s["t"])
def hav(a, b, c, d):
    p = math.pi/180; x = math.sin((c-a)*p/2)**2 + math.cos(a*p)*math.cos(c*p)*math.sin((d-b)*p/2)**2
    return 12742*math.asin(math.sqrt(x))
from datetime import datetime as D
T = lambda s: D.fromisoformat(s["t"][:19])
G = [s for s in P if s["lat"] is not None]
flag = {}   # id -> list of reasons
def add(s, r): flag.setdefault(s["id"], []).append(r)
near = {}
for s in P:
    if s["lat"] is None:
        add(s, "no GPS")
        b = [g for g in G if T(g) <= T(s)]; a = [g for g in G if T(g) > T(s)]
        b = b[-1] if b else None; a = a[0] if a else None
        near[s["id"]] = (b, a)
    elif not s["country"]:
        add(s, "GPS but no country (at sea?)")
    if not s["model"]: add(s, "no camera model (screenshot/composite?)")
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
        o.append(f'<div class=r><a href="http://workbenchunix:2283/photos/{s["id"]}"><img src="data:image/jpeg;base64,{base64.b64encode(thumb(s["id"])).decode()}"></a><br><b>{s["t"][11:19]}</b> {html.escape(s["model"] or "?")}<br><small>{html.escape("; ".join(flag[s["id"]]))}<br>{html.escape(place(s))}{pr}</small></div>')
open(OUT, "w").write("\n".join(o)); print(len(rows), "flagged of", len(P))
