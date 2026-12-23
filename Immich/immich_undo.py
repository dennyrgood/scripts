#!/usr/bin/env python3
"""Undo descriptions saved by immich_viewer.py --save, using its save log.

DRY RUN unless --apply: it only prints what it would do. Each restore checks that Immich still holds
exactly what the viewer saved; if the description has changed since (edited elsewhere), it is skipped
unless --force. Every undo is itself logged, so it is not offered twice.

  immich_undo.py                       list the recent saves that can be undone
  immich_undo.py --last 3              dry run: what undoing the 3 most recent would do
  immich_undo.py --last 3 --apply      do it
  immich_undo.py --id <asset id> --apply   undo the latest save of one photo
Log: ~/.local/share/immich-tagger/save-log.jsonl (outside the repo). Only the description is ever written.
"""
import argparse
import json
import os
import sys
from datetime import datetime

import requests

BASE = "http://workbenchunix:2283/api"
KEY_FILE = os.path.expanduser("~/.config/immich/tools.key")
LOG = os.path.expanduser("~/.local/share/immich-tagger/save-log.jsonl")

ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument("--last", type=int, metavar="N", help="the N most recent undoable saves")
ap.add_argument("--id", help="the latest undoable save of this asset id")
ap.add_argument("--apply", action="store_true", help="actually write to Immich (default: dry run)")
ap.add_argument("--force", action="store_true", help="restore even if Immich no longer holds the saved text")
args = ap.parse_args()

entries = []
try:
    with open(LOG, encoding="utf-8") as f:
        for line in f:
            try:
                entries.append(json.loads(line))
            except ValueError:
                pass  # skip a damaged line
except FileNotFoundError:
    sys.exit(f"no save log yet ({LOG})")

latest = {}
for e in entries:
    latest[e["id"]] = e
# Undoable = a real save that is still the latest word on its photo (not already undone or overwritten).
undoable = [e for e in entries if not e.get("undo") and latest[e["id"]] is e]
undoable.reverse()  # newest first

if not args.last and not args.id:
    print(f"{len(undoable)} undoable save(s), newest first:")
    for n, e in enumerate(undoable[:20], 1):
        print(f"  {n:2}. {e['at']}  {e.get('file') or '?':16} {e['old']!r} -> {e['new']!r}   [{e['id'][:8]}]")
    print("\nTo undo: --last N or --id <asset id>, plus --apply to really do it.")
    sys.exit(0)

targets = [e for e in undoable if e["id"].startswith(args.id)] [:1] if args.id else undoable[: args.last]
if not targets:
    sys.exit("nothing matches")

with open(KEY_FILE) as f:
    S = requests.Session()
    S.headers["x-api-key"] = f.read().strip()

# Immich 4 edits photos with PATCH, 2 and 3 with PUT.
r = S.get(f"{BASE}/server/version", timeout=30)
r.raise_for_status()
EDIT = "PATCH" if r.json()["major"] >= 4 else "PUT"

print("APPLYING" if args.apply else "DRY RUN (nothing will be changed; add --apply)")
for e in targets:
    aid = e["id"]
    a = S.get(f"{BASE}/assets/{aid}", timeout=30).json()
    now = ((a.get("exifInfo") or {}).get("description") or "").strip()
    label = f"{e.get('file') or '?'} [{aid[:8]}]"
    if now != e["new"] and not args.force:
        print(f"  SKIP {label}: Immich now holds {now!r}, not the saved {e['new']!r} (use --force to override)")
        continue
    print(f"  {'RESTORE' if args.apply else 'would restore'} {label}: {now!r} -> {e['old']!r}")
    if args.apply:
        r = S.request(EDIT, f"{BASE}/assets/{aid}", json={"description": e["old"]}, timeout=30)
        r.raise_for_status()
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": datetime.now().isoformat(timespec="seconds"), "id": aid,
                                "file": e.get("file"), "old": now, "new": e["old"], "undo": True}) + "\n")
