#!/usr/bin/env python
"""Map + clickable page: '2026 10 11 Cruise to and Stay in US' (album '2026 10 - Virgin Cruise, Shippensburg, Dollywood').
Read-only. Photo list from album_survey/cache (no refetch); GETs only thumbnails not already on disk, one at a time.
usage: trip_2026_10.py VERSION   (e.g. v1) -> ~/Downloads/trip_2026_10_cruise_us_{map,interactive}_VERSION.{png,html}; refuses to overwrite.
Needs geo/ne_50m_admin_0_countries.geojson and ne_50m_admin_1_states_provinces.geojson (public Natural Earth, not committed)."""
import os, sys, json, math, io, base64, time, bisect, datetime as dtm, collections, requests
from PIL import Image, ImageDraw, ImageFont
HERE = os.path.dirname(os.path.abspath(__file__)); CA = os.path.join(HERE, "..", "album_survey", "cache")
VER = sys.argv[1]; TITLE = "2026 10 11 Cruise to and Stay in US"
DL = os.path.expanduser("~/Downloads"); PNG = f"{DL}/trip_2026_10_cruise_us_map_{VER}.png"; HTML = f"{DL}/trip_2026_10_cruise_us_interactive_{VER}.html"
for f in (PNG, HTML):
    if os.path.exists(f): sys.exit("exists, pick a new version: " + f)
THUMBDIRS = ["/private/tmp/claude-501/s/322409132559/scratchpad/thumbs2026", os.path.join(CA, "thumbs")]
NAME = "2026 10 - Virgin Cruise, Shippensburg, Dollywood"
al = [a for a in json.load(open(f"{CA}/albums.json")) if a["name"] == NAME][0]
S = {s["id"]: s for s in json.load(open(f"{CA}/assets.json"))}
P = sorted((S[i] for i in al["assetIds"] if i in S), key=lambda s: s["t"])
DROP = {("2026-10-27", "IMG_2166.PNG"), ("2026-10-31", "IMG_2190.PNG"), ("2026-11-02", "IMG_2199.PNG")}   # user: drop these 3 (no-GPS screenshots)
dropped = [s for s in P if (s["t"][:10], s["fn"]) in DROP]; assert len(dropped) == 3, dropped
P = [s for s in P if s not in dropped]
T = lambda s: dtm.datetime.fromisoformat(s["t"][:19])
# ---- place keys for geotagged photos
CITY = {"Barcelona": "Barcelona", "L'Hospitalet de Llobregat": "Barcelona", "Casablanca": "Casablanca", "Las Palmas de Gran Canaria": "Las Palmas",
        "Santa Cruz de Tenerife": "Tenerife", "Miami": "Miami", "Chambersburg": "Shippensburg / Chambersburg", "Shippensburg": "Shippensburg / Chambersburg",
        "Scotland": "Shippensburg / Chambersburg", "Guilford": "Shippensburg / Chambersburg", "Halfway": "Shippensburg / Chambersburg",
        "Marysville": "Harrisburg area", "Shiremanstown": "Harrisburg area", "Floris": "Floris VA (flight)", "Balfour": "Balfour NC",
        "Pigeon Forge": "Pigeon Forge / Sevierville", "Sevierville": "Pigeon Forge / Sevierville", "Charlotte": "Charlotte", "Belmont": "Charlotte", "Philadelphia": "Philadelphia"}
SEA = "At sea (Atlantic crossing)"
def key(s):
    if s["lat"] is None: return None
    if s["city"]: return CITY[s["city"]]
    assert s["lon"] < -40, s; return SEA
for s in P: s["k"] = key(s)
G = [s for s in P if s["k"]]
POS = {}
for k in {s["k"] for s in G}:
    m = [s for s in G if s["k"] == k]; POS[k] = (sum(s["lon"] for s in m)/len(m), sum(s["lat"] for s in m)/len(m))
# ---- place no-GPS photos: nearest geotagged within 6 h, else interpolate along the route by time
gt = [T(s) for s in G]; items = collections.defaultdict(list); sea_extra = {}
SEA_FROM, SEA_TO = dtm.datetime(2026, 10, 18, 14), dtm.datetime(2026, 10, 25, 0)
def nb(t):
    i = bisect.bisect(gt, t); c = [j for j in (i-1, i) if 0 <= j < len(G)]
    j = min(c, key=lambda j: abs(gt[j]-t)); return G[j], abs(gt[j]-t).total_seconds()/3600
for s in P:
    if s["k"]: items[s["k"]].append([s["id"], s["t"][:19], s["type"], 0, 0]); continue
    t = T(s); n, gap = nb(t)
    if SEA_FROM <= t <= SEA_TO: items[SEA].append([s["id"], s["t"][:19], s["type"], 1, round(gap, 1)])
    elif gap <= 6: items[n["k"]].append([s["id"], s["t"][:19], s["type"], 1, round(gap, 1)])
    else:   # sea day between two ports: interpolate by time between previous and next geotagged photo
        i = bisect.bisect(gt, t); a, b = G[i-1], G[i]; f = (t-gt[i-1]).total_seconds()/(gt[i]-gt[i-1]).total_seconds()
        d = s["t"][:10]; kk = f"At sea, {dtm.date.fromisoformat(d).strftime('%b')} {dtm.date.fromisoformat(d).day}"
        sea_extra.setdefault(kk, (POS[a["k"]][0]+f*(POS[b["k"]][0]-POS[a["k"]][0]), POS[a["k"]][1]+f*(POS[b["k"]][1]-POS[a["k"]][1]), []))[2].append(s)
        items[kk].append([s["id"], s["t"][:19], s["type"], 1, round(gap, 1)])
for kk, (lo, la, _) in sea_extra.items(): POS[kk] = (lo, la)
# ---- geometry
cj = json.load(open(f"{HERE}/geo/ne_50m_admin_0_countries.geojson")); sj = json.load(open(f"{HERE}/geo/ne_50m_admin_1_states_provinces.geojson"))
def polys(g): return g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
def inpoly(x, y, ring):
    c = False; j = len(ring)-1
    for i in range(len(ring)):
        xi, yi = ring[i][:2]; xj, yj = ring[j][:2]
        if (yi > y) != (yj > y) and x < (xj-xi)*(y-yi)/(yj-yi)+xi: c = not c
        j = i
    return c
def hit(f): return any(inpoly(lo, la, p[0]) for p in polys(f["geometry"]) for k, (lo, la) in POS.items() if k not in sea_extra and k != SEA)
vis_c = {f["properties"]["NAME"] for f in cj["features"] if hit(f)}
vis_s = {f["properties"]["name"] for f in sj["features"] if f["properties"]["admin"] == "United States of America" and hit(f)}
for f in sj["features"]:   # Floris VA / Balfour NC / Pigeon Forge TN are in POS, so covered; print what got tinted
    pass
vis_s.add("Florida")   # Miami sits just off the 50m coastline, so the point test misses it
print("visited countries", sorted(vis_c), "states", sorted(vis_s))
SS = 2; W, H = 2400, 1110
PA_ = dict(lo0=-49, lo1=6, la0=23.5, la1=44, x=880, y=170, w=1480)
PB_ = dict(lo0=-89.5, lo1=-72, la0=24.5, la1=41.5, x=40, y=170, w=800)
for p in (PA_, PB_):
    kx = math.cos(math.radians((p["la0"]+p["la1"])/2)); p["kx"] = kx; p["sc"] = p["w"]/((p["lo1"]-p["lo0"])*kx); p["h"] = int((p["la1"]-p["la0"])*p["sc"])
def prj(p, lo, la): return (p["x"]+(lo-p["lo0"])*p["kx"]*p["sc"], p["y"]+(p["la1"]-la)*p["sc"])
def which(lo, la): return PB_ if -90 < lo < -72 else PA_
im = Image.new("RGB", (W*SS, H*SS), "#eef2f5"); d = ImageDraw.Draw(im)
def panel(p, states):
    d.rectangle([p["x"]*SS, p["y"]*SS, (p["x"]+p["w"])*SS, (p["y"]+p["h"])*SS], fill="#dfeaf2", outline="#9fb3c2", width=2*SS)
    sub = Image.new("RGB", (p["w"]*SS, p["h"]*SS), "#dfeaf2"); sd = ImageDraw.Draw(sub)
    def draw(feats, name, vis, skip=None):
        for f in feats:
            nm = name(f)
            if skip and skip(f): continue
            v = nm in vis
            for pg in polys(f["geometry"]):
                for ri, ring in enumerate(pg):
                    xy = [((prj(p, x, y)[0]-p["x"])*SS, (prj(p, x, y)[1]-p["y"])*SS) for x, y, *_ in ring]
                    if max(q[0] for q in xy) < 0 or min(q[0] for q in xy) > p["w"]*SS or max(q[1] for q in xy) < 0 or min(q[1] for q in xy) > p["h"]*SS: continue
                    sd.polygon(xy, fill=("#f4e3b0" if v else "#f1efe9") if ri == 0 else "#dfeaf2", outline="#c9a85a" if v else "#b9b2a3")
    draw(cj["features"], lambda f: f["properties"]["NAME"], vis_c if not states else set(), None)
    if states: draw([f for f in sj["features"] if f["properties"]["admin"] == "United States of America"], lambda f: f["properties"]["name"], vis_s)
    im.paste(sub, (p["x"]*SS, p["y"]*SS))
panel(PA_, False); panel(PB_, True)
F = "/System/Library/Fonts/Helvetica.ttc"; fo = lambda s: ImageFont.truetype(F, int(s*SS))
def xy(k): lo, la = POS[k]; x, y = prj(which(lo, la), lo, la); return x*SS, y*SS
RED = "#a93226"
def dash(path):
    cum = 0
    for u in range(len(path)-1):
        if (cum/SS) % 22 < 13: d.line([path[u], path[u+1]], fill=RED, width=3*SS)
        cum += math.hypot(path[u+1][0]-path[u][0], path[u+1][1]-path[u][1])
def arrowhead(a, b):
    ang = math.atan2(b[1]-a[1], b[0]-a[0]); L = 13*SS
    d.polygon([b, (b[0]-L*math.cos(ang-.45), b[1]-L*math.sin(ang-.45)), (b[0]-L*math.cos(ang+.45), b[1]-L*math.sin(ang+.45))], fill=RED)
def seg(p, q, off=0.1):
    mx, my = (p[0]+q[0])/2, (p[1]+q[1])/2; dx, dy = q[0]-p[0], q[1]-p[1]; L = math.hypot(dx, dy) or 1
    c = (mx-dy/L*off*L, my+dx/L*off*L)
    path = [((1-t)**2*p[0]+2*(1-t)*t*c[0]+t*t*q[0], (1-t)**2*p[1]+2*(1-t)*t*c[1]+t*t*q[1]) for t in [i/60 for i in range(61)]]
    dash(path); arrowhead(path[34], path[38])
ROUTE = ["Barcelona", "At sea, Oct 12", "Casablanca", "At sea, Oct 14", "Las Palmas", "Tenerife", SEA]
ROUTE = [r for r in ROUTE if r in POS]
for a, b in zip(ROUTE, ROUTE[1:]): seg(xy(a), xy(b), 0.06)
# user: Nov 7 flew PA -> Charlotte (Floris VA photo = flight), drove Charlotte -> Pigeon Forge via Balfour NC, back to Charlotte Nov 9, then Philadelphia
ROUTE_B = ["Miami", "Shippensburg / Chambersburg", "Floris VA (flight)", "Charlotte", "Balfour NC", "Pigeon Forge / Sevierville", "Charlotte", "Philadelphia"]
for a, b in zip(ROUTE_B, ROUTE_B[1:]): seg(xy(a), xy(b), 0.03)
# Atlantic crossing: out of panel A, into panel B
sx, sy = xy(SEA); lx = PA_["x"]*SS; mx_, my_ = xy("Miami"); rx = (PB_["x"]+PB_["w"])*SS
def line(p, q, n=80): return [(p[0]+(q[0]-p[0])*i/n, p[1]+(q[1]-p[1])*i/n) for i in range(n+1)]
dash(line((sx-14*SS, sy), (lx+6*SS, sy))); arrowhead((lx+70*SS, sy), (lx+6*SS, sy))
dash(line((rx-6*SS, my_), (mx_+14*SS, my_))); arrowhead((mx_+70*SS, my_), (mx_+14*SS, my_))
d.text((lx+14*SS, sy+34*SS), "Atlantic crossing continues west to Miami (Oct 25)", font=fo(16), fill="#444", stroke_width=SS, stroke_fill="white")
d.text((mx_+70*SS, my_+10*SS), "from the Atlantic", font=fo(16), fill="#444", stroke_width=SS, stroke_fill="white")
# dots
cnt = {k: len(v) for k, v in items.items()}
def rad(k): return 5+math.sqrt(cnt[k])*1.6
for k in POS:
    x, y = xy(k); r = rad(k)*SS
    d.ellipse([x-r, y-r, x+r, y+r], fill="#c0392b" if k not in sea_extra else "#e67e22", outline="white", width=2*SS)
def datelabel(dates):
    ds = sorted(dtm.date.fromisoformat(x) for x in dates); runs = []
    for z in ds:
        if runs and (z-runs[-1][1]).days <= 1: runs[-1][1] = z
        else: runs.append([z, z])
    def one(r):
        a, b = r; f = lambda z: z.strftime("%b ")+str(z.day)
        if a == b: return f(a)
        return f"{a.strftime('%b')} {a.day} - {b.day}" if a.month == b.month else f(a)+" - "+f(b)
    p = [one(r) for r in runs]; return p[0] if len(p) == 1 else ", ".join(p[:-1])+" & "+p[-1]
LAB = {"Barcelona": (1, 0), "Casablanca": (1, 0), "Las Palmas": (1, 14), "Tenerife": (-1, 30), SEA: (1, -30), "Miami": (-1, -4),
       "Shippensburg / Chambersburg": (-1, 0), "Pigeon Forge / Sevierville": (-1, -6), "Charlotte": (1, 0), "Philadelphia": (1, 14), "Harrisburg area": (1, -22), "Floris VA (flight)": (1, 0), "Balfour NC": (-1, 0)}
LABEL_DATES = {}
for k in POS:
    if k in sea_extra: continue
    use = [s for s in P if (s["k"] == k)] if k != SEA else [s for s in P if SEA_FROM <= T(s) <= SEA_TO]
    LABEL_DATES[k] = sorted({s["t"][:10] for s in use})
LABEL_DATES["Charlotte"] = sorted(set(LABEL_DATES["Charlotte"]) | {"2026-11-07"})   # user: arrived Nov 7 (no photos that day)
for k in POS:
    if k in sea_extra: continue
    x, y = xy(k); r = (rad(k)+3)*SS; sd, dy = LAB.get(k, (1, 0)); t = k; sub = datelabel(LABEL_DATES[k]); sub = sub + ("" if k == SEA else "")
    small = cnt[k] < 3 and k != SEA
    fs = 15 if small else 20
    w = max(d.textlength(t, font=fo(fs)), d.textlength(sub, font=fo(fs-5)))
    tx = x+r+4*SS if sd > 0 else x-r-w-4*SS
    d.text((tx, y+(dy-fs*.8)*SS), t, font=fo(fs), fill="#222", stroke_width=SS, stroke_fill="white")
    d.text((tx, y+(dy+fs*.3)*SS), sub, font=fo(fs-5), fill="#666", stroke_width=SS, stroke_fill="white")
ng = sum(1 for s in P if s["k"]); npl = sum(1 for k in items for it in items[k] if it[3])
d.text((40*SS, 28*SS), TITLE, font=fo(54), fill="#222")
d.text((42*SS, 92*SS), f"{P[0]['t'][:10]} to {P[-1]['t'][:10]}   -   {ng} geotagged photos + {npl} placed by time   -   dot size = photo count", font=fo(20), fill="#555")
d.text((42*SS, 122*SS), "Left: Miami, Pennsylvania, Tennessee, Charlotte, Philadelphia.  Right: cruise Barcelona - Casablanca - Canaries, then across the Atlantic (arrow leads west to Miami).", font=fo(16), fill="#777")
NOTES = ["Nov 7: flew Pennsylvania to Charlotte (the Floris, VA photo at 07:31 is on that leg), then drove to Pigeon Forge via Balfour, NC. Back in Charlotte Nov 9. Charlotte has no photos on Nov 7; that date comes from you.",
 "Orange dots = no GPS, placed by time along the route (approximate). Other no-GPS photos go to the nearest geotagged place in time.",
 "Atlantic crossing: the Oct 20-22 GPS fixes are identical for two days (31.18 N, 44.5 W), so the ship's real track is unknown. 'Oct 18 - 24' assumes the ship left Tenerife after 14:00 on Oct 18.",
 "Pennsylvania, Oct 24 - Nov 7: of the 162 iPhone file numbers IMG_2084 to IMG_2245, 111 are in neither Immich nor iCloud (Photos on the Mac), including one run of 51 (IMG_2109 to IMG_2159), so they were probably deleted on the phone. Two hidden iCloud photos (IMG_2219, IMG_2220, Nov 5) are not in Immich.",
 "Dropped at your request: 3 no-GPS screenshots (Oct 27, Oct 31, Nov 2)."]
im.resize((W, H), Image.LANCZOS).save(PNG); print(PNG)
# ---- data for interactive page
groups = {}
for k in items:
    x, y = xy(k); groups[k] = dict(name=k if k not in sea_extra else k+" (no GPS, placed by time)", dots=[dict(x=x/SS/W, y=y/SS/H, r=rad(k)+5)], items=sorted(items[k], key=lambda i: i[1]))
D = dict(w=W, h=H, start=P[0]["t"][:10], end=P[-1]["t"][:10], n=ng, placed=npl, unplaced=0, groups=groups)
key_ = open(os.path.expanduser("~/.config/immich/tools.key")).read().strip(); BASE = "http://workbenchunix:2283"; sess = requests.Session(); sess.headers["x-api-key"] = key_
def thumb(i):
    raw = None
    for td in THUMBDIRS:
        f = f"{td}/{i}.img"
        if os.path.exists(f): raw = open(f, "rb").read(); break
    if raw is None:
        r = sess.get(f"{BASE}/api/assets/{i}/thumbnail", params={"size": "thumbnail"}, timeout=60); r.raise_for_status(); raw = r.content
        os.makedirs(THUMBDIRS[0], exist_ok=True); open(f"{THUMBDIRS[0]}/{i}.img", "wb").write(raw); time.sleep(.15)
    t = Image.open(io.BytesIO(raw)).convert("RGB"); t.thumbnail((240, 240)); b = io.BytesIO(); t.save(b, "JPEG", quality=72); return base64.b64encode(b.getvalue()).decode()
ids = [it[0] for g in groups.values() for it in g["items"]]
th = {i: thumb(i) for i in ids}; print("thumbs", len(th))
payload = dict(D, thumbs=th, immich=BASE)
png = base64.b64encode(open(PNG, "rb").read()).decode()
html = open(os.path.join(HERE, "trip_page_template.html")).read()
import html as _h
notes_html = "".join("<li>"+_h.escape(n)+"</li>" for n in NOTES)
html = html.replace("PNG__", png).replace("TITLE__", TITLE).replace("AR__", str(round(W/H, 4))).replace("NOTES__", notes_html)
html = html.replace("</script></body>", '</script><script id="d" type="application/json">'+json.dumps(payload).replace("</", "<\\/")+"</script></body>")
i = html.index('<script>const D='); j = html.index('<script id="d"'); k = html.index("</script>", j)+9
html = html[:i]+html[j:k]+html[i:j]+html[k:]
open(HTML, "w").write(html); print(HTML, round(len(html)/1e6, 1), "MB")
