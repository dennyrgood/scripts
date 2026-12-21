#!/usr/bin/env python
"""Temp page for trips with (almost) no GPS: per day, up to N evenly spaced thumbnails (time, camera, GPS place if any) so you can say where each day was.
Read-only. Photo list from ../album_survey/cache; GETs only missing thumbnails (sequential, small sleep) into THUMBDIR.
usage: temp_2011_questions.py THUMBDIR OUT.html "TITLE|ALBUM A|ALBUM B|START|END" ["TITLE|..."]   (refuses to overwrite OUT)
START/END (YYYY-MM-DD) limit the photos to that date range (albums may span years)."""
import sys, os, json, io, base64, time, html, requests, collections
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); CA = os.path.join(HERE, "..", "album_survey", "cache")
TD, OUT = sys.argv[1], sys.argv[2]; os.makedirs(TD, exist_ok=True)
if os.path.exists(OUT): sys.exit("exists: " + OUT)
N = 10
albums = json.load(open(f"{CA}/albums.json")); S = {s["id"]: s for s in json.load(open(f"{CA}/assets.json"))}
sess = requests.Session(); sess.headers["x-api-key"] = open(os.path.expanduser("~/.config/immich/tools.key")).read().strip(); BASE = "http://workbenchunix:2283"
CD = os.path.join(CA, "thumbs")
def thumb(i):
    raw = None
    for td in (TD, CD, "/private/tmp/claude-501/s/322409132559/scratchpad/thumbs2012"):
        f = f"{td}/{i}.img"
        if os.path.exists(f): raw = open(f, "rb").read(); break
    if raw is None:
        r = sess.get(f"{BASE}/api/assets/{i}/thumbnail", params={"size": "thumbnail"}, timeout=60); r.raise_for_status()
        open(f"{TD}/{i}.img", "wb").write(r.content); raw = r.content; time.sleep(.15)
    t = Image.open(io.BytesIO(raw)).convert("RGB"); t.thumbnail((200, 200)); b = io.BytesIO(); t.save(b, "JPEG", quality=70); return base64.b64encode(b.getvalue()).decode()
body = []
for spec in sys.argv[3:]:
    title, *names, a, b = spec.split("|")
    ids = {i for n in names for al in albums if al["name"] == n for i in al["assetIds"]}
    P = sorted((S[i] for i in ids if i in S and a <= S[i]["t"][:10] <= b), key=lambda s: s["t"])
    days = collections.defaultdict(list)
    for s in P: days[s["t"][:10]].append(s)
    body.append(f"<h1>{html.escape(title)}</h1><p>{len(P)} photos, {a} to {b}; albums: {html.escape(' + '.join(names))}. {sum(1 for s in P if s['lat'] is not None)} have GPS.</p>")
    for d, L in sorted(days.items()):
        gps = collections.Counter(s["city"] or "?" for s in L if s["lat"] is not None)
        pick = [L[round(k*(len(L)-1)/(N-1))] for k in range(N)] if len(L) > N else L
        body.append(f"<h2>{d} &middot; {len(L)} photos &middot; GPS: {html.escape(str(dict(gps))) if gps else 'none'} &middot; {L[0]['t'][11:16]} to {L[-1]['t'][11:16]}</h2><div class=r>")
        for s in pick:
            body.append(f"<figure><img src='data:image/jpeg;base64,{thumb(s['id'])}'><figcaption>{s['t'][11:16]} {html.escape(s['model'] or 'no model')}{' GPS ' + html.escape(s['city'] or '?') if s['lat'] is not None else ''}</figcaption></figure>")
        body.append("</div>")
open(OUT, "w").write("<!doctype html><meta charset=utf-8><title>2011 questions</title><style>body{font:14px Helvetica,sans-serif;margin:20px}h2{margin:18px 0 4px;font-size:15px}.r{display:flex;flex-wrap:wrap;gap:6px}figure{margin:0;width:140px}img{width:140px;height:140px;object-fit:cover;border-radius:4px}figcaption{font-size:11px;color:#555}</style>" + "".join(body))
print(OUT)
