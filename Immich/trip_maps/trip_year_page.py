#!/usr/bin/env python
"""Read-only survey page for one year: (1) albums of that year with 25+ photos, (2) trip windows from trip_survey_*.json that touch the year.
Up to 8 thumbnails each, spread across the photos; thumbnails come from disk caches, missing ones are GET one at a time from Immich.
usage: trip_year_page.py YEAR TRIP_SURVEY_JSON THUMBDIR OUT.html  (refuses to overwrite)"""
import sys, os, json, io, base64, html, time, collections, requests
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); CA = os.path.join(HERE, "..", "album_survey", "cache")
YEAR, SJ, TD, OUT = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4]; os.makedirs(TD, exist_ok=True)
if os.path.exists(OUT): sys.exit("exists: " + OUT)
se = requests.Session(); se.headers["x-api-key"] = open(os.path.expanduser("~/.config/immich/tools.key")).read().strip(); B = "http://workbenchunix:2283"
S = {s["id"]: s for s in json.load(open(f"{CA}/assets.json"))}; AL = json.load(open(f"{CA}/albums.json")); C = json.load(open(SJ))["cands"]
def thumb(i):
    for d in (TD, "/private/tmp/claude-501/s/322409132559/scratchpad/thumbs2019", "/private/tmp/claude-501/s/322409132559/scratchpad/thumbs2026", CA + "/thumbs"):
        f = f"{d}/{i}.img"
        if os.path.exists(f): raw = open(f, "rb").read(); break
    else:
        r = se.get(f"{B}/api/assets/{i}/thumbnail", params={"size": "thumbnail"}, timeout=60); r.raise_for_status(); raw = r.content; open(f"{TD}/{i}.img", "wb").write(raw); time.sleep(.1)
    t = Image.open(io.BytesIO(raw)).convert("RGB"); t.thumbnail((200, 200)); b = io.BytesIO(); t.save(b, "JPEG", quality=68); return base64.b64encode(b.getvalue()).decode()
def strip(ids):
    ids = sorted(ids, key=lambda i: S[i]["t"]); step = max(1, len(ids)//8); return "".join(f'<a href="{B}/photos/{i}"><img src="data:image/jpeg;base64,{thumb(i)}"></a>' for i in ids[::step][:8])
o = [f"<meta charset=utf-8><title>{YEAR} survey</title><style>body{{font:14px sans-serif;margin:16px;max-width:1500px}}.c{{border-top:1px solid #ccc;padding:8px 0}}.u{{background:#fff3cd}}img{{height:100px;margin:2px;border-radius:3px}}small{{color:#555}}</style><h1>{YEAR}: albums and trip windows (read-only survey)</h1>"]
o.append("<h2>Albums with 25+ photos</h2>")
for a in sorted(AL, key=lambda a: a["startDate"] or ""):
    if a["name"][:4] != YEAR: continue
    m = [S[i] for i in a["assetIds"] if i in S]
    if len(m) < 25: continue
    g = sum(x["lat"] is not None for x in m); cty = collections.Counter(x["country"] for x in m if x["country"]).most_common(3); cam = collections.Counter(x["model"] for x in m if x["model"]).most_common(3)
    o.append(f'<div class=c><b>{html.escape(a["name"])}</b> &mdash; {a["startDate"][:10]} to {a["endDate"][:10]}<br><small>{len(m)} photos, {g} GPS, {len(m)-g} no GPS | {html.escape(str(cty))} | {html.escape(str(cam))}</small><br>{strip([x["id"] for x in m])}</div>')
o.append("<h2>Trip windows (GPS away from home) touching the year</h2>")
for c in sorted(C, key=lambda c: c["start"]):
    if c["kind"] != "trip" or not (c["end"] >= f"{YEAR}-01-01" and c["start"] <= f"{YEAR}-12-31") or c["photos"] < 10: continue
    o.append(f'<div class="c {"u" if c["status"]=="uncovered" else ""}"><b>{c["start"]} to {c["end"]}</b> ({c["days"]}d) &mdash; {html.escape(c["places"][:90])}<br><small>{c["photos"]} photos, {c["unalbumed"]} not in an album, {c["gps"]} GPS, {c["no_gps"]} no GPS ({c["camera_no_gps"]} camera) | {html.escape(c["cameras"][:70])} | {c["status"]} | album: {html.escape(c["nearby_albums"][:100])}</small><br>{strip(c["ids"])}</div>')
open(OUT, "w").write("\n".join(o)); print("->", OUT)
