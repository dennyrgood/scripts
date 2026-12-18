#!/usr/bin/env python3
"""Read-only Immich proof of concept. GET requests only; changes nothing.

Usage:
  immich_poc.py                      # steps 1-3, then prompts for a /photos/<id> link
  immich_poc.py "<url or asset id>"  # steps 1-3, then that asset's description

Config: server URL below; API key is read from KEY_FILE at run time, never printed.
"""
import os
import re
import sys

import requests

BASE = "http://workbenchunix:2283/api"
KEY_FILE = os.path.expanduser("~/.config/immich/tools.key")
ID_RE = re.compile(r"/photos/([0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12})")
BARE_ID_RE = re.compile(r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}")

with open(KEY_FILE) as f:
    S = requests.Session()
    S.headers["x-api-key"] = f.read().strip()


def get(path, **params):
    r = S.get(BASE + path, params=params or None, timeout=30)
    if not r.ok:
        sys.exit(f"GET {path} -> HTTP {r.status_code}: {r.text[:200]}")
    return r.json()


def description(asset):
    return (asset.get("exifInfo") or {}).get("description") or asset.get("description") or ""


def show(asset):
    taken = asset.get("localDateTime") or asset.get("fileCreatedAt") or "?"
    print(f"  {asset['id']}  {asset.get('originalFileName', '?'):<24} {taken[:19]}  desc: {description(asset)!r}")


def recent_ids(n=10):
    ids = []
    for b in get("/timeline/buckets"):  # newest bucket first
        data = get("/timeline/bucket", timeBucket=b["timeBucket"])
        ids += data.get("id", [])
        if len(ids) >= n:
            break
    return ids[:n]


print("== 1. Connection ==")
ver = get("/server/version")
me = get("/users/me")
print(f"  Immich v{ver['major']}.{ver['minor']}.{ver['patch']}  user: {me.get('name')} <{me.get('email')}>")

print("\n== 2. 10 most recent photos ==")
for i in recent_ids():
    show(get(f"/assets/{i}"))

print("\n== 3. Recognised people ==")
people = [p for p in get("/people", withHidden="false").get("people", []) if p.get("name")]
rows = [(get(f"/people/{p['id']}/statistics").get("assets", 0), p["name"]) for p in people]
for count, name in sorted(rows, reverse=True)[:25]:
    print(f"  {name:<28} {count} photos")
print(f"  ({len(people)} named people total; showing top {min(25, len(rows))})")

print("\n== 4. Asset from pasted link ==")
link = sys.argv[1] if len(sys.argv) > 1 else input("  Paste a /photos/<id> URL: ")
link = link.strip()
m = ID_RE.search(link)
asset_id = m.group(1) if m else (link if BARE_ID_RE.fullmatch(link) else None)
if not asset_id:
    sys.exit("  no /photos/<id> found in that link")
a = get(f"/assets/{asset_id}")
show(a)
print(f"  description: {description(a)!r}")
print(f"  people Immich recognised here: {[p.get('name') or '(unnamed)' for p in a.get('people', [])]}")
