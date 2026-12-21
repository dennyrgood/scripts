#!/usr/bin/env python3
"""Japan page with the wide map. usage: japan_wide_page.py YEAR IN_PAGE.html MAP.png OUT.html   (data_wide_YEAR.json from japan_map_wide.py must be in this folder)
Keeps the photo groups/thumbnails of IN_PAGE, swaps the map and the dot positions, uses trip_page_template.html layout. 2018: redraws the hand-placed 'train' dot. Offline; refuses to overwrite."""
import re, sys, json, os, math, base64, io
from PIL import Image, ImageDraw, ImageFont
year, src, mp, out = sys.argv[1:5]
assert not os.path.exists(out), "exists: " + out
h = open(src).read(); N = json.load(open(f"data_wide_{year}.json"))
D = json.loads(re.search(r'<script id="d" type="application/json">(.*?)</script>', h, re.S).group(1))
note = re.search(r'<div class="note">(.*?)</div>', h, re.S).group(1); title = re.search(r"<title>(.*?)</title>", h).group(1)
old = {k for k in D["groups"] if k != "__train"}
W, H = N["w"], N["h"]
# small-cluster keys are first-point coordinates and can differ by a hair between the live API and the cache: match those by nearest point
xy = lambda k: tuple(map(float, k[1:].split(",")))
mp_ = {k: k for k in old & set(N["groups"])}; lo_o = sorted(old - set(N["groups"])); lo_n = sorted(set(N["groups"]) - old)
assert len(lo_o) == len(lo_n) and all(k.startswith("~") for k in lo_o + lo_n), (lo_o, lo_n)
for k in lo_o:
    m = min(lo_n, key=lambda z: math.hypot(xy(z)[0]-xy(k)[0], xy(z)[1]-xy(k)[1])); assert math.hypot(xy(m)[0]-xy(k)[0], xy(m)[1]-xy(k)[1]) < .05, (k, m); mp_[k] = m; lo_n.remove(m)
for k in old: D["groups"][k]["dots"] = N["groups"][mp_[k]]["dots"]
im = Image.open(mp).convert("RGB")
if "__train" in D["groups"]:
    d0 = N["groups"]["Tokyo"]["dots"][0]; d1 = N["groups"]["Takayama"]["dots"][0]; p = (d0["x"]*W, d0["y"]*H); q = (d1["x"]*W, d1["y"]*H)
    c = ((p[0]+q[0])/2-(q[1]-p[1])*.12, (p[1]+q[1])/2+(q[0]-p[0])*.12); t = .42
    tx = (1-t)**2*p[0]+2*(1-t)*t*c[0]+t*t*q[0]; ty = (1-t)**2*p[1]+2*(1-t)*t*c[1]+t*t*q[1]
    D["groups"]["__train"]["dots"] = [dict(x=tx/W, y=ty/H, r=13)]
    dr = ImageDraw.Draw(im); r = 12; dr.ellipse([tx-r, ty-r, tx+r, ty+r], fill="#e67e22", outline="white", width=3)
    dr.text((tx+r+6, ty-14), "train", fill="#7a3d00", font=ImageFont.truetype("/System/Library/Fonts/Helvetica.ttc", 32))
D["w"], D["h"] = W, H
b = io.BytesIO(); im.save(b, "PNG"); png = base64.b64encode(b.getvalue()).decode()
blob = json.dumps(D).replace("</", "<\\/")
tp = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "trip_page_template.html")).read()
leg = re.search(r'<div class="leg">.*?</div>', tp, re.S).group(0)
tp = tp.replace(leg, '<div class="leg"><span class="d r"></span> Visited place (size = photo count) &nbsp; <span class="ln"></span> Route, in date order &nbsp; <span class="d o"></span> Orange dot = placed by hand (train) &nbsp; Tinted = prefecture visited</div>')
sents = [x.strip() for x in re.split(r"(?<=[.)]) (?=[A-Z])", note) if x.strip()]
notes = "".join("<li>" + x + "</li>" for x in sents if not x.startswith(("Dashed orange", "Thumbnails are", "Clicking one")))
tp = tp.replace('<div class="small">Dashed orange outline on a thumbnail = no GPS, placed by time. Thumbnails', '<div class="small">Dashed orange outline on a thumbnail = no GPS, placed by time. Thumbnails')
tp = tp.replace('style="--ar:AR__"', 'style="--ar:AR__;--cap:76vh"')
tp = tp.replace("PNG__", png).replace("TITLE__", title).replace("AR__", str(round(W/H, 4))).replace("NOTES__", notes)
tp = tp.replace("</script></body>", '</script><script id="d" type="application/json">' + blob + "</script></body>")
i = tp.index('<script>const D='); j = tp.index('<script id="d"'); k = tp.index("</script>", j)+9
tp = tp[:i]+tp[j:k]+tp[i:j]+tp[k:]
open(out, "w").write(tp); print(out, round(len(tp)/1e6, 1), "MB")
