#!/usr/bin/env python3
# export_archive.py
# Created: 2026-06-23 17:48 UTC
# Modified: 2026-06-25 06:15 UTC
#
# Export script: pulls asset/people/album data from the live immich API,
# writes photos into one or both of:
#   --multi-output : People/<name>/, Events/<album>/, UnMatched/  (duplicated
#                    copies, one per person/album the photo belongs to)
#   --flat-output  : Archive/<YYYY>/                              (single
#                    canonical copy per photo, full metadata regardless)
# Both copies get the SAME full metadata (all people, all albums) embedded
# via exiftool. NEVER modifies immich originals — only writes into copies
# under the given output paths.
#
# Supports --only-person / --only-album filters (exact name or "prefix*"
# wildcard, case-insensitive) and --dry-run (writes nothing, logs what it
# would do). All progress goes to a log file; all errors go to a separate
# error file. Nothing is printed to the screen except a final summary line.

import argparse
import collections
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import requests

IMMICH_URL = os.environ.get("IMMICH_URL", "http://localhost:2283")  # override to dry-run from another box
def _load_api_key():
    """Immich API key from $IMMICH_API_KEY or ~/.config/immich/tools.key (never hardcoded)."""
    k = os.environ.get("IMMICH_API_KEY", "").strip()
    if not k:
        p = Path(os.environ.get("IMMICH_KEY_FILE", Path.home() / ".config" / "immich" / "tools.key"))
        if p.is_file():
            k = p.read_text().strip()
    if not k:
        sys.exit("No Immich API key: set IMMICH_API_KEY or create ~/.config/immich/tools.key")
    return k


API_KEY = _load_api_key()
IMMICH_ORIGINALS_PATH = Path("/mnt/immich-data/immich/images/upload")
HEADERS = {"x-api-key": API_KEY}

UNMATCHED_DIRNAME = "UnMatched"
LOG_DIR = Path.home() / ".cache" / "immich-export"
EXIFTOOL_TIMEOUT_SECONDS = 30

# Immich's API returns originalPath as an absolute path INSIDE the docker
# container (e.g. /data/upload/<owner-id>/<xx>/<yy>/<uuid>.jpg). On the host
# filesystem, the actual file lives at IMMICH_ORIGINALS_PATH joined with
# whatever comes after this container-internal prefix. This prefix must
# match your docker-compose.yml UPLOAD_LOCATION mapping.
CONTAINER_UPLOAD_PREFIX = "/data/upload/"


def resolve_original_path(asset: dict) -> Path:
    original_path = asset["originalPath"]
    if original_path.startswith(CONTAINER_UPLOAD_PREFIX):
        relative = original_path[len(CONTAINER_UPLOAD_PREFIX):]
    else:
        # Fallback: strip any leading slash so the join below is relative,
        # not absolute (an absolute right-hand side silently discards the
        # left side in pathlib joins).
        relative = original_path.lstrip("/")
    return IMMICH_ORIGINALS_PATH / relative


# ---------- logging ----------

class Logger:
    """Routes progress lines to a log file and errors to a separate error
    file. Nothing goes to stdout except the final summary."""

    def __init__(self, dry_run: bool):
        LOG_DIR.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        prefix = "dryrun_" if dry_run else ""
        self.log_path = LOG_DIR / f"{prefix}export_log_{ts}.txt"
        self.err_path = LOG_DIR / f"{prefix}export_errors_{ts}.txt"
        self._log_fh = open(self.log_path, "w", encoding="utf-8")
        self._err_fh = open(self.err_path, "w", encoding="utf-8")
        self.error_count = 0
        self.log_line_count = 0

    def log(self, msg: str):
        self._log_fh.write(msg + "\n")
        self.log_line_count += 1

    def error(self, msg: str):
        self._err_fh.write(msg + "\n")
        self.error_count += 1

    def close(self):
        self._log_fh.close()
        self._err_fh.close()


# ---------- immich API ----------

def check_response_status(r: requests.Response):
    """Raise a clear, actionable error on 401 specifically -- this almost
    always means API_KEY at the top of this script is still the placeholder
    value or has gone stale (e.g. after an Immich restart), not a real code
    bug. Checking the key is the first thing to do before chasing anything
    else."""
    if r.status_code == 401:
        raise RuntimeError(
            "\n\n*** 401 Unauthorized from Immich API ***\n"
            "IDIOT-CHECK: Did you set the real API_KEY near the top of this "
            "script? Look for: API_KEY = \"PUT_KEY_HERE\"\n"
            "If it's already set, the key may have gone stale after an "
            "Immich restart -- generate a fresh one from the Immich web UI "
            "(Account Settings -> API Keys) and update it here.\n"
        )
    r.raise_for_status()


def api_get(path: str, params: dict | None = None) -> dict:
    r = requests.get(f"{IMMICH_URL}/api{path}", headers=HEADERS, params=params, timeout=60)
    check_response_status(r)
    return r.json()


def api_post(path: str, body: dict) -> dict:
    r = requests.post(f"{IMMICH_URL}/api{path}", headers=HEADERS, json=body, timeout=60)
    check_response_status(r)
    return r.json()


def album_assets(album_id: str, count: int | None = None) -> list:
    """All photos in an album. Immich 3 and later no longer list photos in GET /albums/{id},
    so ask search (works on 2, 3 and 4).
    Checked against Immich's own count (read again once, in case the album just
    changed), so a failed lookup is an error and never looks like an empty album."""
    for _ in range(2):
        found = {}
        for visibility in ("timeline", "archive"):
            page = 1
            while page:
                r = api_post("/search/metadata", {"albumIds": [album_id], "visibility": visibility,
                                                  "size": 1000, "page": int(page)})["assets"]
                found.update((a["id"], a) for a in r["items"])
                page = r.get("nextPage")
        if count is None:
            count = next(a["assetCount"] for a in api_get("/albums") if a["id"] == album_id)
        if len(found) == count:
            return list(found.values())
        expected, count = count, None
    raise RuntimeError(f"album {album_id}: found {len(found)} photos, Immich counts {expected}")


def get_albums() -> dict:
    # /api/albums returns [{id, albumName, assetCount, ...}], without the photos.
    data = api_get("/albums")
    albums = {}
    for album in data:
        albums[album["id"]] = {
            "name": album["albumName"],
            "assets": {a["id"] for a in album_assets(album["id"], album["assetCount"])},
        }
    return albums


def get_assets() -> list:
    # CRITICAL: withPeople and withExif must be True or those fields are absent.
    # /search/metadata returns only visibility=timeline photos by default, so archived
    # photos (706 on 2026-12-19, mostly 2018-2019) were silently never exported.
    # Ask for timeline AND archive. hidden (live-photo video halves) and locked stay out.
    assets = {}
    for visibility in ("timeline", "archive"):
        page = 1
        while True:
            body = {"page": page, "size": 1000, "withPeople": True, "withExif": True,
                    "visibility": visibility}
            data = api_post("/search/metadata", body)
            items = data.get("assets", {}).get("items", [])
            if not items:
                break
            for it in items:
                assets[it["id"]] = it
            if len(items) < 1000:
                break
            page += 1
    return list(assets.values())


def build_album_lookup(albums: dict) -> dict:
    mapping = {}
    for a in albums.values():
        for aid in a["assets"]:
            mapping.setdefault(aid, []).append(a["name"])
    return mapping


# ---------- name matching (exact or "prefix*" wildcard, case-insensitive) ----------

def name_matches(candidate: str, pattern: str) -> bool:
    if not candidate:
        return False
    candidate_l = candidate.lower()
    pattern_l = pattern.lower()
    if pattern_l.endswith("*"):
        return candidate_l.startswith(pattern_l[:-1])
    return candidate_l == pattern_l


# ---------- metadata ----------

def run_exiftool(cmd: list[str], description: str, logger: Logger) -> tuple[bool, str]:
    """Run an exiftool command with a timeout, and if it times out, attempt
    to kill it AND VERIFY the kill actually worked -- subprocess.run()'s
    built-in timeout handling sends SIGKILL but does not confirm the process
    actually died, which is exactly the gap that let a hung exiftool process
    run undetected for hours, consuming a full CPU core, during this
    project's development. Returns (success, stdout_or_empty)."""
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        stdout, stderr = proc.communicate(timeout=EXIFTOOL_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        proc.kill()
        try:
            proc.communicate(timeout=5)
            logger.error(f"exiftool TIMED OUT after {EXIFTOOL_TIMEOUT_SECONDS}s on {description} "
                         f"(PID {proc.pid}) -- killed successfully")
        except subprocess.TimeoutExpired:
            logger.error(f"exiftool TIMED OUT after {EXIFTOOL_TIMEOUT_SECONDS}s on {description} "
                         f"(PID {proc.pid}) -- DID NOT DIE after SIGKILL. This process is now "
                         f"a zombie consuming CPU. The system may be degraded. Check manually: "
                         f"ps -p {proc.pid}")
        return False, ""

    if proc.returncode != 0:
        logger.error(f"exiftool failed on {description}: {stderr.strip()}")
        return False, ""
    return True, stdout


def detect_real_extension(src: Path, logger: Logger) -> str:
    """Detect the real file type of the SOURCE file once per asset, returning
    just the correct extension (e.g. 'jpg'). This replaces re-detecting the
    same thing once per fan-out target in multi-output, which was launching
    an extra exiftool process per person/album for files that are identical
    in content -- a real, measured ~30% of total exiftool calls in a typical
    run. Returns the current extension unchanged if detection fails or the
    source can't be read (failure is logged but non-fatal; downstream copies
    will simply keep their original extension)."""
    ok, stdout = run_exiftool(
        ["exiftool", "-FileTypeExtension", "-s3", str(src)],
        f"detecting file type for {src}", logger,
    )
    if not ok or not stdout.strip():
        return src.suffix.lstrip(".").lower()
    return stdout.strip().lower()


def with_real_extension(dst: Path, real_ext: str, logger: Logger) -> Path:
    """Return dst with its extension corrected to real_ext (determined once per
    asset by detect_real_extension()), BEFORE anything is written.

    2026-12-18: this used to be apply_known_extension(), which copied the file
    under its claimed name and renamed it afterwards. resolve_dest() only checked
    the claimed name, and Path.rename() silently replaces an existing file, so two
    different photos with the same date+name (e.g. two IMG_7343.PNG that are really
    JPEGs) both landed on ..._IMG_7343.jpg and the second overwrote the first --
    15 photos missing from export_flat and 13 from export_multi on the 2026-12-18
    rebuild, with no error logged. Fixing the name first means resolve_dest()
    sees the real final name and gives a collision its _<id6> suffix instead."""
    current_ext = dst.suffix.lstrip(".").lower()
    if real_ext and real_ext != current_ext:
        new_dst = dst.with_suffix(f".{real_ext}")
        logger.log(f"FIXEXT {dst} -> {new_dst} (extension said {current_ext}, actually {real_ext})")
        return new_dst
    return dst


def write_metadata(path: Path, description: str, keywords: list[str], logger: Logger, dry_run: bool) -> bool:
    """Returns True if metadata was written successfully (or dry-run, where
    nothing is attempted). Returns False on any failure -- callers must use
    this to decide whether to log a success line."""
    if dry_run:
        return True
    cmd = [
        "exiftool", "-overwrite_original", "-m",
        "-api", "LargeFileSupport=1",   # big videos (e.g. 360 .mp4) fail without it
        f"-EXIF:ImageDescription={description}",
        f"-IPTC:Caption-Abstract={description}",
        f"-XMP-dc:Description={description}",
    ]
    for kw in keywords:
        cmd += [f"-IPTC:Keywords+={kw}", f"-XMP-dc:Subject+={kw}"]
    cmd.append(str(path))
    ok, _ = run_exiftool(cmd, f"writing metadata to {path}", logger)
    return ok


def build_description(existing: str, people: list[str], albums: list[str]) -> str:
    parts = []
    if existing:
        parts.append(existing)
    if people:
        parts.append("\nPeople:\n" + ", ".join(people))
    if albums:
        parts.append("\nEvents:\n" + ", ".join(albums))
    return "\n".join(parts)


def make_dest_filename(asset: dict, src: Path) -> str:
    date_str = (
        asset.get("localDateTime", "")[:10]
        or asset.get("fileCreatedAt", "")[:10]
        or "0000-00-00"
    )
    original_name = asset.get("originalFileName") or src.name
    return f"{date_str}_{original_name}"


def immich_people(asset: dict) -> list[str]:
    # /api/assets/{id} confirmed: people[] entries already include "name"
    # inline -- no need to cross-reference a separate people_map by id.
    people = []
    for p in asset.get("people", []):
        name = p.get("name")
        if name:
            people.append(name)
    return list(dict.fromkeys(people))  # dedupe, preserve order


# ---------- names written in the description (2026-12) ----------
# Immich's face recognition misses people, so the user also types names into the
# description. A photo's people are the UNION of Immich's recognised people and
# any KNOWN name found in its description. "Known" = every named Immich person
# plus the names in Immich/people.json (the viewer's autocomplete list). A name
# in neither list (e.g. "Pam") is NOT matched and gets no folder; it stays in the
# description text. Matching is case-sensitive, on word boundaries, longest name
# first (so "Sarah Joy" wins over anything shorter inside it).

DEFAULT_PEOPLE_JSON = Path(__file__).resolve().parent.parent / "Immich" / "people.json"

_DESC_RE = None          # compiled alternation of known names, or None (feature off)
_DESC_FOLDER = {}        # name as written in a description -> People/<folder> name
STATS = {"assets": 0, "gained": 0, "left_unmatched": 0,
         "per_name": collections.Counter(), "examples": []}


def get_immich_person_names() -> list[str]:
    names, page = [], 1
    while True:
        data = api_get("/people", {"withHidden": "true", "size": 1000, "page": page})
        names += [p["name"] for p in data.get("people", []) if p.get("name")]
        if not data.get("hasNextPage"):
            return names
        page += 1


def init_description_names(people_json: Path, logger: Logger):
    """Build the matcher. A people.json name that Immich lacks but that is the
    written form of an Immich person (special_cases, e.g. Stephanie -> Steph)
    maps to that person's existing folder, so no second folder appears."""
    global _DESC_RE, _DESC_FOLDER
    folder = {n: n for n in get_immich_person_names() if not n.endswith("- hide")}
    immich = set(folder)
    try:
        with open(people_json, encoding="utf-8") as f:
            pj = json.load(f)
    except (OSError, ValueError) as e:
        logger.error(f"people.json unreadable ({people_json}): {e} -- matching Immich names only")
        pj = {}
    special = pj.get("special_cases", {})
    for n in pj.get("names", []):
        if n in immich:
            continue
        owners = [k for k, v in special.items() if v == n and k in immich]
        folder[n] = owners[0] if owners else n
    _DESC_FOLDER = folder
    toks = sorted(folder, key=len, reverse=True)
    _DESC_RE = re.compile(r"(?<!\w)(?:" + "|".join(re.escape(t) for t in toks) + r")(?!\w)")
    logger.log(f"description names: {len(immich)} Immich + {len(folder) - len(immich)} from {people_json.name}")


def names_in_description(text: str) -> list[str]:
    if _DESC_RE is None or not text:
        return []
    return list(dict.fromkeys(_DESC_FOLDER[m.group(0)] for m in _DESC_RE.finditer(text)))


def resolve_people(asset: dict) -> list[str]:
    desc = asset.get("exifInfo", {}).get("description") or ""
    return list(dict.fromkeys(immich_people(asset) + names_in_description(desc)))


# ---------- safety ----------

def assert_paths_safe(output_paths: list[Path]):
    immich_path = IMMICH_ORIGINALS_PATH.resolve()
    for out in output_paths:
        out_resolved = out.resolve()
        assert not str(out_resolved).startswith(str(immich_path)), \
            f"Output path is inside immich originals -- refusing: {out}"
        assert not str(immich_path).startswith(str(out_resolved)), \
            f"immich originals is inside output path -- refusing: {out}"


def safe_copy(src: Path, dst: Path, allowed_root: Path, logger: Logger, dry_run: bool):
    dst_resolved = dst.resolve()
    allowed_resolved = allowed_root.resolve()
    if not str(dst_resolved).startswith(str(allowed_resolved)):
        logger.error(f"Refusing to write outside allowed root {allowed_root}: {dst}")
        return False
    if dry_run:
        return True
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        shutil.copy2(src, dst)
        return True
    except OSError as e:
        logger.error(f"Copy failed {src} -> {dst}: {e}")
        return False


def resolve_dest(dst: Path, asset_id: str) -> Path:
    if not dst.exists():
        return dst
    stem = dst.stem
    suffix = dst.suffix
    return dst.with_name(f"{stem}_{asset_id[:6]}{suffix}")


# ---------- per-asset processing ----------

def publish_multi(asset: dict, people: list[str], albums: list[str], src: Path,
                   dest_filename: str, real_ext: str, desc: str, keywords: list[str],
                   multi_root: Path, logger: Logger, dry_run: bool):
    targets = []
    for p in people:
        targets.append(multi_root / "People" / p / dest_filename)
    for a in albums:
        targets.append(multi_root / "Events" / a / dest_filename)
    if not targets:
        targets.append(multi_root / UNMATCHED_DIRNAME / dest_filename)

    for dst in targets:
        dst = resolve_dest(with_real_extension(dst, real_ext, logger), asset["id"])
        prefix = "[DRY RUN] " if dry_run else ""
        ok = safe_copy(src, dst, multi_root, logger, dry_run)
        if ok:
            metadata_ok = write_metadata(dst, desc, keywords, logger, dry_run)
            if metadata_ok:
                logger.log(f"{prefix}MULTI  {dst}  | keywords: {', '.join(keywords) if keywords else '(none)'}")


def publish_flat(asset: dict, src: Path, dest_filename: str, real_ext: str, desc: str,
                  keywords: list[str], flat_root: Path, logger: Logger, dry_run: bool):
    date_str = dest_filename[:4] if dest_filename[:4].isdigit() else "0000"
    dst = flat_root / "Archive" / date_str / dest_filename
    dst = resolve_dest(with_real_extension(dst, real_ext, logger), asset["id"])
    prefix = "[DRY RUN] " if dry_run else ""
    ok = safe_copy(src, dst, flat_root, logger, dry_run)
    if ok:
        metadata_ok = write_metadata(dst, desc, keywords, logger, dry_run)
        if metadata_ok:
            logger.log(f"{prefix}FLAT   {dst}  | keywords: {', '.join(keywords) if keywords else '(none)'}")


def publish_asset(asset: dict, album_map: dict, multi_root: Path | None,
                   flat_root: Path | None, logger: Logger, dry_run: bool):
    aid = asset["id"]
    src = resolve_original_path(asset)
    dest_filename = make_dest_filename(asset, src)

    base_people = immich_people(asset)
    people = resolve_people(asset)
    albums = album_map.get(aid, [])
    extra = [p for p in people if p not in base_people]
    STATS["assets"] += 1
    if extra:
        STATS["gained"] += 1
        STATS["per_name"].update(extra)
        if not base_people and not albums:
            STATS["left_unmatched"] += 1
        if len(STATS["examples"]) < 15:
            STATS["examples"].append((dest_filename, extra))

    existing_desc = asset.get("exifInfo", {}).get("description") or ""
    desc = build_description(existing_desc, people, albums)
    keywords = people + albums

    # Detect the real file type ONCE per asset (from the source), rather
    # than once per fan-out target -- the content doesn't change between
    # copies, so re-detecting it per copy was pure waste (measured ~30% of
    # total exiftool calls in a typical run).
    real_ext = "" if dry_run else detect_real_extension(src, logger)

    if multi_root is not None:
        publish_multi(asset, people, albums, src, dest_filename, real_ext, desc, keywords,
                      multi_root, logger, dry_run)

    if flat_root is not None:
        publish_flat(asset, src, dest_filename, real_ext, desc, keywords,
                     flat_root, logger, dry_run)


# ---------- filtering ----------

def filter_assets(assets: list, album_map: dict, only_person: str | None,
                   only_album: str | None) -> list:
    if not only_person and not only_album:
        return assets

    filtered = []
    for asset in assets:
        people = resolve_people(asset)
        albums = album_map.get(asset["id"], [])

        person_match = only_person and any(name_matches(p, only_person) for p in people)
        album_match = only_album and any(name_matches(a, only_album) for a in albums)

        if only_person and only_album:
            if person_match or album_match:
                filtered.append(asset)
        elif only_person:
            if person_match:
                filtered.append(asset)
        elif only_album:
            if album_match:
                filtered.append(asset)
    return filtered


# ---------- main ----------

def stamp_filesystem_dates(output_roots: list[Path], logger: Logger, dry_run: bool):
    """Run the exiftool filesystem date-stamp pass against each output root,
    per Appendix A: 'exiftool "-FileModifyDate<DateTimeOriginal" -r <root>'.
    Required so sort-by-date works correctly in plain file browsers, since
    shutil.copy2() leaves the filesystem mtime as the copy time, not the
    photo's actual date."""
    for root in output_roots:
        if not root.exists():
            continue
        prefix = "[DRY RUN] " if dry_run else ""
        logger.log(f"{prefix}STAMP  Running filesystem date-stamp pass on {root}")
        if dry_run:
            continue
        cmd = ["exiftool", "-api", "LargeFileSupport=1", "-FileModifyDate<DateTimeOriginal", "-r", str(root)]
        try:
            result = subprocess.run(cmd, check=True, capture_output=True, text=True)
            logger.log(f"STAMP  exiftool output: {result.stdout.strip()}")
        except subprocess.CalledProcessError as e:
            logger.error(f"Filesystem date-stamp pass failed on {root}: {e.stderr.strip()}")


def main():
    parser = argparse.ArgumentParser(description="Export immich library to archive folder(s).")
    parser.add_argument("--multi-output", type=Path, default=None,
                         help="Path for the multi-copy People/Events/UnMatched tree.")
    parser.add_argument("--flat-output", type=Path, default=None,
                         help="Path for the flat single-copy-per-photo archive.")
    parser.add_argument("--only-person", type=str, default=None,
                         help='Filter to assets tagged with a matching person. Exact name or "prefix*", case-insensitive.')
    parser.add_argument("--only-album", type=str, default=None,
                         help='Filter to assets in a matching album. Exact name or "prefix*", case-insensitive.')
    parser.add_argument("--dry-run", action="store_true",
                         help="Preview actions only -- writes nothing, logs what would happen.")
    parser.add_argument("--people-json", type=Path, default=DEFAULT_PEOPLE_JSON,
                         help="Names list (Immich/people.json) used to find names written in descriptions.")
    parser.add_argument("--no-description-names", action="store_true",
                         help="Old behaviour: use only people Immich recognised, ignore names in descriptions.")
    parser.add_argument("--limit", type=int, default=None,
                         help="Process at most N assets (applied after --only-person/--only-album filtering). For quick test runs.")
    args = parser.parse_args()

    if args.multi_output is None and args.flat_output is None:
        print("ERROR: at least one of --multi-output or --flat-output is required.", file=sys.stderr)
        sys.exit(1)

    output_paths = [p for p in (args.multi_output, args.flat_output) if p is not None]
    assert_paths_safe(output_paths)

    logger = Logger(dry_run=args.dry_run)
    logger.log(f"RUN {' '.join(sys.argv)}")

    if not args.no_description_names:
        init_description_names(args.people_json, logger)
    albums = get_albums()
    album_map = build_album_lookup(albums)
    assets = get_assets()
    assets = filter_assets(assets, album_map, args.only_person, args.only_album)
    if args.limit is not None:
        assets = assets[:args.limit]

    for asset in assets:
        try:
            publish_asset(asset, album_map, args.multi_output, args.flat_output,
                          logger, args.dry_run)
        except Exception as e:
            logger.error(f"Unhandled error on asset {asset.get('id', '?')}: {e}")

    stamp_filesystem_dates(output_paths, logger, args.dry_run)

    if not args.no_description_names:
        logger.log(f"DESCRIPTION NAMES: {STATS['gained']} of {STATS['assets']} assets gained a person from "
                   f"their description; {STATS['left_unmatched']} of those would have been UnMatched")
        for n, c in STATS["per_name"].most_common(60):
            logger.log(f"DESCRIPTION NAMES:   {c:6d}  {n}")
        if args.dry_run:
            print(f"Description names: {STATS['gained']} of {STATS['assets']} assets gain a person; "
                  f"{STATS['left_unmatched']} would leave UnMatched. Top names:")
            for n, c in STATS["per_name"].most_common(40):
                print(f"  {c:6d}  {n}")

    logger.close()
    print(f"Done. {len(assets)} assets processed. "
          f"{logger.log_line_count} log lines -> {logger.log_path}. "
          f"{logger.error_count} errors -> {logger.err_path}.")


if __name__ == "__main__":
    main()

# 2026-06-30 UTC: path updated win-d -> immich-data (mount rename)
