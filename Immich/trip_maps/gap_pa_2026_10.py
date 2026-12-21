#!/usr/bin/env python
"""Offline: show the Oct 24 - Nov 7 2026 iPhone file-number run (IMG_2084..2245) as it exists in Immich, with a tile for every gap.
Photo list from album_survey/cache, thumbnails from the scratch thumb dir / album_survey cache (no network).
usage: gap_pa_2026_10.py OUT.html   (refuses to overwrite)"""
import sys, os, re, json, io, base64, html
from PIL import Image
HERE = os.path.dirname(os.path.abspath(__file__)); CA = os.path.join(HERE, "..", "album_survey", "cache")
OUT = sys.argv[1]
if os.path.exists(OUT): sys.exit("exists: " + OUT)
TD = ["/private/tmp/claude-501/s/322409132559/scratchpad/thumbs2026", CA + "/thumbs"]
S = json.load(open(f"{CA}/assets.json"))
HIDDEN = {2219: "2026-11-05 17:44", 2220: "2026-11-05 17:44"}   # in iCloud (Mac Photos), hidden there, not in Immich; deliberately not shown
im = {}
for s in S:
    m = re.match(r"IMG_(\d+)\.", s["fn"] or "")
    if m and "2026-10-23" <= s["t"][:10] <= "2026-11-08" and 2084 <= int(m.group(1)) <= 2245: im[int(m.group(1))] = s
def th(i):
    for d in TD:
        f = f"{d}/{i}.img"
        if os.path.exists(f):
            t = Image.open(f).convert("RGB"); t.thumbnail((200, 200)); b = io.BytesIO(); t.save(b, "JPEG", quality=70); return base64.b64encode(b.getvalue()).decode()
o = ["<meta charset=utf-8><title>PA photo gaps, Oct 24 - Nov 7 2026</title><style>body{font:14px sans-serif;margin:16px}.t{display:inline-block;vertical-align:top;margin:3px;text-align:center;font-size:11px;color:#555}img{height:120px;display:block;border-radius:3px}.g{display:inline-block;vertical-align:top;margin:3px;padding:8px;background:#fde8e8;border:1px dashed #c0392b;border-radius:4px;height:104px;width:110px;font-size:12px;color:#7b241c}.h{background:#fff3cd;border-color:#b9770e;color:#7d5a00}</style>",
     "<h2>iPhone 15 Pro Max file numbers IMG_2084 to IMG_2245 (Oct 24 - Nov 7 2026)</h2><p>Photos are the ones in Immich (links open Immich). Pink = file numbers that are in neither Immich nor iCloud (Photos on the Mac). Yellow = in iCloud but hidden there, so not in Immich; not shown.</p>"]
n = 2084; present = 0
while n <= 2245:
    if n in im:
        s = im[n]; b = th(s["id"]); present += 1
        o.append(f'<div class=t><a href="http://workbenchunix:2283/photos/{s["id"]}"><img src="data:image/jpeg;base64,{b}"></a>{n}<br>{s["t"][5:16].replace("T"," ")}</div>' if b else f'<div class=t>{n} (no thumb)</div>')
        n += 1
    elif n in HIDDEN:
        o.append(f'<div class="g h">IMG_{n}<br>{HIDDEN[n]}<br>in iCloud, hidden; not in Immich</div>'); n += 1
    else:
        m = n
        while m <= 2245 and m not in im and m not in HIDDEN: m += 1
        o.append(f'<div class=g><b>{m-n} missing</b><br>IMG_{n}' + (f" to {m-1}" if m-1 > n else "") + "<br>not in iCloud or Immich</div>"); n = m
open(OUT, "w").write("\n".join(o)); print("present", present, "->", OUT)
