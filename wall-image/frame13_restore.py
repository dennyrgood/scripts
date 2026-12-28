#!/usr/bin/env python3
"""Restore old Library1 photos on ImageBeast, for review before they're used.

  frame13_restore.py                 restore anything new, check it, mail it
  frame13_restore.py run --limit 2 --no-mail      a short trial
  frame13_restore.py apply           say what "apply --go" would do
  frame13_restore.py apply --go      use what's left in the review folder

Run nightly by LaunchAgent com.dennis.wall-frame13-restore, or as kick.restore.

A favorite dated before CUTOFF is restored once, from its unrestored copy, into
lib1/restore-review/ (originals/ and nosnapback/ beside it for comparison). An
Ollama vision model marks suspect ones. Delete what you don't want, then apply:
files still there replace lib1/originals, and a deleted one goes back to (or
stays) unrestored. Nothing changes in the library until you apply.

A fix made by hand: drop it into lib1/my-fixes and the hourly sync uses it
(ComfyUI's PNG as saved, which says which photo it came from).

lib1/restore.json records what was done; delete an entry under "photos" to have
that photo restored again. Replaced photos are kept in lib1/originals-unrestored.
"""
import argparse
import fcntl
import hashlib
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from email.message import EmailMessage
from email.utils import make_msgid
from html import escape

from PIL import Image, ImageStat

import frame13_outpaint as op

BASE = os.path.dirname(os.path.abspath(__file__))
LIB = os.path.expanduser("~/spectra6-frame/lib1")
ORIGINALS = os.path.join(LIB, "originals")
BACKUP = os.path.join(LIB, "originals-unrestored")
REVIEW = os.path.join(LIB, "restore-review")
FRAMES = os.path.join(LIB, "frames")
STATE = os.path.join(LIB, "restore.json")
FIXES = os.path.join(LIB, "my-fixes")
op.OUTBOX = os.path.join(LIB, "outbox")  # not Library0's, so mail isn't sent twice

CUTOFF = "2005"      # only photos taken before this year
PROMPT = "restore image"  # longer prompts invented people and added colour
MAX_ERRORS = 3
PER_MAIL = 50
JUDGE_PROMPT = """Image 1 is an old family photo. Image 2 is an AI restoration of it. Cleaner, sharper, better colour and contrast, whiter borders and removed scratches or stains are all expected and fine.
Fail it only if you see any of: a person, face, hand or animal added, removed or duplicated; a face that looks like a different person, or has a changed expression or gaze; a black-and-white or sepia photo that has been colourised; objects or lettering invented, lost or garbled; a heavily blurred original turned into crisp invented detail.
Answer in JSON: {"problem": "<short description, or none>", "pass": true or false}"""


def log(msg):
    print(f"{time.strftime('%F %T')} {msg}", flush=True)


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha1(f.read()).hexdigest()


def read_meta():
    with open(os.path.join(LIB, "meta.json")) as f:
        return json.load(f)


def write_state(state):
    with open(STATE + ".tmp", "w") as f:
        json.dump(state, f, indent=1)
    os.replace(STATE + ".tmp", STATE)


def read_state():
    if os.path.exists(STATE):
        with open(STATE) as f:  # unreadable must stop the run, not start over
            return json.load(f)
    # first run: whatever has a backup was already replaced by a restored copy
    applied = {}
    if os.path.isdir(BACKUP):
        for name in os.listdir(BACKUP):
            current = os.path.join(ORIGINALS, name)
            if name.endswith(".jpg") and os.path.exists(current):
                applied[name[:-4]] = sha(current)
    return {"photos": {}, "applied": applied}


def source(asset, state):
    """The unrestored file for this photo."""
    current = os.path.join(ORIGINALS, asset + ".jpg")
    saved = os.path.join(BACKUP, asset + ".jpg")
    if os.path.exists(saved) and state["applied"].get(asset) == sha(current):
        return saved
    return current


def graph(image):
    def n(cls, **inputs):
        return {"class_type": cls, "inputs": inputs}

    size = {"width": ["size", 0], "height": ["size", 1]}
    return {
        "unet": n("UNETLoader", unet_name="ideogram_4.6_int8_convrot.safetensors", weight_dtype="default"),
        "clip": n("CLIPLoader", clip_name="qwen3vl_8b_int8_convrot.safetensors", type="ideogram4",
                  device="default"),
        "vae": n("VAELoader", vae_name="FLUX2\\flux2-vae.safetensors"),
        "lora": n("LoraLoader", model=["unet", 0], clip=["clip", 0], strength_model=0, strength_clip=1,
                  lora_name="qwen3vl_8b_ideogram_4.6_magic_prompt_lora_bf16.safetensors"),
        "img": n("LoadImage", image=image),
        "size": n("GetImageSize", image=["img", 0]),
        "magic": n("Ideogram46MagicPrompt", clip=["lora", 1], prompt=PROMPT, seed=42, max_length=8192,
                   temperature=0.7, top_k=20, top_p=0.8, **size, **{"images.image1": ["img", 0]}),
        "text": n("CLIPTextEncode", text=["magic", 0], clip=["clip", 0]),
        "ref": n("ReferenceMultiLatent", positive=["text", 0], vae=["vae", 0], resolution="keep resolution",
                 **{"images.image0": ["img", 0]}),
        "guide": n("BasicGuider", model=["unet", 0], conditioning=["ref", 0]),
        "sampler": n("KSamplerSelect", sampler_name="euler"),
        "noise": n("RandomNoise", noise_seed=random.randrange(2**50)),
        "sigmas": n("Ideogram4Scheduler", steps=12, mu=1.25, std=2.25, alpha=0.25, **size),
        "run": n("SamplerCustomAdvanced", noise=["noise", 0], guider=["guide", 0], sampler=["sampler", 0],
                 sigmas=["sigmas", 0], latent_image=["ref", 2]),
        "dec": n("VAEDecode", samples=["run", 0], vae=["vae", 0]),
        "snap": n("Ideogram46Snapback", image=["dec", 0], reference=["img", 0], change_threshold=15,
                  blur=8, feather=60, shade_match=True),
        "out": n("PreviewImage", images=["snap", 0]),
        "raw": n("PreviewImage", images=["dec", 0]),
    }


def restore(asset, src):
    """(with snapback, without)."""
    up = op.upload(op.load(src), "restore_" + asset)
    sent = op.api(op.COMFY + "/prompt", {"prompt": graph(up)})
    if sent.get("node_errors"):
        raise RuntimeError(json.dumps(sent["node_errors"])[:300])
    pid = sent["prompt_id"]
    deadline = time.time() + 900
    while True:
        time.sleep(3)
        history = op.api(f"{op.COMFY}/history/{pid}")
        if pid in history:
            break
        if time.time() > deadline:
            raise RuntimeError("ComfyUI took more than 15 minutes")
    result = history[pid]
    if result["status"]["status_str"] != "success":
        raise RuntimeError("ComfyUI failed: " + json.dumps(result["status"])[-300:])
    images = []
    for node in ("out", "raw"):
        query = urllib.parse.urlencode(result["outputs"][node]["images"][0])
        with urllib.request.urlopen(f"{op.COMFY}/view?{query}", timeout=60) as r:
            images.append(Image.open(io.BytesIO(r.read())).convert("RGB"))
    return images


def tint_spread(path):
    """How much the colour varies, ignoring borders. A toned B&W print scores low."""
    im = op.load(path)
    w, h = im.size
    lab = im.crop((w // 6, h // 6, w - w // 6, h - h // 6)).resize((200, 200)).convert("LAB")
    return sum(ImageStat.Stat(lab).stddev[1:])


def judge(before, after):
    was, now = tint_spread(before), tint_spread(after)
    if was < 9 and now > max(10, was * 1.8):  # the model misses this
        return "flagged", "colour added to a black-and-white photo"
    body = {"model": op.JUDGE, "stream": False, "think": False,
            "format": {"type": "object", "required": ["problem", "pass"],
                       "properties": {"problem": {"type": "string"}, "pass": {"type": "boolean"}}},
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 1500},
            "messages": [{"role": "user", "content": JUDGE_PROMPT,
                          "images": [op.jpeg64(op.load(before)), op.jpeg64(op.load(after))]}]}
    try:
        text = op.api(op.OLLAMA + "/api/chat", body, timeout=300)["message"]["content"]
        answer = json.loads(text[text.index("{"):text.rindex("}") + 1])
        return "ok" if answer["pass"] else "flagged", str(answer["problem"])
    except Exception as e:
        return "unchecked", f"check did not run: {e}"


def restore_new(state, limit):
    meta = read_meta()
    todo = []
    for asset, info in sorted(meta.items(), key=lambda kv: kv[1]["date"]):
        if not info["date"] or info["date"] >= CUTOFF:
            continue
        if not os.path.exists(os.path.join(ORIGINALS, asset + ".jpg")):
            continue
        src = source(asset, state)
        digest = sha(src)
        entry = state["photos"].get(asset)
        if entry and entry["src"] == digest and (entry["status"] != "error" or entry["errors"] >= MAX_ERRORS):
            continue
        todo.append((asset, info, src, digest, entry["errors"] if entry and entry["src"] == digest else 0))
    todo = todo[:limit]
    if not todo or not op.comfy_idle():
        return
    log(f"restoring {len(todo)} photo(s)")
    for folder in (REVIEW, os.path.join(REVIEW, "originals"), os.path.join(REVIEW, "nosnapback")):
        os.makedirs(folder, exist_ok=True)
    streak = 0
    for asset, info, src, digest, errors in todo:
        name = f"{info['date'][:10].replace('-', '')} - {asset}.jpg"
        try:
            done, raw = restore(asset, src)
            shutil.copyfile(src, os.path.join(REVIEW, "originals", name))
            done.save(os.path.join(REVIEW, name), quality=95)
            raw.save(os.path.join(REVIEW, "nosnapback", name), quality=95)
            state["photos"][asset] = {"src": digest, "file": name, "status": "pending", "errors": 0,
                                      "check": None, "note": "", "mailed": False}
            streak = 0
            log(f"restored {name}")
        except Exception as e:
            state["photos"][asset] = {"src": digest, "file": name, "status": "error",
                                      "errors": errors + 1, "note": str(e)[:300]}
            streak += 1
            log(f"restore failed ({errors + 1}): {name}: {e}")
        write_state(state)
        if streak >= 3:
            log("3 failures in a row, stopping until the next run")
            break
    op.free_comfy()


def check(state):
    todo = [p for p in state["photos"].values()
            if p["status"] == "pending" and p["check"] in (None, "unchecked") and not p["mailed"]
            and os.path.exists(os.path.join(REVIEW, p["file"]))]
    if not todo or not op.comfy_idle():
        return
    op.free_comfy()  # make room for the vision model
    for p in todo:
        p["check"], p["note"] = judge(os.path.join(REVIEW, "originals", p["file"]),
                                      os.path.join(REVIEW, p["file"]))
        log(f"check {p['file']}: {p['check']}: {p['note']}")
        write_state(state)
    op.unload_judge()


def queue_mail(state):
    new = [p for p in state["photos"].values()
           if p["status"] == "pending" and not p["mailed"]
           and os.path.exists(os.path.join(REVIEW, p["file"]))]
    gave_up = [p for p in state["photos"].values()
               if p["status"] == "error" and p["errors"] >= MAX_ERRORS and not p.get("mailed")]
    if gave_up:
        queue_note(f"Photo restore: gave up on {len(gave_up)} photo(s)",
                   [f"{p['file']}: {p['note']}" for p in gave_up])
        for p in gave_up:
            p["mailed"] = True
        write_state(state)
    order = ["flagged", "unchecked", None, "ok"]
    new.sort(key=lambda p: (order.index(p["check"]), p["file"]))
    flagged = sum(p["check"] == "flagged" for p in new)
    os.makedirs(op.OUTBOX, exist_ok=True)
    batches = [new[i:i + PER_MAIL] for i in range(0, len(new), PER_MAIL)]
    for number, batch in enumerate(batches, 1):
        subject = f"Photo restore: {len(new)} to review, {flagged} flagged"
        if len(batches) > 1:
            subject += f" (mail {number} of {len(batches)})"
        how = (f"Each photo below: original on the left, restored on the right. "
               f"To keep a restored photo, do nothing. To reject one, delete its file from "
               f"{REVIEW} on FleetDev; the frame then keeps the original of that photo. "
               "Nothing changes until you run 'kick.restore apply --go'. Files left over from "
               "earlier mails are kept too, so check the folder. Run 'kick.restore apply' first "
               "to see what would change.")
        pictures, html, text = [], [f"<p>{escape(how)}</p>"], [subject, "", how, ""]
        for p in batch:
            label = {"ok": "passed", "flagged": "FLAGGED"}.get(p["check"], "not checked")
            note = "" if p["note"].lower() in ("", "none") else p["note"]
            text.append(f"{p['file']}: {label}. {note}")
            html.append(f"<p><b>{escape(p['file'])}</b>: {label}<br>{escape(note)}</p><p>")
            for folder in (os.path.join(REVIEW, "originals"), REVIEW):
                cid = make_msgid(domain="frame13")
                pictures.append((cid, op.thumb(op.load(os.path.join(folder, p["file"])))))
                html.append(f'<img src="cid:{cid[1:-1]}" style="max-width:48%;vertical-align:middle;margin-right:1%">')
            html.append("</p>")
        msg = EmailMessage()
        msg["From"] = op.MAIL_TO
        msg["To"] = op.MAIL_TO
        msg["Cc"] = op.MAIL_CC
        msg["Subject"] = subject
        msg.set_content("\n".join(text))
        msg.add_alternative("<html><body>" + "".join(html) + "</body></html>", subtype="html")
        for cid, data in pictures:
            msg.get_payload()[1].add_related(data, "image", "jpeg", cid=cid)
        path = os.path.join(op.OUTBOX, f"{time.strftime('%Y%m%d-%H%M%S')}-{number:02}.eml")
        with open(path, "wb") as f:
            f.write(bytes(msg))
        for p in batch:
            p["mailed"] = True
        write_state(state)


def apply(state, go):
    if not os.path.isdir(REVIEW):
        sys.exit(f"no review folder at {REVIEW}, nothing to do")
    meta = read_meta()
    use, drop = [], []
    for asset, p in state["photos"].items():
        if p["status"] != "pending" or asset not in meta:
            continue
        (use if os.path.exists(os.path.join(REVIEW, p["file"])) else drop).append((asset, p))
    revert = [asset for asset, _ in drop
              if source(asset, state) == os.path.join(BACKUP, asset + ".jpg")]
    print(f"{len(use)} restored photos to use, {len(drop)} rejected, "
          f"of which {len(revert)} go back to unrestored")
    if not go:
        print('nothing changed; "apply --go" does it')
        return
    if not use and not drop:
        return

    os.makedirs(BACKUP, exist_ok=True)
    done = os.path.join(REVIEW, "applied")
    os.makedirs(done, exist_ok=True)
    changed = []
    with open(os.path.join(LIB, "sync.lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            sys.exit("the hourly sync is running; try again in a few minutes")
        for asset, p in use:
            current = os.path.join(ORIGINALS, asset + ".jpg")
            saved = os.path.join(BACKUP, asset + ".jpg")
            if source(asset, state) == current:  # current is unrestored: keep it
                if os.path.exists(saved) and sha(saved) != sha(current):
                    os.rename(saved, saved[:-4] + f".{time.strftime('%Y%m%d%H%M%S')}.old.jpg")
                shutil.copyfile(current, saved)
            picked = os.path.join(REVIEW, p["file"])
            shutil.copyfile(picked, current + ".tmp")
            os.replace(current + ".tmp", current)
            state["applied"][asset] = sha(current)
            p["status"] = "applied"
            os.replace(picked, os.path.join(done, p["file"]))
            changed.append(asset)
            write_state(state)
        for asset, p in drop:
            if asset in revert:
                current = os.path.join(ORIGINALS, asset + ".jpg")
                shutil.copyfile(os.path.join(BACKUP, asset + ".jpg"), current + ".tmp")
                os.replace(current + ".tmp", current)
                del state["applied"][asset]
                changed.append(asset)
            p["status"] = "rejected"
            write_state(state)
        redraw = [f for f in os.listdir(FRAMES)
                  if f.endswith(".bin") and any(a[:8] in f for a in changed)]
        for frame in redraw:
            os.remove(os.path.join(FRAMES, frame))
    print(f"changed {len(changed)} photos, redrawing {len(redraw)} screens")
    subprocess.run([sys.executable, os.path.join(BASE, "frame13_immich.py")], check=True)


def queue_note(subject, lines):
    """A plain mail about something that didn't work; send_outbox() delivers it."""
    msg = EmailMessage()
    msg["From"] = op.MAIL_TO
    msg["To"] = op.MAIL_TO
    msg["Cc"] = op.MAIL_CC
    msg["Subject"] = subject
    msg.set_content("\n".join(lines))
    os.makedirs(op.OUTBOX, exist_ok=True)
    with open(os.path.join(op.OUTBOX, f"{time.strftime('%Y%m%d-%H%M%S')}-note.eml"), "wb") as f:
        f.write(bytes(msg))


def fix_target(path, meta):
    """The library photo a hand-made fix belongs to: ComfyUI's PNG names the
    file it loaded; failing that, the fix's own file name."""
    uuid_re = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
    with Image.open(path) as im:
        graph = json.loads(im.info.get("prompt") or "{}")
    loaded = [str(node["inputs"].get("image", "")) for node in graph.values()
              if node.get("class_type") == "LoadImage"]
    for names in (loaded, [os.path.basename(path)]):
        found = {a for n in names for a in re.findall(uuid_re, n) if a in meta}
        if len(found) == 1:
            return found.pop()
    raise ValueError("can't tell which library photo this is")


def take_fixes(meta):
    """Put what was dropped in lib1/my-fixes into the library. Called by the
    hourly sync, which holds sync.lock and redraws the screens removed here."""
    if not os.path.isdir(FIXES):
        return
    dropped = [os.path.join(FIXES, n) for n in os.listdir(FIXES)
               if not n.startswith(".") and n.lower().endswith((".png", ".jpg", ".jpeg"))]
    waiting = os.path.isdir(op.OUTBOX) and any(n.endswith(".eml") for n in os.listdir(op.OUTBOX))
    if not dropped and not waiting:
        return
    with open(os.path.join(LIB, "restore.lock"), "w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            log("a restore is running, my-fixes waits for the next sync")
            return
        state = read_state()
        reported = state.setdefault("reported", {})  # one mail per unusable file
        bad = []
        done = os.path.join(FIXES, "done")
        os.makedirs(done, exist_ok=True)
        os.makedirs(BACKUP, exist_ok=True)
        for path in sorted(dropped, key=os.path.getmtime):  # the newest wins
            name = os.path.basename(path)
            try:
                asset = fix_target(path, meta)
                current = os.path.join(ORIGINALS, asset + ".jpg")
                saved = os.path.join(BACKUP, asset + ".jpg")
                op.load(path).save(current + ".tmp", "JPEG", quality=95)
                before = source(asset, state)
                digest = sha(before)
                if before == current:  # still unrestored: keep it
                    if os.path.exists(saved) and sha(saved) != digest:
                        os.rename(saved, saved[:-4] + f".{time.strftime('%Y%m%d%H%M%S')}.old.jpg")
                    shutil.copyfile(current, saved)
                os.replace(current + ".tmp", current)
                state["applied"][asset] = sha(current)
                state["photos"][asset] = {"src": digest, "file": name, "status": "applied", "errors": 0,
                                          "check": None, "note": "from my-fixes", "mailed": True}
                write_state(state)
                for frame in os.listdir(FRAMES):
                    if frame.endswith(".bin") and asset[:8] in frame:
                        os.remove(os.path.join(FRAMES, frame))
                target = os.path.join(done, name)
                if os.path.exists(target):
                    target = os.path.join(done, f"{time.strftime('%Y%m%d%H%M%S')} {name}")
                os.rename(path, target)
                log(f"my-fixes: {name} replaces {asset}")
            except Exception as e:  # left in place, tried again next time
                log(f"my-fixes: {name} not used: {e}")
                if reported.get(name) != os.path.getmtime(path):
                    reported[name] = os.path.getmtime(path)
                    bad.append(f"{name}: {e}")
        if bad:
            write_state(state)
            queue_note(f"Photo frame: {len(bad)} of your fixes not used",
                       bad + ["", f"They are still in {FIXES} on FleetDev."])
        op.send_outbox()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", choices=["run", "apply"], default="run")
    parser.add_argument("--go", action="store_true", help="apply: make the changes")
    parser.add_argument("--limit", type=int, help="run: restore at most this many")
    parser.add_argument("--no-mail", action="store_true")
    args = parser.parse_args()

    lock = open(os.path.join(LIB, "restore.lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        sys.exit("a restore run or apply is already going")
    state = read_state()
    write_state(state)
    if args.command == "apply":
        apply(state, args.go)
        return
    restore_new(state, args.limit)
    check(state)
    if not args.no_mail:
        queue_mail(state)
        op.send_outbox()


if __name__ == "__main__":
    main()
