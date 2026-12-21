#!/usr/bin/env python
"""Read-only detail page for 3 questions: Spain Oct 2 (33 photos), Germany no-model photos, cruise Florida start (Mar 26-Apr 4).
Photo list from album_survey/cache; GETs /api/assets/{id} (metadata) and missing thumbnails, sequential, one at a time.
usage: info_2019_questions.py THUMBDIR OUT.html (refuses to overwrite)"""
import sys, os, json, base64, html, time, collections, requests
HERE = os.path.dirname(os.path.abspath(__file__)); CA = os.path.join(HERE, "..", "album_survey", "cache")
TD, OUT = sys.argv[1], sys.argv[2]; os.makedirs(TD, exist_ok=True)
if os.path.exists(OUT): sys.exit("exists: " + OUT)
key = open(os.path.expanduser("~/.config/immich/tools.key")).read().strip(); B = "http://workbenchunix:2283"
se = requests.Session(); se.headers["x-api-key"] = key
AL = json.load(open(f"{CA}/albums.json")); S = {s["id"]: s for s in json.load(open(f"{CA}/assets.json"))}
inal = collections.defaultdict(list)
for a in AL:
    for i in a["assetIds"]: inal[i].append(a["name"])
mem = lambda n: [S[i] for i in [x for x in AL if x["name"] == n][0]["assetIds"] if i in S]
spain = sorted([s for s in mem("2019 10 Spain w Bekah") if s["t"][:10] == "2019-10-02"], key=lambda s: s["t"])
germ = sorted([s for s in mem("2019 05 Germany Trip w Jeff") if not s["model"]], key=lambda s: s["t"])
cr_all = sorted([s for s in S.values() if "2019-03-26" <= s["t"][:10] <= "2019-04-04"], key=lambda s: s["t"])
def detail(i):
    r = se.get(f"{B}/api/assets/{i}", timeout=60); r.raise_for_status(); time.sleep(.1); return r.json()
def thumb(i):
    for d in (TD, os.path.join(CA, "thumbs")):
        f = f"{d}/{i}.img"
        if os.path.exists(f): return open(f, "rb").read()
    r = se.get(f"{B}/api/assets/{i}/thumbnail", params={"size": "thumbnail"}, timeout=60); r.raise_for_status(); open(f"{TD}/{i}.img", "wb").write(r.content); time.sleep(.1); return r.content
def card(s, cur):
    d = detail(s["id"]); e = d.get("exifInfo") or {}
    mb = (e.get("fileSizeInByte") or 0)/1e6
    other = [n for n in inal.get(s["id"], []) if n != cur]
    rows = [("file", d.get("originalFileName")), ("folder", os.path.dirname(d.get("originalPath") or "")), ("taken (stored)", s["t"][:19].replace("T", " ")),
            ("uploaded", (d.get("createdAt") or "")[:19].replace("T", " ")), ("file modified", (d.get("fileModifiedAt") or "")[:19].replace("T", " ")),
            ("camera", f"{e.get('make') or ''} {e.get('model') or ''}".strip() or "none"), ("size", f"{e.get('exifImageWidth')}x{e.get('exifImageHeight')}, {mb:.2f} MB"),
            ("GPS", f"{s['city'] or ''} {s['country'] or ''}".strip() if s["lat"] is not None else "none"), ("type", d.get("type")),
            ("description", e.get("description") or ""), ("also in albums", "; ".join(other) or "-")]
    t = "".join(f"<tr><td>{k}</td><td>{html.escape(str(v))}</td></tr>" for k, v in rows if v not in ("", None))
    return f'<div class=c><a href="{B}/photos/{s["id"]}"><img src="data:image/jpeg;base64,{base64.b64encode(thumb(s["id"])).decode()}"></a><table>{t}</table></div>', d
o = ["<meta charset=utf-8><title>2019 questions: more info (temp)</title><style>body{font:14px sans-serif;margin:16px}.c{display:inline-block;vertical-align:top;width:330px;margin:6px;padding:6px;border:1px solid #ccc;border-radius:4px}img{width:320px}table{font-size:12px;border-collapse:collapse}td{padding:1px 6px 1px 0;vertical-align:top;color:#333}td:first-child{color:#888;white-space:nowrap}h2{margin-top:30px}.k{background:#eef;padding:6px 10px;border-radius:4px}.x{outline:3px solid #e67e22}</style>", "<h1>2019 trips: more info (temp, read-only)</h1>"]
def section(title, items, cur, note=""):
    cards = []; sums = collections.Counter(); ups = []
    for s in items:
        h, d = card(s, cur); cards.append(h); e = d.get("exifInfo") or {}
        sums[(d.get("originalFileName") or "")[:4]] += 1; ups.append((d.get("createdAt") or "")[:10])
    o.append(f"<h2>{html.escape(title)} ({len(items)})</h2><div class=k>{html.escape(note)} File-name prefixes: {dict(sums)}. Upload dates: {dict(collections.Counter(ups))}.</div>")
    o.extend(cards)
section("1. Spain album, Oct 2 2019 (33 photos, no GPS, no camera model)", spain, "2019 10 Spain w Bekah")
section("2. Germany album, photos with no camera model", germ, "2019 05 Germany Trip w Jeff")
# 3: every Immich photo Mar 26 - Apr 4 2019, album membership shown
o.append(f"<h2>3. Everything in Immich Mar 26 - Apr 4 2019 ({len(cr_all)} photos; cruise album = '2019 03 Trans cruise to Rome')</h2><div class=k>Orange outline = in the cruise album. Others are in Immich but not in it.</div>")
for s in cr_all:
    h, d = card(s, "2019 03 Trans cruise to Rome")
    if "2019 03 Trans cruise to Rome" in inal.get(s["id"], []): h = h.replace('<div class=c>', '<div class="c x">', 1)
    o.append(h)
open(OUT, "w").write("\n".join(o)); print("spain", len(spain), "germany", len(germ), "cruise window", len(cr_all), "->", OUT)
