#!/usr/bin/env python3
"""Share every album you own with the "Mathes Family" login, view only. Safe to rerun.

    venv/bin/python share_albums.py [--dry-run]

Albums already shared with that login are left as they are. Nothing is removed.
"""
import sys

from photo_search import api

FAMILY = "Mathes Family"

dry = "--dry-run" in sys.argv[1:]
me = api("GET", "/api/users/me").json()["id"]
matches = [u["id"] for u in api("GET", "/api/users").json() if u["name"] == FAMILY]
if len(matches) != 1:
    sys.exit(f'expected one user named "{FAMILY}", found {len(matches)}')
family = matches[0]



def owner_id(a):
    """Immich 2 has ownerId; 3 and later list the owner among the album's users."""
    return a.get("ownerId") or next(u["user"]["id"] for u in a["albumUsers"] if u["role"] == "owner")


mine = [a for a in api("GET", "/api/albums").json() if owner_id(a) == me]
todo, editors = [], []
for a in mine:
    role = next((u["role"] for u in a["albumUsers"] if u["user"]["id"] == family), None)
    if role is None:
        todo.append(a)
    elif role != "viewer":
        editors.append(a["albumName"])

for a in sorted(todo, key=lambda a: a["albumName"]):
    if not dry:
        api("PUT", f"/api/albums/{a['id']}/users", json={"albumUsers": [{"userId": family, "role": "viewer"}]})
    print(("would share: " if dry else "shared: ") + a["albumName"])
print(f"{len(mine)} albums of yours, {len(mine) - len(todo)} already shared, {len(todo)} {'to share' if dry else 'newly shared'}")
for name in editors:
    print("note: family can also add photos to: " + name)
