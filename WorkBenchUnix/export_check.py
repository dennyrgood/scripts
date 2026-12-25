#!/usr/bin/env python3
# export_check.py
# Created: 2026-12-25 UTC
#
# REPORT ONLY. Compares the existing export_flat / export_multi trees with what
# export_archive.py would write today, and says which files are still good,
# stale, missing or surplus. Reads Immich (GET and search only), the originals
# and the export. Writes nothing except its report files under --report.
#
# A file is good when its caption, People/Events lists, keywords, date,
# location and rotation match Immich, AND its image data is the same as the
# original's (so a same-named different photo is caught).

import argparse
import collections
import json
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import export_archive as ea

EXPORT_ROOT = Path("/mnt/immich-data/immich")
TAGS = ["-FileTypeExtension", "-DateTimeOriginal", "-CreateDate", "-CreationDate",
        "-Composite:GPSLatitude", "-Composite:GPSLongitude", "-EXIF:Orientation",
        "-QuickTime:Rotation", "-XMP:Description", "-XMP:Subject", "-ImageDataHash"]


class Quiet:
    """Stands in for export_archive's Logger: keeps errors, writes no files."""
    def __init__(self):
        self.errors = []

    def log(self, msg):
        pass

    def error(self, msg):
        self.errors.append(msg)


def read_batch(paths):
    cmd = ["exiftool", "-j", "-n", "-G0", "-api", "LargeFileSupport=1",
           "-charset", "filename=utf8", *TAGS, "-@", "-"]
    r = subprocess.run(cmd, input="\n".join(paths), capture_output=True, text=True, errors="replace")
    return json.loads(r.stdout) if r.stdout.strip() else []


def read_all(paths, label):
    paths = sorted({str(p) for p in paths})
    batches = [paths[i:i + 200] for i in range(0, len(paths), 200)]
    info, done = {}, 0
    with ThreadPoolExecutor(max_workers=os.cpu_count() or 4) as pool:
        for rows in pool.map(read_batch, batches):
            info.update((row["SourceFile"], row) for row in rows)
            done += 1
            if done % 50 == 0 or done == len(batches):
                print(f"  reading {label}: {min(done * 200, len(paths))}/{len(paths)}", flush=True)
    return info


def as_list(value):
    if value is None:
        return []
    return [str(v) for v in value] if isinstance(value, list) else [str(value)]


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
    parser = argparse.ArgumentParser(description="Report how much of the existing export is reusable.")
    parser.add_argument("--report", type=Path, required=True, help="Folder for the report files.")
    args = parser.parse_args()
    flat, multi = EXPORT_ROOT / "export_flat", EXPORT_ROOT / "export_multi"
    log = Quiet()

    ea.init_description_names(ea.DEFAULT_PEOPLE_JSON, log)
    print("asking Immich ...", flush=True)
    album_map = ea.build_album_lookup(ea.get_albums())
    assets = ea.get_assets()
    print(f"  {len(assets)} assets", flush=True)

    sources = {a["id"]: ea.resolve_original_path(a) for a in assets}
    src_info = read_all(sources.values(), "originals")

    existing = {tree: {str(p) for p in root.rglob("*") if p.is_file()}
                for tree, root in (("flat", flat), ("multi", multi))}

    wants = []  # one per expected file
    for asset in assets:
        src = sources[asset["id"]]
        src_row = src_info.get(str(src))
        if src_row is None:
            log.error(f"original unreadable: {src} (asset {asset['id']})")
            continue
        real_ext = str(src_row.get("File:FileTypeExtension") or src.suffix.lstrip(".")).lower()
        people = ea.resolve_people(asset)
        albums = album_map.get(asset["id"], [])
        taken = ea.camera_time(asset, src_row, real_ext)
        name = ea.make_dest_filename(asset, src, taken)
        dirs = [("flat", flat / "Archive" / (name[:4] if name[:4].isdigit() else "0000"))]
        dirs += [("multi", multi / "People" / p) for p in people]
        dirs += [("multi", multi / "Events" / a) for a in albums]
        if not people and not albums:
            dirs.append(("multi", multi / ea.UNMATCHED_DIRNAME))
        base = dict(asset=asset, src=src_row, ext=real_ext, keywords=people + albums,
                    desc=ea.build_description(asset.get("exifInfo", {}).get("description") or "",
                                              people, albums),
                    mtime=taken.timestamp() if taken else ea.parse_iso(asset["fileCreatedAt"]).timestamp())
        for tree, folder in dirs:
            wants.append(dict(base, tree=tree, dst=ea.with_real_extension(folder / name, real_ext, log),
                              path=None))

    # Claim existing files: suffixed names are certain; plain names are shared
    # by same-named photos, so match those on image data.
    claimed = set()
    for w in wants:
        d = w["dst"]
        suffixed = str(d.with_name(f"{d.stem}_{w['asset']['id'][:6]}{d.suffix}"))
        if suffixed in existing[w["tree"]] and suffixed not in claimed:
            w["path"] = suffixed
            claimed.add(suffixed)

    exp_info = read_all(existing["flat"] | existing["multi"], "export")

    plain = collections.defaultdict(list)
    for w in wants:
        if w["path"] is None and str(w["dst"]) in existing[w["tree"]]:
            plain[str(w["dst"])].append(w)
    for path, group in plain.items():
        if path in claimed:
            continue
        have = exp_info.get(path, {}).get("File:ImageDataHash")
        match = [w for w in group if w["src"].get("File:ImageDataHash") == have]
        winner = min(match or group, key=lambda w: len(problems(w, exp_info.get(path, {}), w["src"], log)))
        winner["path"] = path
        claimed.add(path)

    counts = {t: collections.Counter() for t in existing}
    reasons = {t: collections.Counter() for t in existing}
    redo_bytes = collections.Counter()
    unverified = collections.Counter()
    rows = []
    for w in wants:
        tree = w["tree"]
        source = sources[w["asset"]["id"]]
        if w["path"] is None:
            state, why = "missing", []
        else:
            have = exp_info.get(w["path"])
            if have is None:
                state, why = "stale", ["unreadable"]
            else:
                why = problems(w, have, w["src"], log)
                if w["ext"] in ea.NOEMBED_EXTS and os.path.getsize(w["path"]) != source.stat().st_size:
                    why.append("image differs")
                if not why and abs(os.path.getmtime(w["path"]) - w["mtime"]) > 2:
                    state = "file date only"
                else:
                    state = "stale" if why else "good"
                if not w["src"].get("File:ImageDataHash") and w["ext"] not in ea.NOEMBED_EXTS:
                    unverified[tree] += 1
        counts[tree][state] += 1
        reasons[tree].update(why)
        if state in ("stale", "missing"):
            redo_bytes[tree] += source.stat().st_size
        if state != "good":
            rows.append((tree, state, ",".join(why), w["asset"]["id"], w["path"] or str(w["dst"])))

    for tree, files in existing.items():
        for path in sorted(files - claimed):
            counts[tree]["surplus"] += 1
            rows.append((tree, "surplus", "", "", path))

    args.report.mkdir(parents=True, exist_ok=True)
    lines = [f"Assets in Immich: {len(assets)}"]
    for tree, files in existing.items():
        lines.append(f"\nexport_{tree}: {len(files)} files now")
        for state in ("good", "file date only", "stale", "missing", "surplus"):
            lines.append(f"  {state:15s} {counts[tree][state]:7d}")
        lines.append(f"  to rewrite or add: {redo_bytes[tree] / 1e9:.1f} GB")
        lines.append(f"  compared without an image-data check: {unverified[tree]}")
        for why, n in reasons[tree].most_common():
            lines.append(f"  stale because of {why}: {n}")
    lines.append(f"\nErrors: {len(log.errors)}")
    (args.report / "summary.txt").write_text("\n".join(lines) + "\n")
    (args.report / "details.tsv").write_text("".join("\t".join(r) + "\n" for r in rows))
    (args.report / "errors.txt").write_text("".join(e + "\n" for e in log.errors))
    print("\n" + "\n".join(lines))


if __name__ == "__main__":
    sys.exit(main())
