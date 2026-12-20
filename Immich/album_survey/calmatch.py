#!/usr/bin/env python
"""Offline: join cache/calendar.json to photo data. Writes cache/calmatch.json; prints calendar-driven candidates."""
import json, os, re, datetime as dt, collections as C
HERE = os.path.dirname(os.path.abspath(__file__)); CA = os.path.join(HERE, "cache")
S = json.load(open(f"{CA}/assets.json")); Al = json.load(open(f"{CA}/albums.json")); cal = json.load(open(f"{CA}/calendar.json")); an = json.load(open(f"{CA}/analysis.json"))
inal = {i for a in Al for i in a["assetIds"]}; D = dt.date.fromisoformat
KW = re.compile(r"cruise|trip|visit|vacation|honeymoon|disney|wedding|reunion|holiday|travel|flight to|->|\bto [A-Z]", re.I)
BAD = re.compile(r"cancel|^x\b|^x -|\bidea|pay|payoff|check in|book|order|agenda|list|remind|http", re.I)
def span(e): return (D(e["end"])-D(e["start"])).days if e["allday"] else max(1, (D(e["end"])-D(e["start"])).days+1)
day = C.defaultdict(list)
for s in S: day[s["t"][:10]].append(s)
def assets_in(a, b):
    out = []; d = D(a)
    while d <= D(b): out += day.get(d.isoformat(), []); d += dt.timedelta(days=1)
    return out
span_ev = [e for e in cal if 3 <= span(e) <= 40 and not BAD.search(e["summary"])]
cands = an["cands"]
res = []
for e in span_ev:
    last = (D(e["end"])-dt.timedelta(days=1)).isoformat() if e["allday"] else e["end"]
    if last < e["start"]: last = e["start"]
    A = assets_in(e["start"], last)
    un = [x for x in A if x["id"] not in inal]
    if len(un) < 10: continue
    ov = [c for c in cands if c["start"] <= last and c["end"] >= e["start"]]
    res.append({"event": e["summary"], "start": e["start"], "end": last, "photos": len(A), "unalbumed": len(un),
        "gps": sum(x["lat"] is not None for x in A), "pct_in_album": round(100*(len(A)-len(un))/len(A)),
        "overlaps_candidate": "; ".join(f'{c["start"]}..{c["end"]} ({c["kind"]},{c["photos"]})' for c in ov),
        "places": "; ".join(f"{k} ({v})" for k, v in C.Counter(x["city"] or x["country"] for x in A if x["lat"] is not None and (x["city"] or x["country"])).most_common(4))})
res.sort(key=lambda r: -r["unalbumed"])
json.dump(res, open(f"{CA}/calmatch.json", "w"))
print(len(span_ev), "calendar span events;", len(res), "with >=10 photos in no album")
for r in res[:60]:
    print(r["start"], r["end"], "un", r["unalbumed"], "/", r["photos"], f'{r["pct_in_album"]}%', "|", r["event"][:60], "|", r["places"][:50], "| cand:", r["overlaps_candidate"][:50])
