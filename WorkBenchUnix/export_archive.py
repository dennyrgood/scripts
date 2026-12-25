#!/usr/bin/env python3
# export_archive.py
# Created: 2026-06-23 17:48 UTC
# Modified: 2026-12-25 UTC
#
# Export script: pulls asset/people/album data from the live immich API,
# writes photos into one or both of:
#   --multi-output : People/<name>/, Events/<album>/, UnMatched/  (one
#                    copy per person/album the photo belongs to; written
#                    once and hard-linked, so they take no extra disk space)
#   --flat-output  : Archive/<YYYY>/                              (single
#                    canonical copy per photo, full metadata regardless)
# Both copies get the SAME full metadata (all people, all albums) embedded
# via exiftool. NEVER modifies immich originals — only writes into copies
# under the given output paths.
#
# Dates: the camera's own time in the file is KEPT when Immich's is within a day
# of it (Immich often shows it shifted to another time zone). Immich's date is
# used when the file has none, or differs by a day or more (a deliberate fix).
#
# Immich does not change originals: a date, location or rotation fixed in Immich
# lives only in its database and XMP sidecars. So each copy also gets those
# written INTO the file (only where the file disagrees), and its filesystem
# date set from Immich. AVI/MPG/M2TS cannot be written by exiftool: those get
# the filesystem date only (logged as NOEMBED).
#
# Supports --only-person / --only-album filters (exact name or "prefix*"
# wildcard, case-insensitive) and --dry-run (writes nothing, logs what it
# would do). All progress goes to a log file; all errors go to a separate
# error file. Nothing is printed to the screen except a final summary line.

import argparse
import collections
import concurrent.futures
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import types
from datetime import datetime, timedelta, timezone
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
EXIFTOOL_TIMEOUT_SECONDS = 300   # rewriting a multi-GB video is slow
NOEMBED_EXTS = {"avi", "mpg", "mpeg", "m2ts", "mts"}   # exiftool cannot write these
VIDEO_EXTS = {"mp4", "mov", "m4v", "3gp"}
WORKERS = 6   # photos handled at the same time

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
        self._lock = threading.Lock()

    def log(self, msg: str):
        with self._lock:
            self._log_fh.write(msg + "\n")
            self.log_line_count += 1

    def error(self, msg: str):
        with self._lock:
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
    changed), so a failed lookup is an error and never looks like an empty album.
    Immich 2 can repeat some photos and skip others between pages when dates are equal
    (fixed in 3), so the second try also reads the album in the opposite order."""
    for orders in (("desc",), ("desc", "asc")):
        found = {}
        for visibility, order in ((v, o) for v in ("timeline", "archive") for o in orders):
            page = 1
            while page:
                r = api_post("/search/metadata", {"albumIds": [album_id], "visibility": visibility, "order": order,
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
    """Every photo and video, checked against Immich's own count (read again
    once, in case something was just added), so a short read is an error."""
    for _ in range(2):
        assets = read_assets()
        expected = api_get("/assets/statistics", {"isTrashed": "false"})["total"]
        if len(assets) == expected:
            return assets
    raise RuntimeError(f"read {len(assets)} photos, Immich counts {expected}")


def read_assets() -> list:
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


def write_manifest(root: Path, jobs: list[dict], albums: dict):
    """What each exported file came from, written beside the output tree
    (export_flat.manifest.json), never inside it. The Google Photos sync works
    from this: ids stay the same when a file is rewritten or an album renamed."""
    album_ids = collections.defaultdict(list)
    for album_id, album in albums.items():
        for aid in album["assets"]:
            album_ids[aid].append(album_id)
    photos = {}
    for job in jobs:
        asset, exif = job["asset"], job["asset"].get("exifInfo") or {}
        paths = [str(dst.relative_to(root)) for r, dst in job["targets"] if r == root]
        if not job.get("done") or not paths:
            continue
        photos[asset["id"]] = {
            "paths": paths, "type": asset.get("type"), "checksum": asset.get("checksum"),
            "taken": (job["taken"] or immich_times(asset)[0]).strftime("%Y-%m-%d %H:%M:%S"),
            "rotation": [t for t in job["fixes"] if "Orientation" in t or "Rotation" in t],
            "gps": [exif.get("latitude"), exif.get("longitude")],
            "description": exif.get("description") or "",
            "albums": sorted(album_ids[asset["id"]]),
        }
    target = root.with_name(root.name + ".manifest.json")
    tmp = target.with_name(target.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"created": datetime.now(timezone.utc).isoformat(),
                   "albums": {i: a["name"] for i, a in albums.items()}, "photos": photos}, fh)
    tmp.replace(target)


def build_album_lookup(albums: dict) -> dict:
    mapping = {}
    for a in albums.values():
        for aid in a["assets"]:
            mapping.setdefault(aid, []).append(a["name"])
    return {aid: sorted(names) for aid, names in mapping.items()}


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


INFO_TAGS = ["-FileTypeExtension", "-DateTimeOriginal", "-CreateDate", "-CreationDate",
             "-Composite:GPSLatitude", "-Composite:GPSLongitude", "-EXIF:Orientation", "-QuickTime:Rotation"]


def read_file_infos(paths: list[Path], tags: list[str] = INFO_TAGS) -> dict:
    """{path: what the file says about itself}, read many files per exiftool run."""
    names = sorted({str(p) for p in paths})

    def batch(part):
        cmd = ["exiftool", "-j", "-n", "-G0", "-api", "LargeFileSupport=1",
               "-charset", "filename=utf8", *tags, "-@", "-"]
        r = subprocess.run(cmd, input="\n".join(part), capture_output=True, text=True, errors="replace")
        return json.loads(r.stdout) if r.stdout.strip() else []

    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        parts = pool.map(batch, [names[i:i + 200] for i in range(0, len(names), 200)])
        return {row["SourceFile"]: row for rows in parts for row in rows}


def read_file_info(src: Path, logger: Logger) -> dict:
    """Read, once per asset, what the SOURCE file says about itself: real type,
    dates, location, rotation. Read once because every copy is identical.
    Returns {} if unreadable (logged, non-fatal)."""
    ok, stdout = run_exiftool(
        ["exiftool", "-j", "-n", "-G0", "-api", "LargeFileSupport=1",
         *INFO_TAGS, str(src)],
        f"reading {src}", logger,
    )
    if not ok or not stdout.strip():
        return {}
    return json.loads(stdout)[0]


def with_real_extension(dst: Path, real_ext: str, logger: Logger) -> Path:
    """Return dst with its extension corrected to real_ext (determined once per
    asset by read_file_info()), BEFORE anything is written.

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


# ---------- Immich's date / location / rotation -> tags for the copy ----------

# EXIF Orientation <-> degrees clockwise. Mirrored values form their own cycle.
_ORIENT_CYCLES = ([1, 6, 3, 8], [2, 7, 4, 5])


def rotate_orientation(current: int, angle_cw: int) -> int:
    for cycle in _ORIENT_CYCLES:
        if current in cycle:
            return cycle[(cycle.index(current) + angle_cw // 90) % 4]
    return rotate_orientation(1, angle_cw)


def parse_iso(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def immich_times(asset: dict) -> tuple[datetime, datetime, str]:
    """(local wall-clock time, UTC instant, offset like '+02:00' or '' if
    Immich has no time zone for this asset)."""
    local = parse_iso(asset["localDateTime"]).replace(tzinfo=None)
    utc = parse_iso(asset["fileCreatedAt"]).astimezone(timezone.utc)
    offset = ""
    if asset.get("exifInfo", {}).get("timeZone"):
        minutes = round((local - utc.replace(tzinfo=None)).total_seconds() / 60)
        if abs(minutes) <= 14 * 60:
            sign = "-" if minutes < 0 else "+"
            offset = f"{sign}{abs(minutes) // 60:02d}:{abs(minutes) % 60:02d}"
    return local, utc, offset


def file_instant(info: dict) -> datetime | None:
    """A video's own date as a UTC instant. Keys:CreationDate carries an
    offset; QuickTime:CreateDate is UTC by specification."""
    for key in ("QuickTime:CreationDate", "QuickTime:CreateDate"):
        m = re.match(r"(\d{4}):(\d\d):(\d\d) (\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)?", str(info.get(key, "")))
        if m and m.group(1) != "0000":
            tz = m.group(5) or "+00:00"
            return parse_iso(f"{m[1]}-{m[2]}-{m[3]}T{m[4]}{'+00:00' if tz == 'Z' else tz}")
    return None


def camera_time(asset: dict, info: dict, ext: str) -> datetime | None:
    """The file's own wall-clock time, if it is the one to keep: present and
    within a day of Immich's. None means use Immich's date. Not for videos,
    whose dates are UTC and are compared as instants."""
    if ext in VIDEO_EXTS:
        return None
    local = immich_times(asset)[0]
    for key in ("EXIF:DateTimeOriginal", "XMP:DateTimeOriginal", "EXIF:CreateDate"):
        try:
            have = datetime.strptime(str(info.get(key, ""))[:19], "%Y:%m:%d %H:%M:%S")
        except ValueError:
            continue
        return have if abs(local - have) < timedelta(days=1) else None
    return None


def date_tags(asset: dict, info: dict, ext: str) -> list[str]:
    local, utc, offset = immich_times(asset)
    kept = camera_time(asset, info, ext)
    if kept:
        local, offset = kept, ""
    stamp = local.strftime("%Y:%m:%d %H:%M:%S")

    if ext in VIDEO_EXTS:
        have = file_instant(info)
        if have is not None and abs((have - utc).total_seconds()) < 60:
            return []
        utc_stamp = utc.strftime("%Y:%m:%d %H:%M:%S")
        tags = [f"-QuickTime:{t}={utc_stamp}" for t in
                ("CreateDate", "ModifyDate", "TrackCreateDate", "MediaCreateDate")]
        tags.append(f"-Keys:CreationDate={stamp}{offset or '+00:00'}")
        return tags

    have = str(info.get("EXIF:DateTimeOriginal") or info.get("XMP:DateTimeOriginal") or "")
    if have[:19] == stamp:
        return []
    tags = [
        f"-EXIF:DateTimeOriginal={stamp}",
        f"-EXIF:CreateDate={stamp}",
        f"-XMP-exif:DateTimeOriginal={stamp}{offset}",
        f"-XMP-photoshop:DateCreated={stamp}{offset}",
        f"-IPTC:DateCreated={local.strftime('%Y:%m:%d')}",
        f"-IPTC:TimeCreated={local.strftime('%H:%M:%S')}{offset}",
    ]
    if offset:
        tags.append(f"-EXIF:OffsetTimeOriginal={offset}")
    return tags


def gps_tags(asset: dict, info: dict, ext: str) -> list[str]:
    exif = asset.get("exifInfo", {})
    lat, lon = exif.get("latitude"), exif.get("longitude")
    if lat is None or lon is None:
        return []
    have_lat, have_lon = info.get("Composite:GPSLatitude"), info.get("Composite:GPSLongitude")
    if (have_lat is not None and have_lon is not None
            and abs(float(have_lat) - lat) < 0.0005 and abs(float(have_lon) - lon) < 0.0005):
        return []
    if ext in VIDEO_EXTS:
        return [f"-Keys:GPSCoordinates={lat}, {lon}"]
    return [
        f"-EXIF:GPSLatitude={abs(lat)}", f"-EXIF:GPSLatitudeRef={'S' if lat < 0 else 'N'}",
        f"-EXIF:GPSLongitude={abs(lon)}", f"-EXIF:GPSLongitudeRef={'W' if lon < 0 else 'E'}",
    ]


def rotation_tags(asset: dict, info: dict, ext: str, logger: Logger) -> list[str]:
    """Apply Immich's non-destructive rotate edits to the copy's orientation.
    No pixels are re-encoded."""
    if not asset.get("isEdited"):
        return []
    edits = api_get(f"/assets/{asset['id']}/edits").get("edits", [])
    angle = 0
    for e in edits:
        if e.get("action") == "rotate":
            angle += int(e.get("parameters", {}).get("angle", 0))
        else:
            logger.error(f"asset {asset['id']}: Immich edit '{e.get('action')}' is not exported")
    angle %= 360
    if not angle:
        return []
    tags = []
    if ext in ("heic", "heif"):
        # HEIC viewers follow the container's rotation (counter-clockwise), not EXIF.
        if info.get("QuickTime:Rotation") is None:
            logger.error(f"asset {asset['id']}: HEIC without a rotation field -- left unturned")
            return []
        tags.append(f"-QuickTime:Rotation#={(int(info['QuickTime:Rotation']) - angle) % 360}")
        if info.get("EXIF:Orientation") is None:
            return tags
    elif ext not in ("jpg", "jpeg", "tif", "tiff", "arw"):
        logger.log(f"ROTATE? {asset['id']} is {ext}: some viewers ignore its orientation tag")
    current = int(info.get("EXIF:Orientation") or 1)
    tags.append(f"-IFD0:Orientation#={rotate_orientation(current, angle)}")
    return tags


def write_metadata(path: Path, description: str, keywords: list[str], fixes: list[str],
                    logger: Logger, dry_run: bool) -> bool:
    """Returns True if metadata was written successfully (or dry-run, where
    nothing is attempted). Returns False on any failure -- callers must use
    this to decide whether to log a success line."""
    if dry_run:
        return True
    if path.suffix.lstrip(".").lower() in NOEMBED_EXTS:
        logger.log(f"NOEMBED {path} (format cannot be written; filesystem date only)")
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
    cmd += fixes
    cmd.append(str(path))
    problems = []
    ok, _ = run_exiftool(cmd, f"writing metadata to {path}", types.SimpleNamespace(error=problems.append))
    if not ok and path.suffix.lower() in (".jpg", ".jpeg"):
        # Damaged metadata block: rebuild it from what is readable (the picture
        # itself is not touched), then try once more.
        run_exiftool(["exiftool", "-overwrite_original", "-m", "-all=", "-tagsfromfile", "@",
                      "-all:all", "-unsafe", "-icc_profile", str(path)], f"repairing {path}", logger)
        ok, _ = run_exiftool(cmd, f"writing metadata to {path} after repair", logger)
        if ok:
            logger.log(f"REPAIRED {path}")
    elif not ok:
        for problem in problems:
            logger.error(problem)
    return ok


def set_file_date(path: Path, asset: dict, taken: datetime | None, logger: Logger, dry_run: bool):
    """Filesystem date = when the photo was taken, so sort-by-date works in
    plain file browsers. Done last: writing metadata resets it."""
    if dry_run:
        return
    try:
        # A kept camera time has no time zone: read it as this machine's local time.
        ts = taken.timestamp() if taken else parse_iso(asset["fileCreatedAt"]).timestamp()
        os.utime(path, (ts, ts))
    except (OSError, ValueError, KeyError) as e:
        logger.error(f"Could not set file date on {path}: {e}")


def build_description(existing: str, people: list[str], albums: list[str]) -> str:
    parts = []
    if existing:
        parts.append(existing)
    if people:
        parts.append("\nPeople:\n" + ", ".join(people))
    if albums:
        parts.append("\nEvents:\n" + ", ".join(albums))
    return "\n".join(parts)


def make_dest_filename(asset: dict, src: Path, taken: datetime | None = None) -> str:
    date_str = (
        (taken.strftime("%Y-%m-%d") if taken else "")
        or asset.get("localDateTime", "")[:10]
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
         "date_fixed": 0, "gps_added": 0, "rotated": 0,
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


# ---------- naming ----------

def safe_name(name: str) -> str:
    """A folder or file name that also works on Windows and exFAT drives."""
    name = re.sub(r"[?*]", "", name.replace('"', "'"))
    name = re.sub(r"[<>:/\\|\x00-\x1f]", "-", name)
    return re.sub(r"\s+", " ", name).strip().rstrip(".") or "_"


def folder_names(names) -> dict:
    """{real name: folder name}, never giving two names the same folder."""
    result, used = {}, set()
    for name in sorted(set(names)):
        folder, n = safe_name(name), 2
        while folder.lower() in used:
            folder, n = f"{safe_name(name)} ({n})", n + 1
        used.add(folder.lower())
        result[name] = folder
    return result


def unique_path(dst: Path, asset_id: str, used: set) -> Path:
    """Same date and name as another photo: add part of the id. Upper and lower
    case count as the same, because they do on Windows and exFAT."""
    for path in (dst, dst.with_name(f"{dst.stem}_{asset_id[:6]}{dst.suffix}"),
                 dst.with_name(f"{dst.stem}_{asset_id}{dst.suffix}")):
        if str(path).lower() not in used:
            used.add(str(path).lower())
            return path
    raise RuntimeError(f"no free name for {dst}")


def plan(assets: list, album_map: dict, multi_root: Path | None, flat_root: Path | None,
         logger: Logger) -> list[dict]:
    """Decide every file name before anything is written. Oldest upload first, so
    a photo keeps its name when a same-named one is added later."""
    infos = read_file_infos([resolve_original_path(a) for a in assets])
    people_map = {a["id"]: resolve_people(a) for a in assets}
    people_dirs = folder_names(n for names in people_map.values() for n in names)
    album_dirs = folder_names(n for names in album_map.values() for n in names)
    used, jobs = set(), []
    for asset in sorted(assets, key=lambda a: (a.get("createdAt") or "", a["id"])):
        aid, src = asset["id"], resolve_original_path(asset)
        people, albums = people_map[aid], album_map.get(aid, [])
        info = infos.get(str(src)) or read_file_info(src, logger)
        real_ext = str(info.get("File:FileTypeExtension") or src.suffix.lstrip(".")).lower()
        taken = camera_time(asset, info, real_ext)
        name = safe_name(make_dest_filename(asset, src, taken))
        folders = []
        if flat_root is not None:
            folders.append((flat_root, flat_root / "Archive" / (name[:4] if name[:4].isdigit() else "0000")))
        if multi_root is not None:
            folders += [(multi_root, multi_root / "People" / people_dirs[p]) for p in people]
            folders += [(multi_root, multi_root / "Events" / album_dirs[a]) for a in albums]
            if not people and not albums:
                folders.append((multi_root, multi_root / UNMATCHED_DIRNAME))
        jobs.append({
            "asset": asset, "src": src, "info": info, "ext": real_ext, "taken": taken, "fixes": [],
            "desc": build_description((asset.get("exifInfo") or {}).get("description") or "", people, albums),
            "keywords": people + albums,
            "targets": [(root, unique_path(with_real_extension(folder / name, real_ext, logger), aid, used))
                        for root, folder in folders],
        })
        note_description_names(asset, src, people, albums)
    return jobs


def note_description_names(asset: dict, src: Path, people: list[str], albums: list[str]):
    base_people = immich_people(asset)
    extra = [p for p in people if p not in base_people]
    STATS["assets"] += 1
    if extra:
        STATS["gained"] += 1
        STATS["per_name"].update(extra)
        if not base_people and not albums:
            STATS["left_unmatched"] += 1
        if len(STATS["examples"]) < 15:
            STATS["examples"].append((asset.get("originalFileName") or src.name, extra))


# ---------- per-asset processing ----------

def link_or_copy(first: Path, dst: Path, allowed_root: Path):
    if not dst.resolve().is_relative_to(allowed_root.resolve()):
        raise RuntimeError(f"Refusing to write outside allowed root {allowed_root}: {dst}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(first, dst)
    except FileExistsError:
        raise
    except OSError:   # other disk, or one that has no hard links
        shutil.copy2(first, dst)


def publish(job: dict, logger: Logger, dry_run: bool):
    """Write one photo once, with its metadata, then link it into its other folders."""
    asset, info, ext = job["asset"], job["info"], job["ext"]
    if info and ext not in NOEMBED_EXTS:
        dates = date_tags(asset, info, ext)
        gps = gps_tags(asset, info, ext)
        turn = rotation_tags(asset, info, ext, logger)
        job["fixes"] = dates + gps + turn
        job["fixed"] = (bool(dates), bool(gps), bool(turn))
    (root, first), *others = job["targets"]
    if not safe_copy(job["src"], first, root, logger, dry_run):
        return
    write_metadata(first, job["desc"], job["keywords"], job["fixes"], logger, dry_run)
    set_file_date(first, asset, job["taken"], logger, dry_run)
    if not dry_run:
        for other_root, dst in others:
            link_or_copy(first, dst, other_root)
    for _, dst in job["targets"]:
        logger.log(f"{'[DRY RUN] ' if dry_run else ''}FILE {dst}  | keywords: {', '.join(job['keywords']) or '(none)'}")
    job["done"] = True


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
    for p in output_paths:
        if not args.dry_run and p.is_dir() and any(p.iterdir()):
            sys.exit(f"ERROR: {p} is not empty. Export into an empty folder.")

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

    jobs = plan(assets, album_map, args.multi_output, args.flat_output, logger)

    def run(job):
        try:
            publish(job, logger, args.dry_run)
        except Exception as e:
            logger.error(f"Unhandled error on asset {job['asset'].get('id', '?')}: {e}")

    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        list(pool.map(run, jobs))
    for job in jobs:
        for key, fixed in zip(("date_fixed", "gps_added", "rotated"), job.get("fixed", ())):
            STATS[key] += fixed
    failed = sum(not job.get("done") for job in jobs)

    if not args.dry_run:
        for root in output_paths:
            write_manifest(root, jobs, albums)

    logger.log(f"FIXES (queued): dates {STATS['date_fixed']}, locations {STATS['gps_added']}, "
               f"rotations {STATS['rotated']}")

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
    if failed:
        print(f"{failed} photos were NOT exported.")
        sys.exit(1)


if __name__ == "__main__":
    main()

# 2026-06-30 UTC: path updated win-d -> immich-data (mount rename)
