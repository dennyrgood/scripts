#!/usr/bin/env python
"""Calendar-first report: new timestamped CSV + HTML in ~/Downloads (refuses to overwrite). Thumbnails cached in cache/thumbs/."""
import json, os, csv, base64, time, html, datetime as dt, requests
HERE = os.path.dirname(os.path.abspath(__file__)); CA = os.path.join(HERE, "cache"); TH = os.path.join(CA, "thumbs"); os.makedirs(TH, exist_ok=True)
KEY = open(os.path.expanduser("~/.config/immich/tools.key")).read().strip()
W = json.load(open(f"{CA}/calwin.json")); an = json.load(open(f"{CA}/analysis.json")); S = {s["id"]: s for s in json.load(open(f"{CA}/assets.json"))}
stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S"); DL = os.path.expanduser("~/Downloads")
def newpath(n):
    p = os.path.join(DL, n); assert not os.path.exists(p), p; return p
p1 = newpath(f"immich_calendar_first_candidates_{stamp}.csv"); p2 = newpath(f"immich_calendar_first_candidates_{stamp}.html")
# photo-only events (not trips) that do not fall inside any calendar-first window that has photos
spans = [(w["start"], w["end"]) for w in W]
for w in W: w["type"] = "trip"
for c in an["cands"]:
    if c["kind"] == "trip": continue
    if any(a <= c["end"] and b >= c["start"] for a, b in spans): continue
    W.append({"type": c["kind"], "start": c["start"], "end": c["end"], "days": c["days"], "source": "photos only", "calendar_titles": "", "photos": c["photos"], "unalbumed": c["unalbumed"],
        "in_other_album": c["in_other_album"], "pct_in_album": c["pct_in_album"], "gps": c["gps"], "no_gps": c["no_gps"], "camera_no_gps": c["camera_no_gps"],
        "camera_no_gps_pm1day": c["camera_no_gps_pm1day"], "places": c["places"], "countries": "", "cameras": c["cameras"], "status": c["status"],
        "albums_holding_these": c["albums_holding_these"], "nearby_albums": c["nearby_albums"], "worth_review": c["unalbumed"] >= 15 and c["pct_in_album"] < 70,
        "ids": c["ids"], "unal_ids": c["unal_ids"], "n_cruise": 0, "n_trip_events": 0, "n_flights": 0, "n_trains": 0})
for w in W:
    w["suspect_date"] = "Jan 1 (scan/default date?)" if w["start"][5:] == "01-01" or w["end"][5:] == "01-01" else ""
    t = w["calendar_titles"].split(" | ")[0].split(";")[0].strip()
    w["suggested_name"] = (f'{w["start"][:4]} {w["start"][5:7]} - {t}' if t and w["source"] != "photos only" else "")
W.sort(key=lambda w: -w["photos"])
for i, w in enumerate(W, 1): w["rank"] = i
cols = ["rank", "type", "start", "end", "days", "source", "calendar_titles", "suggested_name", "n_cruise", "n_trip_events", "n_flights", "n_trains", "photos", "unalbumed", "in_other_album", "pct_in_album", "gps", "no_gps", "camera_no_gps", "camera_no_gps_pm1day", "places", "countries", "cameras", "status", "worth_review", "albums_holding_these", "nearby_albums", "suspect_date"]
with open(p1, "w", newline="") as f:
    cw = csv.DictWriter(f, cols, extrasaction="ignore"); cw.writeheader(); cw.writerows(W)
def thumb(i):
    p = os.path.join(TH, i + ".img")
    if not os.path.exists(p):
        r = requests.get(f"http://workbenchunix:2283/api/assets/{i}/thumbnail?size=thumbnail", headers={"x-api-key": KEY}, timeout=60)
        if r.status_code != 200: return None
        open(p, "wb").write(r.content); time.sleep(0.1)
    b = open(p, "rb").read(); mime = "image/webp" if b[:4] == b"RIFF" else "image/jpeg"
    return f"data:{mime};base64," + base64.b64encode(b).decode()
def samples(c, n=4):
    ids = [i for i in c["unal_ids"] if S[i]["type"] == "IMAGE"] or c["unal_ids"] or c["ids"]
    ids = sorted(ids, key=lambda i: S[i]["t"])
    return ids if len(ids) <= n else [ids[int(k*(len(ids)-1)/(n-1))] for k in range(n)]
rows = []
for c in W:
    if not c["worth_review"]: continue
    th = "".join(f'<a href="http://workbenchunix:2283/photos/{i}" target="_blank"><img src="{u}" title="{S[i]["t"][:16]}"></a>' for i in samples(c) if (u := thumb(i)))
    cal = (f'<br>calendar: {html.escape(c["calendar_titles"])} &middot; {c["n_cruise"]} cruise, {c["n_trip_events"]} trip, {c["n_flights"]} flight, {c["n_trains"]} train entries' if c["source"] != "photos only" else "")
    sug = f'<br>suggested name: <b>{html.escape(c["suggested_name"])}</b>' if c["suggested_name"] else ""
    rows.append(f'''<div class="c"><div class="h"><b>#{c["rank"]} {c["type"]}</b> {c["start"]} &rarr; {c["end"]} ({c["days"]} d) &middot; <b>{c["photos"]}</b> photos, <b>{c["unalbumed"]}</b> in no album &middot; <i>{c["status"]}</i> &middot; source: {c["source"]} {("&middot; <span class=w>" + html.escape(c["suspect_date"]) + "</span>") if c["suspect_date"] else ""}</div>
<div class="m">{html.escape(c["places"])}{cal}{sug}<br>no-GPS {c["no_gps"]} (camera no-GPS {c["camera_no_gps"]}, &plusmn;1 day {c["camera_no_gps_pm1day"]}) &middot; GPS {c["gps"]} &middot; in other albums {c["in_other_album"]} ({c["pct_in_album"]}%) &middot; cameras: {html.escape(c["cameras"] or "-")}<br>holding album(s): {html.escape(c["albums_holding_these"] or "-")}<br>nearby album(s): {html.escape(c["nearby_albums"] or "-")}</div><div class="t">{th}</div></div>''')
open(p2, "w").write(f'''<!doctype html><meta charset=utf-8><title>Immich album candidates (calendar first)</title><style>
body{{font:14px system-ui;margin:20px;max-width:1100px}}.c{{border:1px solid #ccc;border-radius:8px;padding:10px;margin:10px 0}}.m{{color:#444;margin:4px 0 8px}}
.t img{{height:150px;margin-right:6px;border-radius:4px}}.w{{color:#b60}}</style>
<h1>Candidate albums, calendar windows first ({len(rows)} to review of {len(W)})</h1>
<p>Windows = calendar cruises, trips, flights and trains (all 4 calendars; Family and In Planning had no matching entries) joined with photo away-days; adjacent entries within 1 day are merged, so one window can bundle several trips. Review set: at least 10 photos in no album (15 for photo-only events) and under 70% already in an album. Ranked by total photos. Thumbnails sample photos in no album; click opens Immich (Tailscale). Generated {stamp}. Read-only.</p>
{"".join(rows)}''')
print(p1, p2, sep="\n"); print("rows", len(rows), "of", len(W), "html MB", round(os.path.getsize(p2)/1e6, 1))
