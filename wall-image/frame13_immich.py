#!/usr/bin/env python3
"""Library1 of the 13.3" photo frame: the favorites on the Immich server.

Mirrors Immich's preview copy of every heart-marked photo into
~/spectra6-frame/lib1/originals and turns them into screens in lib1/frames:

  landscape  cropped to 4:3, placed around the faces Immich found
  portrait   two side by side, taken closest in time; an odd one gets bars
  very wide or near square   shown whole with white bars

Pairs are remembered, so adding a favorite doesn't reshuffle the others. A
photo no longer a favorite is removed here; Immich is only ever read. If Immich
is unreachable or reports no favorites, nothing is removed.

Needs an API key (asset.read, asset.view) in ~/.config/frame13/immich.key.
Run hourly by LaunchAgent com.dennis.wall-frame13-immich, or by hand:
  ./venv/bin/python3 frame13_immich.py
"""
import fcntl
import json
import os
import sys
import tempfile
import time
import urllib.error
import urllib.request

from PIL import Image

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE, "..", "esp-firmware", "spectra6_photo"))
from convert import render  # noqa: E402

IMMICH = "http://workbenchunix:2283/api"
KEY_FILE = os.path.expanduser("~/.config/frame13/immich.key")
LIB = os.path.expanduser("~/spectra6-frame/lib1")
ORIGINALS = os.path.join(LIB, "originals")
FRAMES = os.path.join(LIB, "frames")
COLOR = os.path.join(LIB, "color")  # full-colour copy of each screen, for the web page
THUMB = os.path.join(LIB, "thumb")  # small one, for the page's queue

W, H, GAP = 1600, 1200, 16
HALF = (W - GAP) // 2
# width/height: below NARROW is a portrait to pair; up to SQUARISH and beyond
# WIDE is shown whole, because cropping to 4:3 would cut too much
NARROW, SQUARISH, WIDE = 0.9, 1.15, 1.8
# Changing either redraws every screen.
SETTINGS = {"rotate": 90, "saturation": 1.2}
LAYOUT = 1


def log(msg):
    print(f"{time.strftime('%F %T')} {msg}", flush=True)


def load(name, default):
    try:
        with open(os.path.join(LIB, name)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(name, value):
    path = os.path.join(LIB, name)
    with open(path + ".tmp", "w") as f:
        json.dump(value, f)
    os.replace(path + ".tmp", path)


def api(path, key, body=None):
    req = urllib.request.Request(
        IMMICH + path, None if body is None else json.dumps(body).encode(),
        {"x-api-key": key, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read()
    except urllib.error.HTTPError as e:  # say why, e.g. which permission the key lacks
        try:
            why = json.loads(e.read()).get("message", "")
        except ValueError:
            why = ""
        raise OSError(f"HTTP {e.code} {why}".strip())


def note(error=None):
    """The FleetDev health monitor reads these: last_ok is touched when Immich
    answered, last_error holds why it didn't."""
    try:
        if error is None:
            with open(os.path.join(LIB, "last_ok"), "w") as f:
                f.write(time.strftime("%F %T\n"))
            if os.path.exists(os.path.join(LIB, "last_error")):
                os.remove(os.path.join(LIB, "last_error"))
        else:
            with open(os.path.join(LIB, "last_error"), "w") as f:
                f.write(f"{time.strftime('%F %T')} {error}\n")
    except OSError:
        pass


def favorites(key):
    """{asset id: date taken}"""
    out, page = {}, 1
    while page:
        found = json.loads(api("/search/metadata", key, {
            "isFavorite": True, "type": "IMAGE", "size": 500, "page": int(page)}))["assets"]
        for a in found["items"]:
            out[a["id"]] = a.get("localDateTime") or a.get("fileCreatedAt") or ""
        page = found["nextPage"]
    return out


def faces(key, asset):
    """Face boxes as fractions of the picture: [x1, y1, x2, y2]."""
    a = json.loads(api(f"/assets/{asset}", key))
    found = [f for p in a.get("people") or [] for f in p.get("faces") or []]
    found += a.get("unassignedFaces") or []
    return [[f["boundingBoxX1"] / f["imageWidth"], f["boundingBoxY1"] / f["imageHeight"],
             f["boundingBoxX2"] / f["imageWidth"], f["boundingBoxY2"] / f["imageHeight"]]
            for f in found if f.get("imageWidth") and f.get("imageHeight")]


def mirror(key):
    """Returns {asset id: {date, w, h, faces}} for what is held locally."""
    meta = load("meta.json", {})
    try:
        wanted = favorites(key)
    except (OSError, ValueError, KeyError) as e:
        log(f"Immich unavailable, keeping local copies: {e}")
        note(str(e))
        return meta
    note()
    if not wanted:
        log("Immich reports no favorites, keeping local copies")
        return meta
    copied = 0
    for asset, date in wanted.items():
        path = os.path.join(ORIGINALS, asset + ".jpg")
        if asset in meta and os.path.exists(path):
            continue
        try:
            data = api(f"/assets/{asset}/thumbnail?size=preview", key)
            with open(path + ".tmp", "wb") as f:
                f.write(data)
            os.replace(path + ".tmp", path)
            with Image.open(path) as im:
                w, h = im.size
            meta[asset] = {"date": date, "w": w, "h": h, "faces": faces(key, asset)}
            copied += 1
        except Exception as e:  # one bad photo must not stop the rest
            log(f"copy failed, will retry: {asset}: {e}")
    gone = [a for a in meta if a not in wanted]
    for asset in gone:
        del meta[asset]
        try:
            os.remove(os.path.join(ORIGINALS, asset + ".jpg"))
        except FileNotFoundError:
            pass
    save("meta.json", meta)
    if copied or gone:
        log(f"copied {copied}, removed {len(gone)}, holding {len(meta)}")
    return meta


def screens(meta):
    """[[id] or [left id, right id], ...]"""
    portrait = {a for a, m in meta.items() if m["w"] / m["h"] < NARROW}
    pairs = [p for p in load("pairs.json", []) if all(a in portrait for a in p)]
    paired = {a for p in pairs for a in p}
    loose = sorted(portrait - paired, key=lambda a: (meta[a]["date"], a))
    pairs += [loose[i:i + 2] for i in range(0, len(loose) - 1, 2)]
    save("pairs.json", pairs)
    odd = [[loose[-1]]] if len(loose) % 2 else []
    return pairs + odd + [[a] for a in meta if a not in portrait]


def crop_to(path, size, boxes):
    """Fill size, centred on the faces if any, else on the middle."""
    with Image.open(path) as source:
        im = source.convert("RGB")
    scale = max(size[0] / im.width, size[1] / im.height)
    cw, ch = size[0] / scale, size[1] / scale
    if boxes:
        cx = (min(b[0] for b in boxes) + max(b[2] for b in boxes)) / 2 * im.width
        cy = (min(b[1] for b in boxes) + max(b[3] for b in boxes)) / 2 * im.height
    else:
        cx, cy = im.width / 2, im.height / 2
    # rounding can leave a hair outside the picture, which Pillow refuses
    x = max(0, min(cx - cw / 2, im.width - cw))
    y = max(0, min(cy - ch / 2, im.height - ch))
    return im.resize(size, Image.LANCZOS, box=(x, y, min(x + cw, im.width), min(y + ch, im.height)))


def compose(ids, meta):
    canvas = Image.new("RGB", (W, H), (255, 255, 255))
    path = lambda a: os.path.join(ORIGINALS, a + ".jpg")
    if len(ids) == 2:
        for n, a in enumerate(ids):
            canvas.paste(crop_to(path(a), (HALF, H), meta[a]["faces"]), (n * (HALF + GAP), 0))
        return canvas
    a = ids[0]
    ratio = meta[a]["w"] / meta[a]["h"]
    if ratio > WIDE or NARROW <= ratio <= SQUARISH or ratio < NARROW:
        with Image.open(path(a)) as source:
            im = source.convert("RGB")
        scale = min(W / im.width, H / im.height)
        im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
        canvas.paste(im, ((W - im.width) // 2, (H - im.height) // 2))
        return canvas
    return crop_to(path(a), (W, H), meta[a]["faces"])


def frame_name(ids, meta):
    """Readable in kick.frame -list: date taken and the start of each id."""
    return meta[ids[0]]["date"][:10] + "_" + "+".join(a[:8] for a in ids) + ".bin"


def convert_all(meta):
    wanted = {frame_name(s, meta): s for s in screens(meta)}
    settings = dict(SETTINGS, layout=LAYOUT)
    redo = load("settings.json", None) != settings
    made, failed = 0, False
    # newest first, so there is something to show while the rest is drawn
    for name in sorted(wanted, reverse=True):
        dst = os.path.join(FRAMES, name)
        color = os.path.join(COLOR, name + ".jpg")
        need_frame = redo or not os.path.exists(dst)
        thumb = os.path.join(THUMB, name + ".jpg")
        if not need_frame and os.path.exists(color) and os.path.exists(thumb):
            continue
        try:
            canvas = compose(wanted[name], meta)
            if need_frame:
                with tempfile.NamedTemporaryFile(suffix=".png", dir=LIB) as tmp:
                    canvas.save(tmp.name, compress_level=1)
                    packed, _ = render(tmp.name, **SETTINGS)
                with open(dst + ".tmp", "wb") as f:
                    f.write(packed)
                os.replace(dst + ".tmp", dst)
                made += 1
            canvas.save(color + ".tmp.jpg", quality=85)
            os.replace(color + ".tmp.jpg", color)
            canvas.resize((240, 180), Image.LANCZOS).save(thumb + ".tmp.jpg", quality=70)
            os.replace(thumb + ".tmp.jpg", thumb)
            if made and made % 50 == 0:
                log(f"drawn {made}")
        except Exception as e:
            failed = True
            log(f"convert failed: {name}: {e}")
    stale = [n for n in os.listdir(FRAMES) if n.endswith(".bin") and n not in wanted]
    for name in stale:
        os.remove(os.path.join(FRAMES, name))
    for folder in (COLOR, THUMB):  # copies of screens that are gone
        for name in os.listdir(folder):
            if name.endswith(".jpg") and not name.endswith(".tmp.jpg") and name[:-4] not in wanted:
                os.remove(os.path.join(folder, name))
    if not failed:
        save("settings.json", settings)
    if made or stale:
        log(f"drew {made} screens, removed {len(stale)}, {len(wanted)} in all")


def main():
    os.makedirs(ORIGINALS, exist_ok=True)
    os.makedirs(FRAMES, exist_ok=True)
    os.makedirs(COLOR, exist_ok=True)
    os.makedirs(THUMB, exist_ok=True)
    lock = open(os.path.join(LIB, "sync.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("another sync is running")
    try:
        with open(KEY_FILE) as f:
            key = f.read().strip()
    except OSError as e:
        note(f"no API key: {e}")
        sys.exit(f"no API key: {e}")
    meta = mirror(key)
    if meta:
        try:  # hand-made fixes from lib1/my-fixes
            import frame13_restore
            frame13_restore.take_fixes(meta)
        except Exception as e:
            log(f"my-fixes failed: {e}")
        convert_all(meta)


if __name__ == "__main__":
    main()
