#!/usr/bin/env python3
"""Keep the family archive's Google Photos library the same as the Immich export.

    google_photos_upload.py signin             once, on a machine with a browser
    google_photos_upload.py sync --dry-run     say what would be done, change nothing
    google_photos_upload.py sync [--mail]      do it (cron on wbu, daily)
    google_photos_upload.py check              compare Google with what was sent

It works from export_flat and export_flat.manifest.json (written by
WorkBenchUnix/export_archive.py) and remembers in state.json which Google item
belongs to which Immich photo. The first upload is simply the first sync:

  new in Immich              uploaded, and added to its albums
  caption changed            changed in Google
  album renamed / changed    renamed; photos added or taken out
  date, rotation or picture  uploaded again; the old one goes to TOBETRASHED
  deleted from Immich        taken out of its albums and put in TOBETRASHED

Google lets no program delete a photo or an album. Empty TOBETRASHED by hand.

Google allows 10,000 requests a day, and a run stops at --day-limit. Run it daily:
each run goes on where the last one stopped, and once an export is fully in Google
it does nothing, silently, until the next export.
On wbu the export is rebuilt every Tuesday at 07:00 and cron runs the sync daily at
11:00 with --min-age 0, so a new export goes to Google the same day. Without that
option an export younger than --min-age hours is left alone.

The caption is the Immich description only. The export also writes "People:" and
"Events:" lines into each file and Google would show those, so they are taken out
of a temporary copy; the exported files are never changed. The copy also loses the
IPTC and Photoshop dates: on scans they can be the day of scanning, and Google seems
to prefer them to the date taken. A video that Google refuses is sent once more as
H.264, converted with the ffmpeg in Immich's Docker image. A VR180 video (3D, half a
sphere) loses its VR180 label in the copy: Google accepts it with the label but drops
it later. It then plays flat, both eyes side by side. Sign-in only accepts the
account named by --account, so a wrong browser login cannot send the photos into a
personal library. Standard library only; needs exiftool.
"""

import argparse
import base64
import collections
import fcntl
import glob
import hashlib
import html
import http.client
import http.server
import json
import mimetypes
import os
import secrets
import socket
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ACCOUNT = "mathesfamilyarchive@gmail.com"
MAIL_TO = "dennyrgood@yahoo.com"
CONF_DIR = Path.home() / ".config" / "family-archive"
TOKEN_FILE = CONF_DIR / "token.json"
CLIENT_GLOBS = [
    str(CONF_DIR / "client.json"),
    str(Path.home() / "Desktop/Vault/google family-archive client_secret*.json"),
]
EXPORT = Path("/mnt/immich-data/immich/export_flat")
PHOTO_SCOPES = [
    "https://www.googleapis.com/auth/photoslibrary.appendonly",
    "https://www.googleapis.com/auth/photoslibrary.readonly.appcreateddata",
    "https://www.googleapis.com/auth/photoslibrary.edit.appcreateddata",
]
API = "https://photoslibrary.googleapis.com/v1"
TRASH = "TOBETRASHED"
IMMICH = "immich_server"       # the container whose image has ffmpeg
BATCH = 50                     # Google's maximum per call
BATCH_BYTES = 500 * 1000**2    # and no more than this in temporary copies, one file aside
RESUMABLE = 50 * 1000**2       # larger files are sent in pieces that can be resumed
PIECE = 64 * 1024**2
DAY_LIMIT = 9500               # requests a day; Google stops at 10,000
MANY = 300                     # more deletions + re-uploads than this need --allow-many
EXTRA_MIME = {".heic": "image/heic", ".heif": "image/heif", ".m4v": "video/x-m4v",
              ".mpg": "video/mpeg", ".m2ts": "video/mp2t", ".mts": "video/mp2t", ".3gp": "video/3gpp"}


class ApiError(Exception):
    def __init__(self, code, text):
        super().__init__(f"HTTP {code}: {text}" if code else text)
        self.code = code


class DayDone(Exception):
    """Today's requests are used up; the next run goes on from here."""


class Stop(Exception):
    """Something needs a person, or the next run."""


STORAGE_FULL = """The Google account is full, so no more photos can be uploaded.

Nothing is lost. What to do:
  1. Sign in to Google as the archive account and open one.google.com/storage
  2. If it shows 15 GB, it is not sharing the family plan: invite it again at families.google.com
  3. If it shows the whole plan, the plan is full: free some space or buy more
The next daily run goes on from here."""


class AlbumGone(Exception):
    """The album no longer exists in Google."""


def save_json(path, data):
    """Write a private JSON file without ever leaving it half written."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(data, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def mime_of(path):
    return EXTRA_MIME.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def chunks(items, n=BATCH):
    for i in range(0, len(items), n):
        yield items[i:i + n]


# ---------- Google ----------

def reason(body):
    """The sentence in Google's error reply, or the start of the reply if it has none."""
    try:
        return json.loads(body)["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return body[:500]


def load_client(path):
    found = [path] if path else [m for g in CLIENT_GLOBS for m in sorted(glob.glob(g))]
    if not found:
        raise Stop("No client JSON found. Give it with --client.")
    return json.loads(Path(found[0]).read_text())["installed"]


def request(url, data=None, headers=None, method=None, count=lambda: None, tries=5):
    """Send a request and return (body, headers), waiting and retrying when Google
    is busy. `count` is called for every attempt, because every attempt costs one."""
    for attempt in range(1, tries + 1):
        count()
        try:
            req = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
            with urllib.request.urlopen(req, timeout=300) as resp:
                return resp.read(), resp.headers
        except urllib.error.HTTPError as e:
            error = ApiError(e.code, reason(e.read().decode("utf-8", "replace")))
            if "remaining storage" in str(error):
                raise Stop(STORAGE_FULL) from error
            if e.code == 429 and attempt == tries:
                raise DayDone("Google said its limit is reached.")
            if e.code not in (409, 429, 500, 502, 503, 504):     # 409: Google aborted it, try again
                raise error
        except (urllib.error.URLError, TimeoutError, ConnectionError, http.client.HTTPException) as e:
            error = ApiError(0, f"network: {e}")
        if attempt == tries:
            raise error
        time.sleep(30 * attempt)


def signin(args):
    client = load_client(args.client)
    state = secrets.token_urlsafe(24)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(self.path).query))
            if query.get("state") == state:
                result.update(query)
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"Done. You can close this tab.")

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    server.timeout = 300
    redirect = f"http://127.0.0.1:{server.server_port}"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": client["client_id"], "redirect_uri": redirect, "response_type": "code",
        "scope": " ".join(["openid", "email", *PHOTO_SCOPES]), "state": state, "access_type": "offline",
        "prompt": "consent select_account", "login_hint": args.account,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })
    print(f"Sign in as {args.account}. If no browser opens, use this link:\n{url}\n", flush=True)
    webbrowser.open(url)
    deadline = time.time() + 300
    while not result and time.time() < deadline:
        server.handle_request()
    server.server_close()
    if "code" not in result:
        raise Stop(f"Sign-in did not finish: {result.get('error', 'timed out')}")

    tok = json.loads(request("https://oauth2.googleapis.com/token", urllib.parse.urlencode({
        "code": result["code"], "client_id": client["client_id"],
        "client_secret": client["client_secret"], "redirect_uri": redirect,
        "grant_type": "authorization_code", "code_verifier": verifier,
    }).encode())[0])
    part = tok["id_token"].split(".")[1]
    email = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("email", "")
    if email.lower() != args.account.lower():
        raise Stop(f"Signed in as {email}, not {args.account}. Nothing saved.")
    if set(PHOTO_SCOPES) - set(tok.get("scope", "").split()):
        raise Stop("Not all Google Photos boxes were ticked. Sign in again and allow all of them.")
    save_json(TOKEN_FILE, {"refresh_token": tok["refresh_token"], "email": email})
    print(f"Signed in as {email}. Saved in {TOKEN_FILE}")


class Google:
    def __init__(self, args, used):
        """`used` maps a day to the number of requests made on it."""
        if not TOKEN_FILE.exists():
            raise Stop("Not signed in. Run: google_photos_upload.py signin")
        self.saved = json.loads(TOKEN_FILE.read_text())
        if self.saved["email"].lower() != args.account.lower():
            raise Stop(f"Saved sign-in is for {self.saved['email']}, not {args.account}.")
        self.client = load_client(args.client)
        self.used, self.limit = used, args.day_limit
        self.access, self.expires = None, 0

    def count(self):
        today = datetime.now(ZoneInfo("America/Los_Angeles")).strftime("%Y-%m-%d")  # Google's day
        if self.used.get(today, 0) >= self.limit:
            raise DayDone("Today's requests are used up.")
        self.used[today] = self.used.get(today, 0) + 1

    def auth(self):
        if time.time() > self.expires - 600:
            try:
                tok = json.loads(request("https://oauth2.googleapis.com/token", urllib.parse.urlencode({
                    "client_id": self.client["client_id"], "client_secret": self.client["client_secret"],
                    "refresh_token": self.saved["refresh_token"], "grant_type": "refresh_token",
                }).encode())[0])
            except ApiError as e:
                if e.code in (400, 401):
                    raise Stop("Google no longer accepts the saved sign-in. Run `signin` again and "
                               "copy token.json to wbu.") from e
                raise
            if set(PHOTO_SCOPES) - set(tok.get("scope", "").split()):
                raise Stop("The saved sign-in may not change captions and albums. Run `signin` again.")
            self.access, self.expires = tok["access_token"], time.time() + tok["expires_in"]
        return {"Authorization": f"Bearer {self.access}"}

    def call(self, path, body=None, method=None):
        headers, data = self.auth(), None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        return json.loads(request(API + path, data, headers, method, self.count)[0] or b"{}")

    def pages(self, path, key, size):
        token = ""
        while True:
            reply = self.call(f"{path}?pageSize={size}" + (f"&pageToken={urllib.parse.quote(token)}" if token else ""))
            yield from reply.get(key, [])
            token = reply.get("nextPageToken")
            if not token:
                return

    def upload(self, path):
        """Send a file's bytes; returns the token that turns them into a photo."""
        size = path.stat().st_size
        mime = mime_of(path)
        if size <= RESUMABLE:
            headers = {**self.auth(), "Content-Type": "application/octet-stream",
                       "X-Goog-Upload-Content-Type": mime, "X-Goog-Upload-Protocol": "raw"}
            return request(API + "/uploads", path.read_bytes(), headers, "POST", self.count)[0].decode()

        _, reply = request(API + "/uploads", b"", {
            **self.auth(), "X-Goog-Upload-Command": "start", "X-Goog-Upload-Content-Type": mime,
            "X-Goog-Upload-Protocol": "resumable", "X-Goog-Upload-Raw-Size": str(size)}, "POST", self.count)
        url = reply["X-Goog-Upload-URL"]
        grain = int(reply.get("X-Goog-Upload-Chunk-Granularity") or 262144)
        piece = max(grain, PIECE // grain * grain)
        offset = failures = 0
        with path.open("rb") as f:
            while True:
                f.seek(offset)
                data = f.read(piece)
                last = offset + len(data) >= size
                try:
                    body, _ = request(url, data, {
                        **self.auth(), "Content-Type": "application/octet-stream",
                        "X-Goog-Upload-Command": "upload, finalize" if last else "upload",
                        "X-Goog-Upload-Offset": str(offset)}, "POST", self.count, tries=1)
                    if last:
                        return body.decode()
                    offset, failures = offset + len(data), 0
                except ApiError:
                    failures += 1
                    if failures == 5:
                        raise
                    time.sleep(30 * failures)
                    _, at = request(url, b"", {**self.auth(), "X-Goog-Upload-Command": "query"},
                                    "POST", self.count)
                    if at.get("X-Goog-Upload-Status") != "active":
                        raise
                    offset = int(at.get("X-Goog-Upload-Size-Received") or 0)

    def album_change(self, album, verb, ids):
        """Add or Remove items. Google refuses a whole call when one item in it is
        gone, so then try them singly. Returns the ids that were refused."""
        path = f"/albums/{album}:batch{verb}MediaItems"
        try:
            self.call(path, {"mediaItemIds": ids})
            return []
        except ApiError as e:
            if e.code not in (400, 403, 404):
                raise
        try:
            self.call(f"/albums/{album}")
        except ApiError as e:
            if e.code in (400, 404):
                raise AlbumGone from e
            raise
        if len(ids) == 1:
            return ids
        refused = []
        for i in ids:
            try:
                self.call(path, {"mediaItemIds": [i]})
            except ApiError as e:
                if e.code not in (400, 403, 404):
                    raise
                refused.append(i)
        return refused


# ---------- the sync ----------

def clean_copies(jobs, folder):
    """Copy [(source, copy, caption)] with the caption as the only embedded text
    and the date taken as the only date Google can choose.
    exiftool -o writes a new file and leaves the source alone. Returns its messages."""
    lines = []
    for src, dst, text in jobs:
        lines += ["-m", "-E", "-api", "LargeFileSupport=1", "-IPTC:Caption-Abstract=",
                  "-IPTC:DateCreated=", "-IPTC:TimeCreated=", "-XMP-photoshop:DateCreated=",
                  *(f"-{tag}={html.escape(text).replace(chr(13), '').replace(chr(10), '&#10;')}"
                    for tag in ("EXIF:ImageDescription", "XMP-dc:Description")),
                  "-o", str(dst), str(src), "-execute"]
    argfile = Path(folder) / "args.txt"
    argfile.write_text("\n".join(lines) + "\n", encoding="utf-8")
    out = subprocess.run(["exiftool", "-@", str(argfile)], capture_output=True, text=True, errors="replace")
    return out.stderr


def is_vr180(path):
    out = subprocess.run(["exiftool", "-m", "-s3", "-api", "LargeFileSupport=1", "-ProjectionType", str(path)],
                         capture_output=True, text=True, errors="replace")
    return out.stdout.strip().lower().startswith("half")


def convert_video(src, dst, same_picture=False):
    """Write src again as H.264, or with same_picture only in a new file without VR
    labels, with its dates, place and caption. Returns what went wrong, or None.
    When converting, ffmpeg turns the picture upright, so the rotation is not copied."""
    codec = ["-c", "copy"] if same_picture else ["-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p",
                                                 "-c:a", "aac", "-b:a", "192k"]
    try:
        image = subprocess.run(["docker", "inspect", "-f", "{{.Image}}", IMMICH], capture_output=True, text=True)
        if image.returncode:
            return image.stderr.strip()[-200:]
        out = subprocess.run(
            ["docker", "run", "--rm", "--network", "none", "--user", f"{os.getuid()}:{os.getgid()}",
             "-v", f"{src.parent}:/w", "--entrypoint", "ffmpeg", image.stdout.strip(),
             "-v", "error", "-nostdin", "-y", "-i", f"/w/{src.name}", "-map", "0:v:0", "-map", "0:a:0?",
             *codec, "-movflags", "+faststart", f"/w/{dst.name}"], capture_output=True, text=True, errors="replace")
        if out.returncode:
            return out.stderr.strip()[-200:]
        out = subprocess.run(
            ["exiftool", "-q", "-m", "-overwrite_original", "-api", "LargeFileSupport=1", "-TagsFromFile", str(src),
             *(f"-{tag}" for tag in ("QuickTime:CreateDate", "QuickTime:ModifyDate", "TrackCreateDate",
                                     "TrackModifyDate", "MediaCreateDate", "MediaModifyDate", "Keys:CreationDate",
                                     "Keys:GPSCoordinates", "UserData:GPSCoordinates", "ItemList:GPSCoordinates",
                                     "XMP:all")), "--XMP-GSpherical:all", str(dst)],
            capture_output=True, text=True, errors="replace")
        return out.stderr.strip()[-200:] if out.returncode else None
    except OSError as e:
        return str(e)


def photo_key(p):
    """What makes a photo need sending again when it changes."""
    return "|".join([p["checksum"], p["taken"], *p["rotation"]])


def caption_of(p):
    return p["description"].replace("\r\n", "\n").strip()[:999]


class Sync:
    def __init__(self, args):
        self.args = args
        self.manifest_file = args.manifest or args.export.with_name(args.export.name + ".manifest.json")
        self.stamp = self.manifest_file.stat().st_mtime_ns
        self.manifest = json.loads(self.manifest_file.read_text())
        self.photos, self.names = self.manifest["photos"], self.manifest["albums"]
        self.state = {"photos": {}, "albums": {}, "retired": [], "trash_album": None,
                      "requests": {}, "done": None}
        if args.state.exists():
            self.state.update(json.loads(args.state.read_text()))
        self.failed = {}                       # photo id -> why, this run
        self.did = collections.Counter()
        self.notes = []
        self.google = None

    def save(self):
        save_json(self.args.state, self.state)

    def say(self, text):
        print(f"{datetime.now():%H:%M:%S} {text}", flush=True)

    def size(self, a):
        try:
            return (self.args.export / self.photos[a]["paths"][0]).stat().st_size
        except FileNotFoundError:
            return 0          # upload_batch reports it

    # --- what has to be done

    def plan(self):
        have = self.state["photos"]
        by_date = sorted(self.photos, key=lambda a: (self.photos[a]["taken"], a))
        self.new = [a for a in by_date if a not in have]
        self.again = [a for a in by_date if a in have and (have[a]["key"] != photo_key(self.photos[a])
                      or any(text in have[a]["name"] for text in self.args.again or []))]
        self.gone = [a for a in have if a not in self.photos]
        self.captions = [a for a in by_date if a in have and a not in set(self.again)
                         and have[a]["caption"] != caption_of(self.photos[a])]
        self.members = {i: [] for i in self.names}
        for a in by_date:
            for i in self.photos[a]["albums"]:
                self.members[i].append(a)

    def describe_plan(self):
        size = sum(self.size(a) for a in self.new + self.again)
        albums = self.state["albums"]
        filled = {i for i, m in self.members.items() if m}
        return "\n".join([
            f"Photos and videos in the export:   {len(self.photos):6d}",
            f"To upload, new:                    {len(self.new):6d}",
            f"To upload again (changed):         {len(self.again):6d}   ({size / 1e9:.1f} GB in all)",
            f"Captions to change:                {len(self.captions):6d}",
            f"Deleted in Immich, to {TRASH}: {len(self.gone):4d}",
            f"Albums to create:                  {len(filled - set(albums)):6d}",
            f"Albums to rename:                  "
            f"{sum(albums[i]['title'] != self.names[i] for i in filled & set(albums)):6d}",
        ])

    # --- doing it

    def same_export(self):
        if self.manifest_file.stat().st_mtime_ns != self.stamp:
            raise Stop("The export was rebuilt while this was running. The next run goes on with the new one.")

    def retire(self, gid, name, why):
        self.state["retired"].append({"id": gid, "name": name, "why": why, "moved": False})

    def drop_deleted(self):
        for a in self.gone:
            old = self.state["photos"].pop(a)
            self.retire(old["id"], old["name"], "deleted in Immich")
            self.did["deleted"] += 1
        self.gone = []
        self.save()

    def change_captions(self):
        for n, a in enumerate(self.captions, 1):
            text, entry = caption_of(self.photos[a]), self.state["photos"][a]
            try:
                self.google.call(f"/mediaItems/{entry['id']}?updateMask=description", {"description": text}, "PATCH")
                entry["caption"] = text
                self.did["captions"] += 1
            except ApiError as e:
                if e.code not in (400, 403, 404):
                    raise
                self.notes.append(f"Caption not changed: {entry['name']} ({e})")
            if n % BATCH == 0:
                self.save()
        self.save()

    def upload_all(self):
        todo = self.new + self.again
        batch, size = [], 0
        for n, a in enumerate(todo, 1):
            length = self.size(a)
            if batch and (len(batch) == BATCH or size + length > BATCH_BYTES):
                self.upload_batch(batch)
                self.say(f"uploaded {n - 1} of {len(todo)}")
                batch, size = [], 0
            batch.append(a)
            size += length
        if batch:
            self.upload_batch(batch)

    def upload_batch(self, batch):
        self.same_export()
        self.args.tmp.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.args.tmp) as tmp:
            jobs = {}
            for n, a in enumerate(batch):
                src = self.args.export / self.photos[a]["paths"][0]
                jobs[a] = (src, Path(tmp) / f"{n}{src.suffix}", caption_of(self.photos[a]))
            messages = clean_copies(jobs.values(), tmp)
            tokens, entries, day_done = {}, [], None
            for a, (src, copy, text) in jobs.items():
                if not copy.exists() or not copy.stat().st_size:
                    self.failed[a] = "exiftool could not copy it: " + " ".join(
                        line for line in messages.splitlines() if str(src) in line)[:300]
                    continue
                if mime_of(src).startswith("video/") and is_vr180(copy):
                    flat = copy.with_name(f"{copy.stem}-flat.mp4")
                    problem = convert_video(copy, flat, same_picture=True)
                    copy.unlink()
                    if problem:
                        flat.unlink(missing_ok=True)
                        self.failed[a] = f"its VR180 label could not be taken off: {problem}"
                        continue
                    copy = flat
                    self.notes.append(f"VR180 video, sent as a flat one: {src.name}")
                try:
                    token = self.google.upload(copy)
                except DayDone as e:
                    day_done = e      # still turn what was already sent into photos
                    break
                except ApiError as e:
                    self.failed[a] = str(e)
                    continue
                finally:
                    copy.unlink(missing_ok=True)
                tokens[token] = a
                entry = {"simpleMediaItem": {"fileName": src.name[-255:], "uploadToken": token}}
                if text:
                    entry["description"] = text
                entries.append(entry)
        made, refused = 0, []
        if entries:
            if day_done:
                self.google.limit += 5      # Google itself allows a little more than DAY_LIMIT
            made, refused = self.create(entries, tokens)
        self.save()
        if day_done:
            raise day_done
        if not made and len(batch) >= 5:
            raise Stop(f"None of the last {len(batch)} photos were accepted, so the upload stopped. "
                       f"First reason: {self.failed.get(batch[0])}")
        for a in refused:
            if mime_of(Path(self.photos[a]["paths"][0])).startswith("video/"):
                self.upload_converted(a)

    def create(self, entries, tokens):
        """Turn uploaded files into photos and record them; `tokens` maps an upload token
        to its photo. Returns how many were made and which ones Google refused."""
        made, refused = 0, []
        for r in self.google.call("/mediaItems:batchCreate", {"newMediaItems": entries}).get("newMediaItemResults", []):
            a = tokens.pop(r["uploadToken"])
            if "mediaItem" not in r:
                self.failed[a] = f"Google: {r.get('status', {}).get('message')}"
                refused.append(a)
                continue
            p, old, gid = self.photos[a], self.state["photos"].get(a), r["mediaItem"]["id"]
            self.state["photos"][a] = {"id": gid, "key": photo_key(p), "caption": caption_of(p),
                                       "gps": p["gps"], "name": Path(p["paths"][0]).name}
            if old and old["id"] != gid:
                self.retire(old["id"], old["name"], "replaced by a changed version")
            self.did["again" if old else "new"] += 1
            made += 1
        for a in tokens.values():
            self.failed[a] = "Google gave no answer for it"
        return made, refused

    def upload_converted(self, a):
        """Second try for a video that Google refused."""
        src, text = self.args.export / self.photos[a]["paths"][0], caption_of(self.photos[a])
        self.say(f"refused by Google, converting: {src.name}")
        with tempfile.TemporaryDirectory(dir=self.args.tmp) as tmp:
            copy, video = Path(tmp) / f"in{src.suffix}", Path(tmp) / "out.mp4"
            clean_copies([(src, copy, text)], tmp)
            problem = convert_video(copy, video)
            if problem:
                self.failed[a] += f" Converting it failed too: {problem}"
                return
            try:
                token = self.google.upload(video)
            except ApiError as e:
                self.failed[a] += f" Sending it converted failed too: {e}"
                return
        entry = {"simpleMediaItem": {"fileName": f"{src.stem}.mp4"[-255:], "uploadToken": token}}
        if text:
            entry["description"] = text
        if self.create([entry], {token: a})[0]:
            del self.failed[a]
            self.notes.append(f"Google refused this video, so it got a converted copy: {src.name}")
        else:
            self.failed[a] += " (also when converted)"
        self.save()

    def update_albums(self):
        """Make each album hold what it holds in Immich. A new album waits until all
        its photos are uploaded, so that they go in by date."""
        uploaded, albums = self.state["photos"], self.state["albums"]
        for i, members in self.members.items():
            entry = albums.get(i)
            if not entry and (not members or any(a not in uploaded and a not in self.failed for a in members)):
                continue
            want = list(dict.fromkeys(uploaded[a]["id"] for a in members if a in uploaded))
            try:
                if not entry:
                    if not want:
                        continue
                    made = self.google.call("/albums", {"album": {"title": self.names[i][:500]}})
                    entry = albums[i] = {"id": made["id"], "title": self.names[i], "items": []}
                    self.did["albums created"] += 1
                    self.save()
                elif entry["title"] != self.names[i]:
                    self.google.call(f"/albums/{entry['id']}?updateMask=title", {"title": self.names[i][:500]}, "PATCH")
                    self.notes.append(f"Album renamed: {entry['title']} -> {self.names[i]}")
                    entry["title"] = self.names[i]
                    self.save()
                self.set_items(entry, want)
            except AlbumGone:
                self.album_gone(i)
            except ApiError as e:
                if e.code not in (400, 403, 404):
                    raise
                self.notes.append(f"Album not updated: {self.names[i]} ({e})")
        for i in [i for i in albums if i not in self.names]:
            entry = albums[i]
            try:
                self.set_items(entry, [])
                self.google.call(f"/albums/{entry['id']}?updateMask=title",
                                 {"title": f"{TRASH} (empty album) {entry['title']}"[:500]}, "PATCH")
                self.notes.append(f"Album deleted in Immich; now empty and named {TRASH} in Google: {entry['title']}")
            except AlbumGone:
                pass
            del albums[i]
            self.save()

    def album_gone(self, i):
        self.notes.append(f"Album was deleted in Google and will be made again: {self.names[i]}")
        del self.state["albums"][i]
        self.save()

    def set_items(self, entry, want):
        has, wanted = set(entry["items"]), set(want)
        for verb, ids in (("Add", [g for g in want if g not in has]),
                          ("Remove", [g for g in entry["items"] if g not in wanted])):
            for part in chunks(ids):
                refused = self.google.album_change(entry["id"], verb, part)
                if verb == "Add":
                    entry["items"] += [g for g in part if g not in refused]
                    if refused:
                        self.notes.append(f"{len(refused)} photos could not be added to {entry['title']}; "
                                          "they may have been deleted in Google")
                else:             # refused here means it is no longer in Google at all
                    entry["items"] = [g for g in entry["items"] if g not in set(part)]
                self.did[f"album {verb}"] += len(part) - len(refused)
                self.save()

    def fill_trash(self):
        """Put retired items in TOBETRASHED; take out any that are in use again."""
        used = {p["id"] for p in self.state["photos"].values()}
        back = [r for r in self.state["retired"] if r["id"] in used]
        for part in chunks([r["id"] for r in back if r["moved"]]):
            try:
                self.google.album_change(self.state["trash_album"], "Remove", part)
            except AlbumGone:
                pass
        self.state["retired"] = [r for r in self.state["retired"] if r["id"] not in used]
        for part in chunks([r for r in self.state["retired"] if not r["moved"]]):
            ids = list(dict.fromkeys(r["id"] for r in part))
            for attempt in (1, 2):
                if not self.state["trash_album"]:
                    self.state["trash_album"] = self.google.call("/albums", {"album": {"title": TRASH}})["id"]
                    self.save()
                try:
                    self.google.album_change(self.state["trash_album"], "Add", ids)
                    break
                except AlbumGone:
                    if attempt == 2:
                        raise Stop(f"Could not make the {TRASH} album.")
                    self.state["trash_album"] = None
            for r in part:
                r["moved"] = True
                self.did["trash"] += 1
            self.save()

    # --- is it right?

    def check(self):
        """Compare what Google holds with what was sent. Returns lines for the report.
        Google's listing leaves out some photos it does have, so those are asked for by id."""
        state, lines, bad = self.state, [], collections.defaultdict(list)
        # One id can stand for two photos when Google saw them as the same picture.
        want = {p["id"]: a for a, p in state["photos"].items()}
        found = {}
        for m in self.google.pages("/mediaItems", "mediaItems", 100):
            found[m["id"]] = m
        for part in chunks([gid for gid in want if gid not in found]):
            query = "&".join(f"mediaItemIds={urllib.parse.quote(gid)}" for gid in part)
            for r in self.google.call(f"/mediaItems:batchGet?{query}").get("mediaItemResults", []):
                if "mediaItem" in r:
                    found[r["mediaItem"]["id"]] = r["mediaItem"]
        for gid, a in want.items():
            name, m = state["photos"][a]["name"], found.get(gid)
            if not m:
                bad["not in Google any more (deleted there by hand?)"].append(name)
                continue
            meta = m.get("mediaMetadata", {})
            status = meta.get("video", {}).get("status", "READY")
            if status != "READY":
                bad[f"videos Google has not finished ({status})"].append(name)
            if m.get("description", "").strip() != state["photos"][a]["caption"]:
                bad["caption differs"].append(name)
            if a in self.photos and status == "READY":
                shown = datetime.fromisoformat(meta["creationTime"][:19])
                taken = datetime.fromisoformat(self.photos[a]["taken"])
                if abs(shown - taken) > timedelta(hours=26):   # Google gives UTC, the export local time
                    bad["date differs"].append(f"{name}: Google has {shown:%Y-%m-%d}")
        counts = {m["id"]: int(m.get("mediaItemsCount", 0)) for m in self.google.pages("/albums", "albums", 50)}
        for entry in state["albums"].values():
            if counts.get(entry["id"], 0) != len(entry["items"]):
                bad["albums with another number of photos"].append(
                    f"{entry['title']}: {counts.get(entry['id'], 0)} instead of {len(entry['items'])}")
        lines.append(f"Check: {len(want.keys() & found.keys())} of {len(want)} photos and videos are in Google, "
                     f"{len(state['albums'])} albums.")
        extra = len(want) - len(state["photos"])
        if extra:
            lines.append(f"  Google treats {-extra} photos as copies of another one.")
        for what, names in bad.items():
            lines.append(f"  {what}: {len(names)}")
            lines += [f"    {n}" for n in names[:10]] + (["    ..."] if len(names) > 10 else [])
        if not bad:
            lines.append("  Everything matches.")
        waiting = counts.get(state["trash_album"], 0)
        if waiting:
            lines.append(f"TO DO: {waiting} items are in the album {TRASH}. Move them to the bin in Google Photos.")
        return lines

    # --- a run

    def run(self):
        """Returns (heading, report)."""
        if len(self.again) + len(self.gone) > self.args.allow_many:
            raise Stop(f"{len(self.again)} photos changed and {len(self.gone)} were deleted since the last sync. "
                       f"That is more than {self.args.allow_many}, so nothing was done. If it is right, run "
                       f"`sync --allow-many {len(self.again) + len(self.gone)}`.")
        self.google = Google(self.args, self.state["requests"])
        if not self.state["photos"] and self.google.call("/mediaItems?pageSize=1").get("mediaItems"):
            raise Stop(f"{self.args.state} lists no photos, but Google already holds some that this program "
                       "uploaded. Going on would upload everything twice.")
        moved = sum(1 for a, p in self.photos.items() if a in self.state["photos"]
                    and self.state["photos"][a]["gps"] != p["gps"] and a not in set(self.again))
        if moved:
            self.notes.append(f"{moved} photos have another location in Immich; Google keeps the old one.")
        self.drop_deleted()
        self.change_captions()
        self.update_albums()
        self.fill_trash()
        self.upload_all()
        self.update_albums()
        self.fill_trash()
        self.say("checking")
        report = self.check()
        self.state["done"] = self.manifest["created"]
        self.save()
        return "complete" + (", NEEDS A LOOK" if self.failed else ""), report

    def summary(self):
        d, total = self.did, len(self.photos)
        have = sum(a in self.state["photos"] for a in self.photos)
        lines = [f"In Google: {have} of {total} photos and videos ({100 * have / max(total, 1):.1f}%), "
                 f"{len(self.state['albums'])} albums.", "", "This run:"]
        rows = [("uploaded, new", d["new"]), ("uploaded again (changed)", d["again"]),
                ("captions changed", d["captions"]), ("albums created", d["albums created"]),
                ("added to albums", d["album Add"]), ("taken out of albums", d["album Remove"]),
                (f"put in {TRASH}", d["trash"]), ("not uploaded because of an error", len(self.failed))]
        lines += [f"  {name}: {n}" for name, n in rows if n] or ["  nothing had changed"]
        lines += [""] + self.notes[:40] if self.notes else []
        if self.failed:
            lines += ["", "Not uploaded (tried again next time):"]
            lines += [f"  {self.photos[a]['paths'][0]}: {why}" for a, why in list(self.failed.items())[:40]]
        return lines


def mail(subject, body):
    text = f"To: {MAIL_TO}\nSubject: [{socket.gethostname()}] {subject}\n" \
           f"Content-Type: text/plain; charset=utf-8\n\n{body}\n"
    out = subprocess.run(["sudo", "-n", "/usr/bin/msmtp", "--account=icloud", MAIL_TO], input=text.encode())
    if out.returncode:
        print("WARNING: mail send failed", flush=True)


def sync(args):
    args.state.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with open(args.state.with_suffix(".lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("Another sync is still running.")
            return 0
        started, job, report = datetime.now(), None, []
        try:
            job = Sync(args)
            job.plan()
            if args.dry_run:
                print(job.describe_plan())
                return 0
            age = datetime.now(timezone.utc) - datetime.fromisoformat(job.manifest["created"])
            if not args.again and (job.state["done"] == job.manifest["created"] or age < timedelta(hours=args.min_age)):
                return 0
            print(f"=== {started:%Y-%m-%d %H:%M}\n{job.describe_plan()}", flush=True)
            heading, report = job.run()
            code = 1 if job.failed else 0
        except DayDone as e:
            heading, report, code = "continues tomorrow", [f"{e} The next run goes on from here."], 0
        except Stop as e:
            heading, report, code = "STOPPED", [str(e)], 1
        except Exception as e:
            print(traceback.format_exc(), flush=True)      # for the log; the mail gets one line
            heading, code = "STOPPED", 1
            report = [f"Something unexpected went wrong: {e or type(e).__name__}", "",
                      "Nothing is lost. The next daily run tries again. If this mail comes back, "
                      f"the technical details are in sync.log on {socket.gethostname()}."]
        if job and job.google:
            job.save()
        parts = [job.summary() if job else [], report]
        if heading == "STOPPED":
            parts.reverse()        # what went wrong comes first
        body = "\n".join(parts[0] + [""] + parts[1] +
                         ["", f"Started: {started:%Y-%m-%d %H:%M}   Finished: {datetime.now():%Y-%m-%d %H:%M}"])
        print(f"--- {heading}\n{body}", flush=True)
        if args.mail:
            mail(f"Google Photos sync {heading}", body)
        return code


def check(args):
    job = Sync(args)
    job.google = Google(args, job.state["requests"])
    print("\n".join(job.check()))
    job.save()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--client", help="OAuth client JSON (default: found automatically)")
    parser.add_argument("--account", default=ACCOUNT, help="the only account sign-in accepts")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("signin")
    for name in ("sync", "check"):
        p = sub.add_parser(name)
        p.add_argument("--export", type=Path, default=EXPORT)
        p.add_argument("--manifest", type=Path, help="default: EXPORT.manifest.json")
        p.add_argument("--state", type=Path, default=CONF_DIR / "state.json")
        p.add_argument("--day-limit", type=int, default=DAY_LIMIT)
        if name == "sync":
            p.add_argument("--tmp", type=Path, default=Path.home() / ".cache" / "family-archive")
            p.add_argument("--dry-run", action="store_true")
            p.add_argument("--mail", action="store_true", help="email the result")
            p.add_argument("--min-age", type=float, default=36, help="hours an export must be old (36)")
            p.add_argument("--again", metavar="TEXT", action="append",
                           help="upload again every photo with TEXT in its file name, and retry the failed "
                                "ones, now; may be given more than once")
            p.add_argument("--allow-many", type=int, default=MANY, metavar="N",
                           help=f"most deletions + changed photos to accept ({MANY})")
    args = parser.parse_args()
    try:
        return {"signin": signin, "sync": sync, "check": check}[args.command](args)
    except Stop as e:
        return str(e)


if __name__ == "__main__":
    sys.exit(main())
