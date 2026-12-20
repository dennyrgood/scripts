#!/usr/bin/env python
"""Merge saved Google Calendar tool-result files (passed as args) into cache/calendar.json (start,end,summary,location only). Offline."""
import json, sys, os, re
HERE = os.path.dirname(os.path.abspath(__file__)); out = {}
NOISE = re.compile(r"dark cruising|ship\.edu|^x - .*(night|pride)", re.I)
for p in sys.argv[1:]:
    if p.endswith("calendar_manual.json"):
        for i, e in enumerate(json.load(open(p))): out["manual%d" % i] = e
        continue
    d = json.load(open(p)); ev = d[0]["events"] if isinstance(d, list) and isinstance(d[0], dict) and "events" in d[0] else (d["events"] if isinstance(d, dict) else d)
    if isinstance(d, list) and d and "text" in d[0]: ev = json.loads(d[0]["text"])["events"]
    print(os.path.basename(p), len(ev))
    for e in ev:
        s = e["start"].get("dateTime") or e["start"].get("date"); en = e["end"].get("dateTime") or e["end"].get("date")
        if NOISE.search(e.get("summary", "")): continue
        out[e["id"]] = {"start": s[:10], "end": en[:10], "allday": "date" in e["start"], "summary": e.get("summary", ""), "location": (e.get("location") or "").split("\n")[0], "type": e.get("eventType")}
json.dump(sorted(out.values(), key=lambda x: x["start"]), open(os.path.join(HERE, "cache", "calendar.json"), "w"))
print("events kept", len(out))
