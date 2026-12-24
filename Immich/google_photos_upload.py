#!/usr/bin/env python3
"""Upload exported album folders to the family archive's Google Photos library.

Each folder given on the command line becomes one Google Photos album with the
folder's name. A file that appears in several folders (same bytes) is uploaded
once and added to each album. --library uploads whatever is left in a folder tree
(export_flat) without an album. Progress is saved after every batch, so a stopped or expired run can simply be started again.

    google_photos_upload.py signin
    google_photos_upload.py upload --dry-run [--no-videos] FOLDER...
    google_photos_upload.py upload [--library EXPORT_FLAT] FOLDER...
    google_photos_upload.py check

Sign-in only accepts the account named by --account, so that a wrong browser
login cannot send the photos into a personal library.

The caption is the Immich description only: the "People:" and "Events:" lines that
the export appends are left off. Google reads the text embedded in a file when it
is given no caption, so those lines are also removed from a temporary copy before
upload; the exported files are not changed. Uses only the standard library and
needs exiftool.
"""

import argparse
import base64
import glob
import hashlib
import http.server
import json
import mimetypes
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

ACCOUNT = "mathesfamilyarchive@gmail.com"
CONF_DIR = Path.home() / ".config" / "family-archive"
TOKEN_FILE = CONF_DIR / "token.json"
STATE_FILE = CONF_DIR / "state.json"
CLIENT_GLOBS = [
    str(CONF_DIR / "client.json"),
    str(Path.home() / "Desktop/Vault/google family-archive client_secret*.json"),
]
SCOPES = [
    "openid",
    "email",
    "https://www.googleapis.com/auth/photoslibrary.appendonly",
    "https://www.googleapis.com/auth/photoslibrary.readonly.appcreateddata",
]
API = "https://photoslibrary.googleapis.com/v1"
BATCH = 50
VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".3gp", ".avi", ".mpg", ".mpeg", ".m2ts", ".mts",
              ".wmv", ".mkv", ".webm"}
NO_WRITE_EXTS = {".avi", ".mpg", ".mpeg", ".m2ts", ".mts", ".wmv", ".mkv", ".webm"}
EXTRA_MIME = {".heic": "image/heic", ".mpg": "video/mpeg", ".m2ts": "video/mp2t",
              ".mts": "video/mp2t", ".3gp": "video/3gpp", ".m4v": "video/x-m4v"}


def save_json(path, data):
    """Write a private JSON file without ever leaving it half written."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_suffix(".tmp")
    with os.fdopen(os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)


def load_client(path):
    found = [path] if path else [m for g in CLIENT_GLOBS for m in sorted(glob.glob(g))]
    if not found:
        sys.exit("No client JSON found. Give it with --client.")
    return json.loads(Path(found[0]).read_text())["installed"]


def send(req, tries=6, quota_hours=30):
    """Send a request, waiting and retrying on rate limits and server errors."""
    attempt, waited = 0, 0
    while True:
        try:
            with urllib.request.urlopen(req, timeout=600) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            body = e.read().decode("utf-8", "replace")
            if e.code == 429 and attempt >= tries - 1 and waited < quota_hours:
                print("  Google's limit reached; trying again in an hour.", flush=True)
                time.sleep(3600)
                waited += 1
                continue
            if e.code not in (429, 500, 502, 503, 504) or attempt >= tries - 1:
                sys.exit(f"HTTP {e.code} from {req.full_url}\n{body[:800]}")
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            if attempt >= tries - 1:
                sys.exit(f"Network error on {req.full_url}: {e}")
        attempt += 1
        time.sleep(30 * attempt)


def token_request(fields):
    data = urllib.parse.urlencode(fields).encode()
    return json.loads(send(urllib.request.Request("https://oauth2.googleapis.com/token", data=data)))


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
        "scope": " ".join(SCOPES), "state": state, "access_type": "offline",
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
        sys.exit(f"Sign-in did not finish: {result.get('error', 'timed out')}")

    tok = token_request({
        "code": result["code"], "client_id": client["client_id"],
        "client_secret": client["client_secret"], "redirect_uri": redirect,
        "grant_type": "authorization_code", "code_verifier": verifier,
    })
    part = tok["id_token"].split(".")[1]
    email = json.loads(base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))).get("email", "")
    if email.lower() != args.account.lower():
        sys.exit(f"Signed in as {email}, not {args.account}. Nothing saved.")
    missing = [s for s in SCOPES[2:] if s not in tok.get("scope", "").split()]
    if missing:
        sys.exit("Not all Google Photos boxes were ticked. Sign in again and allow both.")
    save_json(TOKEN_FILE, {"refresh_token": tok["refresh_token"], "email": email})
    print(f"Signed in as {email}.")


class Google:
    def __init__(self, args):
        if not TOKEN_FILE.exists():
            sys.exit("Not signed in. Run: google_photos_upload.py signin")
        self.saved = json.loads(TOKEN_FILE.read_text())
        if self.saved["email"].lower() != args.account.lower():
            sys.exit(f"Saved sign-in is for {self.saved['email']}, not {args.account}.")
        self.client = load_client(args.client)
        self.access, self.expires = None, 0

    def auth(self):
        if time.time() > self.expires - 300:
            tok = token_request({
                "client_id": self.client["client_id"], "client_secret": self.client["client_secret"],
                "refresh_token": self.saved["refresh_token"], "grant_type": "refresh_token",
            })
            self.access, self.expires = tok["access_token"], time.time() + tok["expires_in"]
        return {"Authorization": f"Bearer {self.access}"}

    def call(self, path, body=None):
        headers = self.auth()
        data = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data = json.dumps(body).encode()
        return json.loads(send(urllib.request.Request(API + path, data=data, headers=headers)) or b"{}")

    def upload_bytes(self, path):
        mime = EXTRA_MIME.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0]
        headers = self.auth()
        headers.update({"Content-Type": "application/octet-stream",
                        "Content-Length": str(path.stat().st_size),
                        "X-Goog-Upload-Content-Type": mime or "application/octet-stream",
                        "X-Goog-Upload-Protocol": "raw"})
        with path.open("rb") as f:
            class Rewind:
                def __iter__(self):
                    f.seek(0)
                    return iter(lambda: f.read(1 << 20), b"")
            req = urllib.request.Request(API + "/uploads", data=Rewind(), headers=headers, method="POST")
            return send(req).decode()


def md5(path):
    h = hashlib.md5()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def description_only(text):
    """Cut off the People/Events blocks that export_archive.py adds after the description."""
    return re.split(r"(?:^|\n)\n(?:People|Events):\n", text.replace("\r\n", "\n"))[0].strip()


def captions(files):
    """Return {path: (caption, file_has_extra_text)} for files with embedded text."""
    if not shutil.which("exiftool"):
        sys.exit("exiftool is needed for the captions; install it or run this on wbu.")
    out = subprocess.run(["exiftool", "-j", "-XMP:Description", "-@", "-"],
                         input="\n".join(str(f) for f in files), capture_output=True, text=True)
    if not out.stdout.strip():
        sys.exit(f"exiftool failed: {out.stderr[:400]}")
    notes = {}
    for r in json.loads(out.stdout):
        raw = str(r.get("Description", "")).replace("\r\n", "\n")
        if raw:
            text = description_only(raw)
            notes[r["SourceFile"]] = (text[:1000], text != raw.strip())
    return notes


def clean_copy(path, text, folder):
    """Copy a file, replacing its embedded description with the caption (or nothing)."""
    copy = Path(folder) / path.name
    shutil.copy2(path, copy)
    out = subprocess.run(["exiftool", "-overwrite_original", "-m", "-P", "-api", "LargeFileSupport=1",
                          f"-EXIF:ImageDescription={text}", f"-IPTC:Caption-Abstract={text}",
                          f"-XMP-dc:Description={text}", str(copy)], capture_output=True, text=True)
    if out.returncode:
        sys.exit(f"Could not clean the caption in {path}: {out.stderr[:400]}")
    return copy


def chunks(items, n=BATCH):
    for i in range(0, len(items), n):
        yield items[i:i + n]


def upload_files(google, state, new, keys, album=None):
    """Upload files in batches, into an album if one is given, saving progress."""
    notes = captions(new) if new else {}
    for batch in chunks(new):
        entries, tokens = [], {}
        for p in batch:
            text, extra = notes.get(str(p), ("", False))
            if extra and p.suffix.lower() not in NO_WRITE_EXTS:
                with tempfile.TemporaryDirectory() as tmp:
                    token = google.upload_bytes(clean_copy(p, text, tmp))
            else:
                token = google.upload_bytes(p)
            tokens[token] = p
            entry = {"simpleMediaItem": {"fileName": p.name, "uploadToken": token}}
            if text:
                entry["description"] = text
            entries.append(entry)
        body = {"newMediaItems": entries}
        if album:
            body["albumId"] = album["id"]
        reply = google.call("/mediaItems:batchCreate", body)
        for r in reply.get("newMediaItemResults", []):
            p = tokens[r["uploadToken"]]
            if "mediaItem" in r:
                state["items"][keys[p]] = {"id": r["mediaItem"]["id"], "name": p.name}
                if album:
                    album["added"].append(keys[p])
            else:
                print(f"  FAILED {p.name}: {r.get('status', {}).get('message')}")
        save_json(STATE_FILE, state)
        print(f"  uploaded {len(batch)}", flush=True)


def upload_library(args, google, state):
    """Upload everything under --library that no album folder has already covered."""
    root = Path(args.library)
    if not root.is_dir():
        sys.exit(f"Not a folder: {root}")
    keys, new, seen = {}, [], set(state["items"])
    if args.dry_run:  # nothing was uploaded, so count the album folders as done
        seen |= {md5(p) for f in args.folders for p in Path(f).iterdir() if p.is_file()}
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.name.startswith("."):
            continue
        if args.no_videos and p.suffix.lower() in VIDEO_EXTS:
            continue
        keys[p] = md5(p)
        if keys[p] not in seen:
            new.append(p)
            seen.add(keys[p])
    print(f"In no album: {len(new)} of {len(keys)} files to upload", flush=True)
    if not args.dry_run:
        upload_files(google, state, new, keys)


def upload(args):
    state = json.loads(STATE_FILE.read_text()) if STATE_FILE.exists() else {"items": {}, "albums": {}}
    google = None if args.dry_run else Google(args)
    for folder in (Path(f) for f in args.folders):
        if not folder.is_dir():
            sys.exit(f"Not a folder: {folder}")
        found = sorted(p for p in folder.iterdir() if p.is_file() and not p.name.startswith("."))
        files = [p for p in found if not (args.no_videos and p.suffix.lower() in VIDEO_EXTS)]
        title = folder.resolve().name
        if len(found) > len(files):
            print(f"{title}: skipping {len(found) - len(files)} videos")
        if not files:
            continue
        album = state["albums"].setdefault(title, {"id": None, "added": []})
        keys = {p: md5(p) for p in files}
        new = [p for p in files if keys[p] not in state["items"]]
        print(f"{title}: {len(files)} files, {len(new)} to upload", flush=True)
        if args.dry_run:
            notes = captions(files)
            print(f"  {sum(1 for text, _ in notes.values() if text)} captions, "
                  f"{sum(extra for _, extra in notes.values())} files to strip")
            continue
        if not album["id"]:
            album["id"] = google.call("/albums", {"album": {"title": title[:500]}})["id"]
            save_json(STATE_FILE, state)

        upload_files(google, state, new, keys, album)

        # Files already uploaded from an earlier folder only need adding to this album.
        rest = [k for k in dict.fromkeys(keys.values()) if k in state["items"] and k not in album["added"]]
        for batch in chunks(rest):
            google.call(f"/albums/{album['id']}:batchAddMediaItems",
                        {"mediaItemIds": [state["items"][k]["id"] for k in batch]})
            album["added"] += batch
            save_json(STATE_FILE, state)
            print(f"  added {len(batch)} already uploaded")
    if args.library:
        upload_library(args, google, state)


def check(args):
    """List what Google holds in each album this script made."""
    google = Google(args)
    state = json.loads(STATE_FILE.read_text())
    for title, album in state["albums"].items():
        items, page = [], None
        while True:
            body = {"albumId": album["id"], "pageSize": 100}
            if page:
                body["pageToken"] = page
            reply = google.call("/mediaItems:search", body)
            items += reply.get("mediaItems", [])
            page = reply.get("nextPageToken")
            if not page:
                break
        print(f"{title}: {len(items)} in Google, {len(album['added'])} expected")
        for m in items:
            meta = m.get("mediaMetadata", {})
            status = meta.get("video", {}).get("status", "")
            print(f"  {m['filename']}  {meta.get('creationTime')}  {status}  {m.get('description', '')[:40]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--client", help="OAuth client JSON (default: found automatically)")
    parser.add_argument("--account", default=ACCOUNT, help="the only account sign-in accepts")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("signin")
    up = sub.add_parser("upload")
    up.add_argument("--dry-run", action="store_true")
    up.add_argument("--no-videos", action="store_true", help="leave videos out")
    up.add_argument("--library", help="upload what is left in this folder tree without an album")
    up.add_argument("folders", nargs="*")
    sub.add_parser("check")
    args = parser.parse_args()
    {"signin": signin, "upload": upload, "check": check}[args.command](args)


if __name__ == "__main__":
    main()
