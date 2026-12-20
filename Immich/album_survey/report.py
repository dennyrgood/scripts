#!/usr/bin/env python
"""Write 2 CSVs + 1 HTML to ~/Downloads (new timestamped names, refuses to overwrite). Thumbnails fetched read-only, cached in cache/thumbs/."""
import json, os, csv, base64, time, html, datetime as dt, requests
HERE = os.path.dirname(os.path.abspath(__file__)); CA = os.path.join(HERE, "cache"); TH = os.path.join(CA, "thumbs")
os.makedirs(TH, exist_ok=True)
KEY = open(os.path.expanduser("~/.config/immich/tools.key")).read().strip()
D = json.load(open(f"{CA}/analysis.json")); S = {s["id"]: s for s in json.load(open(f"{CA}/assets.json"))}
stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S"); DL = os.path.expanduser("~/Downloads")
def newpath(n):
    p = os.path.join(DL, n)
    assert not os.path.exists(p), p
    return p
p1 = newpath(f"immich_album_inventory_{stamp}.csv"); p2 = newpath(f"immich_album_candidates_{stamp}.csv"); p3 = newpath(f"immich_album_candidates_{stamp}.html")

for c in D["cands"]:
    c["worth_review"] = c["unalbumed"] >= 15 and c["pct_in_album"] < 70
    c["suspect_date"] = "Jan 1 (scan/default date?)" if c["start"][5:] == "01-01" or c["end"][5:] == "01-01" else ""
cands = D["cands"]
cols = ["name", "count", "first", "last", "p5", "p95", "span_days", "span95_days", "gps_share", "countries", "cities", "cameras", "camera_nogps", "videos", "shared", "flags"]
with open(p1, "w", newline="") as f:
    w = csv.DictWriter(f, cols, extrasaction="ignore"); w.writeheader(); w.writerows(sorted(D["albums"], key=lambda r: r["first"]))
cc = ["rank", "kind", "start", "end", "days", "photos", "unalbumed", "in_other_album", "pct_in_album", "gps", "no_gps", "camera_no_gps", "camera_no_gps_pm1day", "places", "cameras", "status", "worth_review", "albums_holding_these", "nearby_albums", "suspect_date"]
with open(p2, "w", newline="") as f:
    w = csv.DictWriter(f, cc, extrasaction="ignore"); w.writeheader()
    for i, c in enumerate(cands, 1): c["rank"] = i; w.writerow(c)

def thumb(i):
    p = os.path.join(TH, i + ".img")
    if not os.path.exists(p):
        r = requests.get(f"http://workbenchunix:2283/api/assets/{i}/thumbnail?size=thumbnail", headers={"x-api-key": KEY}, timeout=60)
        if r.status_code != 200: return None
        open(p, "wb").write(r.content); time.sleep(0.1)
    b = open(p, "rb").read()
    mime = "image/webp" if b[:4] == b"RIFF" else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(b).decode()
def samples(c, n=4):
    ids = [i for i in c["unal_ids"] if S[i]["type"] == "IMAGE"] or c["unal_ids"] or c["ids"]
    ids = sorted(ids, key=lambda i: S[i]["t"])
    if len(ids) <= n: return ids
    return [ids[int(k*(len(ids)-1)/(n-1))] for k in range(n)]
rows = []
for c in cands:
    if not c["worth_review"]: continue
    th = "".join(f'<a href="http://workbenchunix:2283/photos/{i}" target="_blank"><img src="{u}" title="{S[i]["t"][:16]}"></a>' for i in samples(c) if (u := thumb(i)))
    rows.append(f'''<div class="c"><div class="h"><b>#{c["rank"]} {c["kind"]}</b> {c["start"]} &rarr; {c["end"]} ({c["days"]} d) &middot; <b>{c["photos"]}</b> photos, <b>{c["unalbumed"]}</b> in no album &middot; <i>{c["status"]}</i> {("&middot; <span class=w>" + html.escape(c["suspect_date"]) + "</span>") if c["suspect_date"] else ""}</div>
<div class="m">{html.escape(c["places"])}<br>no-GPS {c["no_gps"]} (camera no-GPS {c["camera_no_gps"]}, &plusmn;1 day {c["camera_no_gps_pm1day"]}) &middot; GPS {c["gps"]} &middot; in other albums {c["in_other_album"]} ({c["pct_in_album"]}%) &middot; cameras: {html.escape(c["cameras"] or "-")}<br>holding album(s): {html.escape(c["albums_holding_these"] or "-")}<br>nearby album(s): {html.escape(c["nearby_albums"] or "-")}</div><div class="t">{th}</div></div>''')
open(p3, "w").write(f'''<!doctype html><meta charset=utf-8><title>Immich album candidates</title><style>
body{{font:14px system-ui;margin:20px;max-width:1100px}}.c{{border:1px solid #ccc;border-radius:8px;padding:10px;margin:10px 0}}.m{{color:#444;margin:4px 0 8px}}
.t img{{height:150px;margin-right:6px;border-radius:4px}}.w{{color:#b60}}</style>
<h1>Candidate albums not in Immich yet ({len(rows)} to review of {len(cands)} detected)</h1>
<p>Review set = at least 15 photos in no album and under 70% already in an album. Ranked by total photos. Thumbnails are samples of photos in no album; click opens Immich (needs Tailscale). Generated {stamp}. Read-only survey.</p>
{"".join(rows)}''')
print(p1, p2, p3, sep="\n"); print("review rows", len(rows), "html MB", round(os.path.getsize(p3)/1e6, 1))
