#!/usr/bin/env python3
# export_check.py
# Created: 2026-12-25 UTC
#
# Checks a finished export (export_flat + export_multi, each with its
# .manifest.json beside it) against Immich and the originals. Reads only; writes
# nothing but its report files under --report. rebuild_exports.sh runs it on a
# new export before that replaces the old one.
#
# A file is good when its caption, People/Events lists, keywords, date,
# location and rotation match Immich, AND its image data is the same as the
# original's (so a mixed-up photo is caught).
#
# Exit 1 when a photo is missing, a picture differs from its original, a file is
# in no manifest, or more than 1% of photos are out of date. Photos added or
# trashed in Immich since the export started are reported, not counted.

import argparse
import collections
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import export_archive as ea

ROOT = Path("/mnt/immich-data/immich")
TAGS = [*ea.INFO_TAGS, "-XMP:Description", "-XMP:Subject", "-ImageDataHash"]


class Quiet:
    """Stands in for export_archive's Logger: keeps errors, writes no files."""
    def __init__(self):
        self.errors = []

    def log(self, msg):
        pass

    def error(self, msg):
        self.errors.append(msg)


def as_list(value):
    if value is None:
        return []
    return [str(v) for v in (value if isinstance(value, list) else [value]) if str(v)]


def split_desc(text):
    """(own text, people, albums) from an export description, order-independent."""
    text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    albums, people = [], []
    if "\nEvents:\n" in text:
        text, tail = text.rsplit("\nEvents:\n", 1)
        albums = tail.strip().split(", ")
    if "\nPeople:\n" in text:
        text, tail = text.rsplit("\nPeople:\n", 1)
        people = tail.strip().split(", ")
    return text.strip(), sorted(people), sorted(albums)


def tag_value(tags, prefix):
    for t in tags:
        if t.startswith(prefix):
            return int(t.split("=", 1)[1])
    return None


def problems(want, have, src, log):
    """Why this export file differs from what would be written today."""
    asset, ext = want["asset"], want["ext"]
    out = []
    if have.get("File:ImageDataHash") != src.get("File:ImageDataHash"):
        out.append("image differs")
    if ext in ea.NOEMBED_EXTS:
        return out
    own, people, albums = split_desc(have.get("XMP:Description"))
    w_own, w_people, w_albums = split_desc(want["desc"])
    if own != w_own:
        out.append("caption")
    if people != w_people:
        out.append("people list")
    if albums != w_albums:
        out.append("album list")
    keywords = set(as_list(src.get("XMP:Subject"))) | set(want["keywords"])
    if set(as_list(have.get("XMP:Subject"))) != keywords:
        out.append("keywords")
    # These return tags only when the file disagrees with Immich.
    kept = ea.camera_time(asset, src, ext)
    if kept:
        stamp = str(have.get("EXIF:DateTimeOriginal") or have.get("XMP:DateTimeOriginal") or "")[:19]
        wrong_date = stamp != kept.strftime("%Y:%m:%d %H:%M:%S")
    else:
        wrong_date = bool(ea.date_tags(asset, have, ext))
    if wrong_date:
        out.append("date")
    if ea.gps_tags(asset, have, ext):
        out.append("location")
    turn = ea.rotation_tags(asset, src, ext, log)
    for name, prefix in (("EXIF:Orientation", "-IFD0:Orientation#="),
                         ("QuickTime:Rotation", "-QuickTime:Rotation#=")):
        expected = tag_value(turn, prefix)
        if expected is None:
            expected = src.get(name)
        if str(have.get(name) or "") != str(expected or ""):
            out.append("rotation")
            break
    return out


def main():
    parser = argparse.ArgumentParser(description="Check a finished export against Immich.")
    parser.add_argument("--flat", type=Path, default=ROOT / "export_flat")
    parser.add_argument("--multi", type=Path, default=ROOT / "export_multi")
    parser.add_argument("--only-album", help="the same filter the export was made with")
    parser.add_argument("--report", type=Path, required=True, help="Folder for the report files.")
    args = parser.parse_args()
    log = Quiet()

    ea.init_description_names(ea.DEFAULT_PEOPLE_JSON, log)
    album_map = ea.build_album_lookup(ea.get_albums())
    assets = {a["id"]: a for a in ea.filter_assets(ea.get_assets(), album_map, None, args.only_album)}
    lists = {root: json.loads(root.with_name(root.name + ".manifest.json").read_text())
             for root in (args.flat, args.multi)}
    started = min(datetime.fromisoformat(m["created"]) for m in lists.values())

    people_of = {i: ea.resolve_people(a) for i, a in assets.items()}
    people_dirs = ea.folder_names(n for names in people_of.values() for n in names)
    album_dirs = ea.folder_names(n for i in assets for n in album_map.get(i, []))

    counts, reasons, rows = collections.Counter(), collections.Counter(), []

    def note(state, aid, path, why=()):
        counts[state] += 1
        reasons.update(why)
        rows.append((state, ",".join(why), aid, str(path)))

    # 1. Every photo is there, in every folder it belongs to, and nothing else is.
    todo = {}   # asset id -> its different files (hard links count once)
    for aid, asset in assets.items():
        entry = lists[args.flat]["photos"].get(aid)
        if entry is None:
            added = datetime.fromisoformat(asset["createdAt"].replace("Z", "+00:00"))
            note("added since" if added > started else "missing", aid, asset.get("originalFileName"))
            continue
        flat_file = args.flat / entry["paths"][0]
        multi_files = [args.multi / p for p in lists[args.multi]["photos"].get(aid, {"paths": []})["paths"]]
        gone = [f for f in [flat_file, *multi_files] if not f.is_file()]
        for f in gone:
            note("missing", aid, f)
        want = ({f"People/{people_dirs[p]}" for p in people_of[aid]}
                | {f"Events/{album_dirs[a]}" for a in album_map.get(aid, [])}) or {ea.UNMATCHED_DIRNAME}
        if want != {str(f.parent.relative_to(args.multi)) for f in multi_files}:
            note("stale", aid, flat_file, ["folders"])
        if not gone:
            todo[aid] = list({os.stat(f).st_ino: f for f in [flat_file, *multi_files]}.values())
    listed = {str(root / p) for root, m in lists.items() for e in m["photos"].values() for p in e["paths"]}
    for root in lists:
        for f in root.rglob("*"):
            if f.is_file() and str(f) not in listed:
                note("surplus", "", f)
    counts["trashed since"] = len(set(lists[args.flat]["photos"]) - set(assets))

    # 2. Each file's contents.
    sources = {aid: ea.resolve_original_path(assets[aid]) for aid in todo}
    src_info = ea.read_file_infos(sources.values(), TAGS)
    exp_info = ea.read_file_infos([f for files in todo.values() for f in files], TAGS)
    unverified = 0
    for aid, files in todo.items():
        asset, src = assets[aid], src_info.get(str(sources[aid]), {})
        ext = str(src.get("File:FileTypeExtension") or sources[aid].suffix.lstrip(".")).lower()
        taken = ea.camera_time(asset, src, ext)
        mtime = taken.timestamp() if taken else ea.parse_iso(asset["fileCreatedAt"]).timestamp()
        people, albums = people_of[aid], album_map.get(aid, [])
        want = dict(asset=asset, ext=ext, keywords=people + albums, desc=ea.build_description(
            (asset.get("exifInfo") or {}).get("description") or "", people, albums))
        for f in files:
            have = exp_info.get(str(f))
            why = ["unreadable"] if have is None else problems(want, have, src, log)
            if not src.get("File:ImageDataHash"):
                unverified += 1
                if f.stat().st_size == 0 or (ext in ea.NOEMBED_EXTS and f.stat().st_size != sources[aid].stat().st_size):
                    why.append("image differs")
            if abs(f.stat().st_mtime - mtime) > 2:
                why.append("file date")
            if why:
                note("image differs" if "image differs" in why else "stale", aid, f, why)
            else:
                counts["good"] += 1

    fatal = counts["missing"] + counts["image differs"] + counts["surplus"]
    passed = fatal == 0 and counts["stale"] <= max(1, len(assets) // 100)
    lines = [f"Export check {'PASSED' if passed else 'FAILED'}: {len(assets)} photos in Immich, "
             f"{len(lists[args.flat]['photos'])} exported"]
    lines += [f"  {state:14s} {counts[state]:7d}" for state in
              ("good", "stale", "missing", "image differs", "surplus", "added since", "trashed since")]
    lines += [f"  because of {why}: {n}" for why, n in reasons.most_common()]
    lines.append(f"  no image-data check possible: {unverified}")
    lines.append(f"  other errors: {len(log.errors)}")
    args.report.mkdir(parents=True, exist_ok=True)
    (args.report / "summary.txt").write_text("\n".join(lines) + "\n")
    (args.report / "details.tsv").write_text("".join("\t".join(r) + "\n" for r in rows))
    (args.report / "errors.txt").write_text("".join(e + "\n" for e in log.errors))
    print("\n".join(lines))
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
