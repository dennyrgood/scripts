#!/usr/bin/env python
import json, csv, os, datetime as dt
r = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "cache", "calmatch.json")))
p = os.path.expanduser(f"~/Downloads/immich_calendar_matched_{dt.datetime.now():%Y%m%d-%H%M%S}.csv"); assert not os.path.exists(p)
with open(p, "w", newline="") as f:
    w = csv.DictWriter(f, list(r[0])); w.writeheader(); w.writerows(r)
print(p, len(r))
