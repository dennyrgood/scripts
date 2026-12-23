#!/usr/bin/env python3
# person_albums.py
# Created: 2026-12-22 UTC
# Modified: 2026-12-22 UTC -- auto-prune; email on changes or errors; name the photos taken out
#
# Nightly (wbu user cron): keep one Immich album per person, named
# "People - <name>", holding exactly the photos that person is in.
#
# A photo belongs to a person if Immich recognised them OR their name is written
# in the description. That rule, and the list of people, come from
# export_archive.py (init_description_names / resolve_people), imported rather
# than copied so the albums and the monthly export can never disagree:
#   people = named Immich people (minus "... - hide") + Immich/people.json names,
#            with people.json special_cases folding a written name onto its Immich
#            person (Steph -> Stephanie: ONE album, "People - Stephanie").
# people.json is read from the repo at run time.
#
# SYNC. It creates a missing album, adds photos that belong, and removes photos
# that no longer belong (untagged, name taken out of the description, archived,
# or added by hand). Removing a photo from an album never deletes the photo.
# It never deletes, renames or edits an album, and never touches an album whose
# name does not start with "People - ". An album whose person no longer exists
# (renamed in Immich, dropped from people.json) is left exactly as it is and
# reported as "orphan" -- delete it by hand if you want it gone.
#
# Prune guard: if one night would remove more than PRUNE_MAX_PCT % of an album
# (and more than PRUNE_FLOOR photos), that album's removals are skipped and
# reported as an ERROR, so a partial search result from Immich can never empty
# albums. If the removals are real (e.g. a big untagging), run once by hand with
# --force-prune.
#
# Only visibility=timeline photos count (archived, hidden and locked photos are
# left out, so archiving a photo takes it out of its person albums).
# Idempotent: a second run right after the first changes nothing.
#
# Email: a live run mails MAIL_TO (sudo -n msmtp --account=icloud, same as
# rebuild_exports.sh) when it created, added or removed anything, or when anything
# failed -- including a crash. A night with nothing to do sends no mail.
# Dry runs and --no-mail runs never mail.
#
#   person_albums.py --dry-run                      # counts per person, writes nothing
#   person_albums.py --dry-run --only-person Laura  # one person
#   person_albums.py --only-person Laura            # real run, one person
#   person_albums.py                                # real run, everyone
#   person_albums.py --no-prune                     # add only, remove nothing
#
# Output (one line per person, then a summary) goes to stdout; cron appends it to
# ~/.cache/immich-person-albums/person_albums.log. Exit 1 if anything failed.

import argparse
import fcntl
import json
import socket
import subprocess
import sys
import time
import traceback
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import export_archive as ea  # noqa: E402  (loads the API key: $IMMICH_API_KEY or ~/.config/immich/tools.key)

ALBUM_PREFIX = "People - "
ALBUM_DESCRIPTION = ("Maintained nightly by WorkBenchUnix/person_albums.py on workbenchunix: "
                     "photos where Immich recognised this person or the description names them. "
                     "Photos added or removed by hand are put back in line by the next run.")
BATCH = 500
PRUNE_MAX_PCT = 20   # skip an album's removals if they exceed this share of the album...
PRUNE_FLOOR = 25     # ...and this many photos (small removals always go through)
LOCK = Path.home() / ".cache" / "immich-person-albums" / "person_albums.lock"
LOG_HINT = "~/.cache/immich-person-albums/person_albums.log"
MAIL_TO = "dennyrgood@yahoo.com"

MAIL_LINES = []      # lines worth mailing: changes, errors, orphans, summary


def say(msg: str, mail: bool = False):
    line = f"[{datetime.now():%Y-%m-%d %H:%M:%S}] {msg}"
    print(line, flush=True)
    if mail:
        MAIL_LINES.append(msg)


class _Log:
    """The logger init_description_names() expects."""
    def log(self, msg): say(msg)
    def error(self, msg): say("ERROR " + msg, mail=True)


def send_mail(subject: str, body: str):
    host = socket.gethostname()
    msg = (f"To: {MAIL_TO}\nSubject: [{host}] {subject}\n\n{body}\n\n"
           f"Full log: {LOG_HINT} on {host}\n")
    try:
        subprocess.run(["sudo", "-n", "/usr/bin/msmtp", "--account=icloud", MAIL_TO],
                       input=msg, text=True, check=True, timeout=60,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except Exception as e:
        say(f"WARNING: mail send failed: {e}")


def call(method: str, path: str, body=None):
    req = urllib.request.Request(
        f"{ea.IMMICH_URL}/api{path}", method=method,
        headers={"x-api-key": ea.API_KEY, "Content-Type": "application/json", "Accept": "application/json"},
        data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{method} {path} -> HTTP {e.code}: {e.read()[:300]!r}") from None


def timeline_assets() -> list:
    out, page = [], "1"
    while page:
        data = call("POST", "/search/metadata", {"page": int(page), "size": 1000, "withPeople": True,
                                                  "withExif": True, "visibility": "timeline"})["assets"]
        out += data["items"]
        page = data.get("nextPage")
    return out


def bulk(method: str, album_id: str, ids: list, ok_error: str):
    """PUT (add) or DELETE (remove) ids in batches. Returns (done, harmless, failed)."""
    done = harmless = 0
    failed = []
    for i in range(0, len(ids), BATCH):
        for r in call(method, f"/albums/{album_id}/assets", {"ids": ids[i:i + BATCH]}):
            if r.get("success"):
                done += 1
            elif r.get("error") == ok_error:
                harmless += 1
            else:
                failed.append(f"{r.get('id')}:{r.get('error')}")
        time.sleep(0.2)
    return done, harmless, failed


def run(args) -> dict:
    mode = "DRY RUN" if args.dry_run else "LIVE"
    say(f"=== start ({mode}) {' '.join(sys.argv[1:])}")

    # Who counts as a person: exactly the export's set (values of its name -> person map).
    ea.init_description_names(args.people_json, _Log())
    persons = {p for p in ea._DESC_FOLDER.values() if not p.endswith("- hide")}
    try:
        order = json.loads(args.people_json.read_text(encoding="utf-8")).get("names", [])
    except (OSError, ValueError):
        order = []
    rank = {ea._DESC_FOLDER.get(n, n): i for i, n in reversed(list(enumerate(order)))}
    ordered = sorted(persons, key=lambda p: (rank.get(p, len(rank)), p.lower()))
    if args.only_person:
        if args.only_person not in persons:
            sys.exit(f"person_albums: '{args.only_person}' is not a known person")
        ordered = [args.only_person]

    # Who is in which photo.
    assets = timeline_assets()
    want = {p: [] for p in ordered}
    for a in assets:
        for p in ea.resolve_people(a):
            if p in want:
                want[p].append(a["id"])
    say(f"{len(assets)} timeline photos, {len(persons)} people")

    # Existing "People - " albums, by name. A name held by two albums is skipped, never guessed.
    by_name = {}
    for al in call("GET", "/albums"):
        if al["albumName"].startswith(ALBUM_PREFIX):
            by_name.setdefault(al["albumName"], []).append(al)

    tot = {"created": 0, "added": 0, "removed": 0, "errors": 0, "skipped_empty": 0,
           "would_create": 0, "would_add": 0, "would_remove": 0}
    for p in ordered:
        name = ALBUM_PREFIX + p
        ids = list(dict.fromkeys(want[p]))
        found = by_name.get(name, [])
        if len(found) > 1:
            say(f"ERROR {name}: {len(found)} albums have this name, skipped", mail=True)
            tot["errors"] += 1
            continue
        if not ids and not found:
            tot["skipped_empty"] += 1
            continue
        album_id = found[0]["id"] if found else None
        in_album = {}
        if album_id:
            try:
                in_album = {x["id"]: x for x in ea.album_assets(album_id, found[0]["assetCount"])}
            except RuntimeError as e:  # count mismatch: leave this album alone, do the others
                say(f"ERROR {name}: {e}, skipped", mail=True)
                tot["errors"] += 1
                continue
        have = set(in_album)
        to_add = [i for i in ids if i not in have]
        to_remove = [] if args.no_prune else sorted(have - set(ids))
        line = f"{name}: belong {len(ids)}, in album {len(have)}, to add {len(to_add)}, to remove {len(to_remove)}"
        if to_remove:  # name what is taken out, so a prune is never a mystery
            files = [f"{(in_album[i].get('localDateTime') or '')[:10]} {in_album[i].get('originalFileName', i)}"
                     for i in to_remove[:10]]
            line += f"  [out: {'; '.join(files)}{'; ...' if len(to_remove) > 10 else ''}]"
        if not album_id:
            line += "  [album missing: create]"

        blocked = (to_remove and not args.force_prune and len(to_remove) > PRUNE_FLOOR
                   and len(to_remove) * 100 > len(have) * PRUNE_MAX_PCT)
        if blocked:
            line += f"  [PRUNE BLOCKED: over {PRUNE_MAX_PCT}% of the album; check, then --force-prune]"
            tot["errors"] += 1
            to_remove = []

        if args.dry_run or not (to_add or to_remove):
            say(("ERROR " if blocked else "") + line, mail=bool(blocked))
            tot["would_create"] += not album_id
            tot["would_add"] += len(to_add)
            tot["would_remove"] += len(to_remove)
            continue
        try:
            if not album_id:
                album_id = call("POST", "/albums", {"albumName": name, "description": ALBUM_DESCRIPTION})["id"]
                tot["created"] += 1
            result = []
            failed = []
            if to_add:
                added, dup, f = bulk("PUT", album_id, to_add, "duplicate")
                tot["added"] += added
                failed += f
                result.append(f"added {added}" + (f" (already there {dup})" if dup else ""))
            if to_remove:
                removed, gone, f = bulk("DELETE", album_id, to_remove, "not_found")
                tot["removed"] += removed
                failed += f
                result.append(f"removed {removed}" + (f" (already gone {gone})" if gone else ""))
            say(("ERROR " if blocked or failed else "") + f"{line} -> {', '.join(result)}"
                + (f", FAILED {len(failed)} e.g. {failed[:3]}" if failed else ""), mail=True)
            if failed:
                tot["errors"] += 1
        except Exception as e:  # one person's failure must not stop the rest
            say(f"ERROR {name}: {e}", mail=True)
            tot["errors"] += 1

    # Albums whose person is gone (renamed or dropped): reported, never touched.
    if not args.only_person:
        known = {ALBUM_PREFIX + p for p in persons}
        for n in sorted(set(by_name) - known):
            say(f"orphan album (no such person now, left as is): {n}", mail=True)

    if args.dry_run:
        say(f"would create {tot['would_create']} albums, add {tot['would_add']} photos, "
            f"remove {tot['would_remove']} photos")
    say(f"=== done ({mode}): albums created {tot['created']}, photos added {tot['added']}, "
        f"photos removed {tot['removed']}, people with no photos {tot['skipped_empty']}, "
        f"errors {tot['errors']}", mail=True)
    return tot


def main():
    ap = argparse.ArgumentParser(description="Keep one 'People - <name>' Immich album per person in sync.")
    ap.add_argument("--dry-run", action="store_true", help="Print counts per person; write nothing, mail nothing.")
    ap.add_argument("--only-person", help="Only this person (exact name as in the album, e.g. Stephanie).")
    ap.add_argument("--people-json", type=Path, default=ea.DEFAULT_PEOPLE_JSON)
    ap.add_argument("--no-prune", action="store_true", help="Add only; remove nothing.")
    ap.add_argument("--force-prune", action="store_true",
                    help=f"Remove even where it exceeds {PRUNE_MAX_PCT}%% of an album (one-off, by hand).")
    ap.add_argument("--no-mail", action="store_true", help="Never send the email.")
    args = ap.parse_args()
    mail = not (args.dry_run or args.no_mail)

    LOCK.parent.mkdir(parents=True, exist_ok=True)
    lock_fh = open(LOCK, "w")
    try:
        fcntl.flock(lock_fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        say("ERROR another run holds the lock, exiting", mail=True)
        if mail:
            send_mail("Immich person albums FAILED -- previous run still going", "\n".join(MAIL_LINES))
        sys.exit(1)

    try:
        tot = run(args)
    except SystemExit:
        raise
    except Exception:
        tb = traceback.format_exc()
        say("ERROR crashed:\n" + tb, mail=True)
        if mail:
            send_mail("Immich person albums FAILED -- crashed", "\n".join(MAIL_LINES))
        sys.exit(1)

    changed = tot["created"] or tot["added"] or tot["removed"]
    if mail and (changed or tot["errors"]):
        status = "FAILED" if tot["errors"] else "OK"
        subject = (f"Immich person albums {status} -- +{tot['added']} / -{tot['removed']} photos"
                   + (f", {tot['created']} new albums" if tot["created"] else "")
                   + (f", {tot['errors']} errors" if tot["errors"] else ""))
        send_mail(subject, "\n".join(MAIL_LINES))
    sys.exit(1 if tot["errors"] else 0)


if __name__ == "__main__":
    main()
