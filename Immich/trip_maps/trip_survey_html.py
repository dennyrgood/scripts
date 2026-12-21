#!/usr/bin/env python
"""Offline: trip_survey_*.json (argv[1]) -> temp HTML (argv[2]), 2020+ trips with up to 8 cached thumbnails each.
Uses only album_survey/cache/thumbs (no network). Thumbnails link to the Immich photo page."""
import sys, json, os, base64, html
AS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "album_survey", "cache", "thumbs")
d = json.load(open(sys.argv[1])); rows = [c for c in d["cands"] if c["kind"] == "trip" and c["start"] >= "2020"]
rows.sort(key=lambda c: c["start"])
o = ["<meta charset=utf-8><title>2020+ trip candidates (temp)</title><style>body{font:14px sans-serif;margin:20px}.c{border-top:1px solid #ccc;padding:8px 0}.u{background:#fff3cd}img{height:90px;margin:2px;border-radius:3px}small{color:#555}</style><h2>2020+ trip candidates (temp, read-only survey)</h2>"]
for c in rows:
    ids = [i for i in c["ids"] if os.path.exists(f"{AS}/{i}.img")]
    step = max(1, len(ids)//8); pick = ids[::step][:8]
    im = "".join(f'<a href="http://workbenchunix:2283/photos/{i}"><img src="data:image/jpeg;base64,{base64.b64encode(open(f"{AS}/{i}.img","rb").read()).decode()}"></a>' for i in pick)
    o.append(f'<div class="c {"u" if c["status"]=="uncovered" else ""}"><b>{c["start"]} to {c["end"]}</b> ({c["days"]}d) &mdash; {html.escape(c["places"][:90])}<br><small>{c["photos"]} photos, {c["unalbumed"]} not in an album, {c["no_gps"]} no GPS ({c["camera_no_gps"]} camera) | {html.escape(c["cameras"][:70])} | {c["status"]} | album: {html.escape(c["nearby_albums"][:100])}</small><br>{im or "<small>(no cached thumbnails)</small>"}</div>')
open(sys.argv[2], "w").write("\n".join(o)); print(len(rows), "rows")
