#!/usr/bin/env python
"""Offline. Calendar-first trip windows: calendar trips/cruises/flights/trains (+ photo away-runs from analysis.json) are unioned
into windows (gap <= 1 day); photos are then counted per window. Writes cache/calwin.json."""
import json, os, re, datetime as dt, collections as C, statistics as st
HERE = os.path.dirname(os.path.abspath(__file__)); CA = os.path.join(HERE, "cache")
S = json.load(open(f"{CA}/assets.json")); Al = json.load(open(f"{CA}/albums.json")); cal = json.load(open(f"{CA}/calendar.json")); an = json.load(open(f"{CA}/analysis.json"))
D = dt.date.fromisoformat; one = dt.timedelta(days=1)
alb_of = C.defaultdict(list)
for a in Al:
    for i in a["assetIds"]: alb_of[i].append(a["name"])
for s in S: s["day"] = s["t"][:10]; s["inal"] = s["id"] in alb_of
byday = C.defaultdict(list)
for s in S: byday[s["day"]].append(s)
PHONE = re.compile(r"apple|iphone|samsung|google|pixel|huawei|oneplus|motorola|xiaomi", re.I)
def is_camera(s): mk = (s["make"] or "") + " " + (s["model"] or ""); return bool(s["make"] or s["model"]) and not PHONE.search(mk)

FLIGHT = re.compile(r"\bflights?\b|\b(AA|KL|UA|HV|EI|DL|WN|B6|VX|AF|BA|EJU|IB|MSC)\s?\d{2,4}\b|\b[A-Z]{3}\s?(-|to)\s?[A-Z]{3}\b", re.I)
TRAIN = re.compile(r"\btrain\b|\bNS train", re.I)
CRUISE = re.compile(r"cruise", re.I)
TRIP = re.compile(r"\btrip\b|vacation|honeymoon|disney|\bvisit(s|ing)?\b|reunion|wedding|hotel|reservation at|hop on", re.I)
SKIP = re.compile(r"cancel|^x\b|^x -|\bidea|pay ?off|\bpay\b|check ?in|book |order|agenda|\blist\b|remind|http|add virgin|dining|restaurant|passed away|doctor|dr |clinic|bring back|stuff to take|check bulge|eli trip|pancake|night cruise|cruising|dark|^(get|buy|schedule|take|load|bring|print|renew)\\b|take me", re.I)
def lastday(e):
    if e["allday"]: return max(D(e["start"]), D(e["end"])-one)
    return max(D(e["start"]), D(e["end"]))
iv = []   # (start,end,kind,label,source)
for e in cal:
    t = e["summary"]
    if SKIP.search(t) and not (FLIGHT.search(t) and not re.search(r"cancel|^x\b|^x -|check ?in", t, re.I)): continue
    s0, s1 = D(e["start"]), lastday(e); n = (s1-s0).days+1
    if CRUISE.search(t) and n >= 3: kind = "cruise"
    elif FLIGHT.search(t) and n <= 3: kind = "flight"
    elif TRAIN.search(t): kind = "train"
    elif TRIP.search(t) and 3 <= n <= 45: kind = "trip"
    else: continue
    if n > 60: continue
    iv.append((s0, s1, kind, t.strip()[:80], "calendar"))
for c in an["cands"]:
    if c["kind"] == "trip": iv.append((D(c["start"]), D(c["end"]), "photos", "", "photos"))
iv.sort(key=lambda x: (x[0], x[1]))
wins = []
for a in iv:
    if wins and a[0] <= wins[-1]["end"] + one:
        w = wins[-1]; w["end"] = max(w["end"], a[1]); w["iv"].append(a)
    else: wins.append({"start": a[0], "end": a[1], "iv": [a]})

def top(cnt, n=3): return "; ".join(f"{k} ({v})" for k, v in cnt.most_common(n))
albums = an["albums"]; out = []
for w in wins:
    d0, d1 = w["start"].isoformat(), w["end"].isoformat()
    A = []; d = w["start"]
    while d <= w["end"]: A += byday.get(d.isoformat(), []); d += one
    kinds = C.Counter(k for _, _, k, _, _ in w["iv"])
    cal_iv = [x for x in w["iv"] if x[4] == "calendar"]
    if not A and not cal_iv: continue
    un = [x for x in A if not x["inal"]]; gps = [x for x in A if x["lat"] is not None]; ng = [x for x in A if x["lat"] is None]
    cnt = C.Counter(n for x in A for n in alb_of.get(x["id"], []))
    near = [r["name"] for r in albums if r["count"] and r["p5"] and D(r["p5"]) <= w["end"]+3*one and D(r["p95"]) >= w["start"]-3*one and r["span95_days"] <= 60]
    pad0, pad1 = (w["start"]-one).isoformat(), (w["end"]+one).isoformat()
    titles = [x[3] for x in sorted(cal_iv, key=lambda x: ({"cruise": 0, "trip": 1, "train": 2, "flight": 3}.get(x[2], 4), x[0])) if x[2] in ("cruise", "trip", "train")][:3]
    flights = [x for x in cal_iv if x[2] == "flight"]
    # home-looking trip? flights only and photos only in home area is still reported (calendar says travel)
    share = (len(A)-len(un))/len(A) if A else 0
    src = "calendar+photos" if cal_iv and kinds.get("photos") else ("calendar" if cal_iv else "photos only")
    out.append({"start": d0, "end": d1, "days": (w["end"]-w["start"]).days+1, "source": src,
        "calendar_titles": " | ".join(titles) or ("; ".join(x[3] for x in flights[:2])),
        "n_cruise": kinds.get("cruise", 0), "n_trip_events": kinds.get("trip", 0), "n_flights": kinds.get("flight", 0), "n_trains": kinds.get("train", 0),
        "photos": len(A), "unalbumed": len(un), "in_other_album": len(A)-len(un), "pct_in_album": round(100*share),
        "gps": len(gps), "no_gps": len(ng), "camera_no_gps": sum(is_camera(x) for x in ng),
        "camera_no_gps_pm1day": sum(1 for p in [pad0] for dd in [0] for x in S if x["lat"] is None and is_camera(x) and pad0 <= x["day"] <= pad1),
        "places": top(C.Counter(x["city"] or x["country"] for x in gps if (x["city"] or x["country"])), 5),
        "countries": top(C.Counter(x["country"] for x in gps if x["country"]), 3),
        "cameras": top(C.Counter(x["model"] for x in A if x["model"]), 3),
        "albums_holding_these": "; ".join(f"{n} ({c})" for n, c in cnt.most_common(3)), "nearby_albums": "; ".join(near[:5]),
        "status": "uncovered" if share < .2 else ("partly covered" if share < .7 else "mostly in albums"),
        "worth_review": len(un) >= 10 and share < .7, "ids": [x["id"] for x in A], "unal_ids": [x["id"] for x in un]})
out.sort(key=lambda c: -c["photos"])
json.dump(out, open(f"{CA}/calwin.json", "w"))
print(len(wins), "windows;", len(out), "kept;", sum(o["worth_review"] for o in out), "worth review;", C.Counter(o["source"] for o in out))
print("flights/trains/cruises/trip events used:", C.Counter(k for w in wins for _, _, k, _, s in w["iv"] if s == "calendar"))
for o in sorted([x for x in out if x["worth_review"]], key=lambda c: -c["unalbumed"])[:40]:
    print(o["start"], o["end"], f'{o["days"]}d', o["source"][:8], "un", o["unalbumed"], "/", o["photos"], f'{o["pct_in_album"]}%', "|", o["calendar_titles"][:60], "|", o["countries"][:40])
