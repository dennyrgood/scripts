#!/usr/bin/env python3
"""Photos for the 13.3" Spectra 6 frame (esp-firmware/spectra6_frame).

1. Mirror the OneDrive photo folder into ~/spectra6-frame/originals. The
   OneDrive folder is only ever read.
2. Convert each local copy into ~/spectra6-frame/frames/<name>.bin, which
   wall_server.py serves. Nothing downstream touches OneDrive.
3. Outpaint the photos that aren't 4:3 on ImageBeast, convert those results,
   and email a before/after summary (frame13_outpaint.py).

A photo removed from the source is removed from both local folders. If the
source is missing or empty (OneDrive not running), nothing is removed.

Run by LaunchAgent com.dennis.wall-frame13-sync every 15 minutes, or by hand:
  ./venv/bin/python3 frame13_sync.py
"""
import fcntl
import json
import os
import shutil
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(BASE, "..", "esp-firmware", "spectra6_photo"))
from convert import render  # noqa: E402
from PIL import Image, ImageOps  # noqa: E402

import frame13_outpaint as outpaint  # noqa: E402

SOURCE = os.path.expanduser(
    "~/Library/CloudStorage/OneDrive-Personal/DropBoxReplacement/MathesDropBox/0ComfyUI/SkyFolio/Generated")
LOCAL = os.path.expanduser("~/spectra6-frame")
ORIGINALS = os.path.join(LOCAL, "originals")
FRAMES = os.path.join(LOCAL, "frames")
COLOR = os.path.join(LOCAL, "color")  # full-colour copy of each screen, for the web page
THUMB = os.path.join(LOCAL, "thumb")  # small one, for the page's queue
EXTS = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff")

# Changing any of these reconverts every photo on the next run.
SETTINGS = {"rotate": 90, "saturation": 1.2}
FIT = 2  # bump when the choice of source or cropping changes


def log(msg):
    print(f"{time.strftime('%F %T')} {msg}", flush=True)


def images(folder):
    return {n for n in os.listdir(folder) if n.lower().endswith(EXTS) and not n.startswith(".")}


def mirror():
    """Returns (names newly copied, names removed)."""
    added, removed = [], []
    try:
        wanted = images(SOURCE)
    except OSError as e:
        log(f"source unreadable, keeping local copies: {e}")
        return added, removed
    if not wanted:
        log("source is empty, keeping local copies")
        return added, removed

    for name in sorted(wanted):
        src, dst = os.path.join(SOURCE, name), os.path.join(ORIGINALS, name)
        try:
            s = os.stat(src)
            if os.path.exists(dst):
                d = os.stat(dst)
                if d.st_size == s.st_size and int(d.st_mtime) == int(s.st_mtime):
                    continue
            shutil.copy2(src, dst + ".tmp")
            os.replace(dst + ".tmp", dst)
            added.append(name)
            log(f"copied {name}")
        except OSError as e:
            log(f"copy failed, will retry: {name}: {e}")

    for name in sorted(images(ORIGINALS) - wanted):
        os.remove(os.path.join(ORIGINALS, name))
        removed.append(name)
        log(f"removed local copy of {name} (gone from source)")
    return added, removed


def convert_all():
    settings_file = os.path.join(LOCAL, "settings.json")
    try:
        with open(settings_file) as f:
            same_settings = json.load(f) == dict(SETTINGS, fit=FIT)
    except (OSError, ValueError):
        same_settings = False

    originals = images(ORIGINALS)
    failed = False
    for name in sorted(originals):
        dst = os.path.join(FRAMES, name + ".bin")
        try:
            src, crop = outpaint.source_for(name)
            # a frame carries its source's mtime, so a new or replaced one shows up
            if same_settings and os.path.exists(dst) and int(os.path.getmtime(dst)) == int(os.path.getmtime(src)):
                continue
            packed, _ = render(src, crop=crop, **SETTINGS)
            with open(dst + ".tmp", "wb") as f:
                f.write(packed)
            mtime = os.path.getmtime(src)
            os.utime(dst + ".tmp", (mtime, mtime))
            os.replace(dst + ".tmp", dst)
            log(f"converted {name}")
        except Exception as e:  # a half-written or odd image must not stop the rest
            failed = True
            log(f"convert failed: {name}: {e}")

    for name in sorted(originals):  # the web page's full-colour view
        dst = os.path.join(COLOR, name + ".bin.jpg")
        thumb = os.path.join(THUMB, name + ".bin.jpg")
        try:
            src, crop = outpaint.source_for(name)
            if os.path.exists(thumb) and os.path.exists(dst) and int(os.path.getmtime(dst)) >= int(os.path.getmtime(src)):
                continue
            im = ImageOps.exif_transpose(Image.open(src)).convert("RGB")
            if crop:
                im = ImageOps.fit(im, (1600, 1200), Image.LANCZOS)
            else:
                im = ImageOps.contain(im, (1600, 1200), Image.LANCZOS)
            canvas = Image.new("RGB", (1600, 1200), (255, 255, 255))
            canvas.paste(im, ((1600 - im.width) // 2, (1200 - im.height) // 2))
            canvas.save(dst + ".tmp.jpg", quality=85)
            os.replace(dst + ".tmp.jpg", dst)
            canvas.resize((240, 180), Image.LANCZOS).save(thumb + ".tmp.jpg", quality=70)
            os.replace(thumb + ".tmp.jpg", thumb)
        except Exception as e:
            log(f"colour copy failed: {name}: {e}")
    for folder in (COLOR, THUMB):  # copies of photos that are gone
        for entry in os.listdir(folder):
            if entry.endswith(".bin.jpg") and entry[:-8] not in originals:
                os.remove(os.path.join(folder, entry))

    for entry in sorted(os.listdir(FRAMES)):
        # names starting "_" are hand-made test sheets, not photos
        if entry.endswith(".bin") and not entry.startswith("_") and entry[:-4] not in originals:
            os.remove(os.path.join(FRAMES, entry))
            log(f"removed frame {entry}")

    if not failed:
        with open(settings_file, "w") as f:
            json.dump(dict(SETTINGS, fit=FIT), f)


if __name__ == "__main__":
    os.makedirs(ORIGINALS, exist_ok=True)
    os.makedirs(FRAMES, exist_ok=True)
    os.makedirs(COLOR, exist_ok=True)
    os.makedirs(THUMB, exist_ok=True)
    lock = open(os.path.join(LOCAL, "sync.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("another sync is running")
    added, removed = mirror()
    convert_all()  # new photos can be shown while outpainting runs
    results = outpaint.process(images(ORIGINALS))
    if results:
        convert_all()
    outpaint.queue_mail(results, added, removed)
    outpaint.send_outbox()
