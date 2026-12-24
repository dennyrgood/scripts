#!/usr/bin/env python
"""Read-only fetch of Immich albums + all assets into cache/*.json. Rerun skips if cache exists (use --refresh)."""
import json, os, sys, time, requests
BASE = "http://workbenchunix:2283/api"
KEY = open(os.path.expanduser("~/.config/immich/tools.key")).read().strip()
H = {"x-api-key": KEY, "Accept": "application/json"}
HERE = os.path.dirname(os.path.abspath(__file__)); C = os.path.join(HERE, "cache")
os.makedirs(C, exist_ok=True)
refresh = "--refresh" in sys.argv

def get(path):
    r = requests.get(BASE + path, headers=H, timeout=60); r.raise_for_status(); return r.json()
def post(path, body):
    r = requests.post(BASE + path, headers=H, json=body, timeout=120); r.raise_for_status(); return r.json()

def album_ids(aid, count):
    """Immich 3 and later no longer list photos in GET /albums/{id}, so ask search (works on 2, 3 and 4).
    Immich 2 can repeat some photos and skip others between pages when dates are equal
    (fixed in 3), so the second try also reads the album in the opposite order."""
    for orders in (("desc",), ("desc", "asc")):
        ids = {}
        for vis, order in ((v, o) for v in ("timeline", "archive") for o in orders):
            page = 1
            while page:
                r = post("/search/metadata", {"albumIds": [aid], "visibility": vis, "order": order, "size": 1000, "page": int(page)})["assets"]
                ids.update((x["id"], 1) for x in r["items"])
                page = r.get("nextPage")
        if len(ids) == count:
            break
    else:
        sys.exit(f"album {aid}: found {len(ids)} photos, Immich counts {count}; run again")
    return list(ids)

ap = os.path.join(C, "albums.json")
if refresh or not os.path.exists(ap):
    albums = get("/albums")
    out = []
    for a in albums:
        out.append({"id": a["id"], "name": a["albumName"], "assetCount": a.get("assetCount"),
                    "shared": a.get("shared"), "createdAt": a.get("createdAt"),
                    "startDate": a.get("startDate"), "endDate": a.get("endDate"),
                    "assetIds": album_ids(a["id"], a["assetCount"])})
        time.sleep(0.1)
    json.dump(out, open(ap, "w"))
    print("albums", len(out))
else:
    print("albums cached")

sp = os.path.join(C, "assets.json")
if refresh or not os.path.exists(sp):
    assets, page = [], 1
    while page:
        # visibility: Immich 3 and later also return the hidden video halves of live photos if this is left out
        r = post("/search/metadata", {"withExif": True, "visibility": "timeline", "size": 1000, "page": page, "order": "asc"})
        items = r["assets"]["items"]
        for x in items:
            e = x.get("exifInfo") or {}
            assets.append({"id": x["id"], "t": x.get("localDateTime"), "type": x.get("type"),
                "arch": x.get("isArchived"), "fn": x.get("originalFileName"),
                "lat": e.get("latitude"), "lon": e.get("longitude"), "city": e.get("city"),
                "state": e.get("state"), "country": e.get("country"),
                "make": e.get("make"), "model": e.get("model")})
        print("page", page, len(items), "total", len(assets), flush=True)
        page = r["assets"].get("nextPage")
        page = int(page) if page else None
        time.sleep(0.3)
    json.dump(assets, open(sp, "w"))
else:
    print("assets cached")
