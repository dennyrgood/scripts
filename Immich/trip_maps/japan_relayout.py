#!/usr/bin/env python3
"""Re-layout an existing finished Japan page into the trip_page_template.html layout (map on top, notes + photos underneath).
usage: japan_relayout.py IN.html OUT.html   Offline, read-only: reuses the map PNG, JSON (groups, thumbnails) and note text already embedded in IN.
Refuses to overwrite OUT."""
import re, sys, json, os, html as _h
src, out = sys.argv[1], sys.argv[2]
assert not os.path.exists(out), "exists: " + out
h = open(src).read()
title = re.search(r"<title>(.*?)</title>", h).group(1)
png = re.search(r'data:image/png;base64,([^"]+)"', h).group(1)
blob = re.search(r'<script id="d" type="application/json">(.*?)</script>', h, re.S).group(1)
note = re.search(r'<div class="note">(.*?)</div>', h, re.S).group(1)
D = json.loads(blob); ar = round(D["w"]/D["h"], 4)
t = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "trip_page_template.html")).read()
leg = re.search(r'<div class="leg">.*?</div>', t, re.S).group(0)
t = t.replace(leg, '<div class="leg"><span class="d r"></span> Visited place (size = photo count) &nbsp; <span class="d o"></span> Orange dot = placed by hand (e.g. on the train) &nbsp; Dashed orange outline on a thumbnail = no GPS, placed by time</div>')
sents = [s.strip() for s in re.split(r"(?<=[.)]) (?=[A-Z])", note) if s.strip()]
notes = "".join("<li>" + s + "</li>" for s in sents if not s.startswith(("Dashed orange", "Thumbnails are", "Clicking one")))   # note text is already HTML-safe text from the old page
t = t.replace('<div class="small">Dashed orange outline on a thumbnail = no GPS, placed by time. Thumbnails', '<div class="small">Thumbnails')
t = t.replace("PNG__", png).replace("TITLE__", title).replace("AR__", str(ar)).replace("NOTES__", notes)
t = t.replace("</script></body>", '</script><script id="d" type="application/json">' + blob + "</script></body>")
i = t.index('<script>const D='); j = t.index('<script id="d"'); k = t.index("</script>", j)+9
t = t[:i] + t[j:k] + t[i:j] + t[k:]
open(out, "w").write(t); print(out, round(len(t)/1e6, 1), "MB")
