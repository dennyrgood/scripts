#!/usr/bin/env python
"""Offline (no network) trip survey, 2020+ only. Reuses album_survey/analyze.py logic on album_survey/cache,
but writes to a NEW file (trip_survey_YYYYMMDD-HHMMSS.json in the scratch dir given as argv[1] or cwd) so the
earlier cache/analysis.json is untouched. Prints a table of candidate trips >= 2020."""
import os, sys, time, json
HERE = os.path.dirname(os.path.abspath(__file__)); AS = os.path.join(HERE, "..", "album_survey")
src = open(os.path.join(AS, "analyze.py")).read()
out = os.path.join(sys.argv[1] if len(sys.argv) > 1 else HERE, time.strftime("trip_survey_%Y%m%d-%H%M%S.json"))
src = src.replace('f"{CA}/analysis.json"', repr(out)).replace("HERE = os.path.dirname(os.path.abspath(__file__))", f"HERE = {AS!r}")
g = {"__file__": os.path.join(AS, "analyze.py"), "__name__": "x"}
exec(compile(src, "analyze_copy", "exec"), g)
d = json.load(open(out))
print("wrote", out)
for c in d["cands"]:
    if c["kind"] == "trip" and c["start"] >= "2020":
        print(c["start"], c["end"], f"{c['days']}d ph{c['photos']} un{c['unalbumed']} gps{c['gps']} nogps{c['no_gps']} camNG{c['camera_no_gps']}", c["status"], "|", c["places"][:70], "|", c["cameras"][:50], "| near:", c["nearby_albums"][:90])
