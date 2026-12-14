#!/usr/bin/env python3
"""Overwrite Library1's originals with the restored photos you kept.

Takes every "YYYYMMDD - <id>.jpg" left in the picks folder, saves the photo it
replaces to lib1/originals-unrestored, copies the pick to originals/<id>.jpg,
removes the screens that show it and runs the sync to redraw them.

  ./venv/bin/python3 frame13_apply_restored.py           only says what it would do
  ./venv/bin/python3 frame13_apply_restored.py --apply   does it
"""
import fcntl
import filecmp
import os
import re
import shutil
import subprocess
import sys

BASE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.expanduser("~/spectra6-frame/lib1")
PICKS = os.path.join(LIB, "originals restored v2 my pics")
ORIGINALS = os.path.join(LIB, "originals")
BACKUP = os.path.join(LIB, "originals-unrestored")
FRAMES = os.path.join(LIB, "frames")


def main():
    apply = sys.argv[1:] == ["--apply"]
    if sys.argv[1:] and not apply:
        sys.exit(__doc__)

    todo, missing = [], []
    for pick in sorted(os.listdir(PICKS)):
        if pick.startswith(".") or not pick.lower().endswith(".jpg"):
            continue
        name = re.sub(r"^\d{8} - ", "", pick)
        src, dst = os.path.join(PICKS, pick), os.path.join(ORIGINALS, name)
        if not os.path.exists(dst):
            missing.append(pick)  # no longer a favorite
        elif not filecmp.cmp(src, dst, shallow=False):
            todo.append((src, dst, name))

    for pick in missing:
        print(f"skipped, not in the library: {pick}")
    print(f"{len(todo)} photos to replace")
    if not apply:
        print("nothing changed; run again with --apply")
        return
    if not todo:
        return

    os.makedirs(BACKUP, exist_ok=True)
    with open(os.path.join(LIB, "sync.lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("the hourly sync is running; try again in a few minutes")
        redraw = 0
        for src, dst, name in todo:
            saved = os.path.join(BACKUP, name)
            if not os.path.exists(saved):  # keep the first, unrestored one
                shutil.copy2(dst, saved)
            shutil.copyfile(src, dst + ".tmp")
            os.replace(dst + ".tmp", dst)
            for frame in os.listdir(FRAMES):
                if frame.endswith(".bin") and name[:8] in frame:
                    os.remove(os.path.join(FRAMES, frame))
                    redraw += 1
    print(f"replaced {len(todo)}, redrawing {redraw} screens")
    subprocess.run([sys.executable, os.path.join(BASE, "frame13_immich.py")], check=True)


if __name__ == "__main__":
    main()
