"""Outpaint photos that aren't 4:3, check the results, and email a summary.

Used by frame13_sync.py. ImageBeast does the work: ComfyUI runs the Flux 2
Klein flow from "01 Laura - Outpaint.json" (padding worked out per photo, and
SeedVR2 attention "sdpa"), then an Ollama vision model checks each result.

Under ~/spectra6-frame:
  ready/<name>    accepted 4:3 version, shown instead of the original.
                  Delete it to have it redone; replace it with your own fix.
  review/<name>   failed the check twice. Move it to ready/ to use it anyway,
                  or delete it to try again.
  outpaint.json   source mtime and attempt count per photo
  outbox/         mail not sent yet
"""
import base64
import io
import json
import os
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from email.message import EmailMessage
from email.utils import make_msgid
from html import escape

from PIL import Image, ImageOps, ImageStat

LOCAL = os.path.expanduser("~/spectra6-frame")
ORIGINALS = os.path.join(LOCAL, "originals")
READY = os.path.join(LOCAL, "ready")
REVIEW = os.path.join(LOCAL, "review")
OUTBOX = os.path.join(LOCAL, "outbox")
STATE = os.path.join(LOCAL, "outpaint.json")

COMFY = "http://imagebeast:8188"
OLLAMA = "http://imagebeast:11434"
JUDGE = "gemma4:31b-it-qat"
MSMTP = "/opt/homebrew/bin/msmtp"
MAIL_TO = "dennis.mathes@icloud.com"
MAIL_CC = "dennyrgood@yahoo.com"

SIZE = (1600, 1200)
NEAR = 0.03          # this close to 4:3 is cropped instead of outpainted
SEED = 10347         # the workflow's seed; each further attempt adds 1
TRIES = 2            # attempts before a photo goes to review/
MAX_ERRORS = 3       # ComfyUI errors before a photo is left alone
PROMPT = ("Eliminate grey areas，Expand and integrate the scene of the image by "
          "referencing elements outside the grey areas on either side of the scene. ")
JUDGE_PROMPT = """Image 1 is an original picture. Image 2 is the same picture widened or heightened by AI outpainting to fill a 4:3 frame.
Inspect only the newly added areas in image 2. Fail it if you see any of: a duplicated or ghost person, face or animal; plain bars or blank bands left unfilled; invented or garbled text, or a copied signature; a visible seam or a picture-frame edge floating inside the image; badly deformed objects.
Extra scenery or objects that look natural are fine.
Answer in JSON: {"problem": "<short description, or none>", "pass": true or false}"""


def log(msg):
    print(f"{time.strftime('%F %T')} {msg}", flush=True)


def load(path):
    return ImageOps.exif_transpose(Image.open(path)).convert("RGB")


def near_4_3(path):
    w, h = load(path).size
    return abs(w / h / (SIZE[0] / SIZE[1]) - 1) <= NEAR


def source_for(name):
    """(file to convert, whether to crop it to fill the panel)."""
    ready = os.path.join(READY, name)
    if os.path.exists(ready):
        return ready, True
    original = os.path.join(ORIGINALS, name)
    return original, near_4_3(original)


def read_state():
    try:
        with open(STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def write_state(state):
    with open(STATE + ".tmp", "w") as f:
        json.dump(state, f, indent=1)
    os.replace(STATE + ".tmp", STATE)


def save(image, path):
    stem, ext = os.path.splitext(path)
    tmp = stem + ".tmp" + ext
    image.save(tmp)
    os.replace(tmp, path)


def api(url, payload=None, timeout=60, data=None, ctype="application/json"):
    if payload is not None:
        data = json.dumps(payload).encode()
    req = urllib.request.Request(url, data, {"Content-Type": ctype} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{url}: {e.code} {e.read().decode(errors='replace')[:300]}")
    return json.loads(body) if body else {}


def upload(image, name):
    buf = io.BytesIO()
    image.save(buf, "PNG")
    b = uuid.uuid4().hex
    safe = "frame13_" + name.replace(" ", "_").replace('"', "_") + ".png"
    body = (f'--{b}\r\nContent-Disposition: form-data; name="overwrite"\r\n\r\ntrue\r\n'
            f'--{b}\r\nContent-Disposition: form-data; name="image"; filename="{safe}"\r\n'
            f"Content-Type: image/png\r\n\r\n").encode() + buf.getvalue() + f"\r\n--{b}--\r\n".encode()
    return api(COMFY + "/upload/image", data=body, ctype="multipart/form-data; boundary=" + b)["name"]


def outpaint(name, seed):
    """Run one photo through the Klein flow and return the 1600x1200 result."""
    im = load(os.path.join(ORIGINALS, name))

    def r16(v):
        return max(16, round(v / 16) * 16)

    if im.width / im.height < 4 / 3:  # extend sideways
        h = 1024 if im.height >= im.width else r16(1024 * im.height / im.width)
        w = r16(h * im.width / im.height)
        W, H = r16(h * 4 / 3), h
    else:                             # extend up and down
        w = 1024
        h = r16(w * im.height / im.width)
        W, H = w, 768
    up = upload(ImageOps.fit(im, (w, h), Image.LANCZOS), name)
    left, top = (W - w) // 16 * 8, (H - h) // 16 * 8

    def n(cls, **inputs):
        return {"class_type": cls, "inputs": inputs}

    graph = {
        "i": n("LoadImage", image=up),
        "p": n("ImagePadForOutpaint", image=["i", 0], left=left, top=top,
               right=W - w - left, bottom=H - h - top, feathering=50),
        "g": n("DrawMaskOnImage", image=["p", 0], mask=["p", 1], color="127,127,127", device="cpu"),
        "u": n("UNETLoader", unet_name="FLUX2\\flux-2-klein-9b-fp8mixed.safetensors", weight_dtype="default"),
        "c": n("CLIPLoader", clip_name="FLUX2\\qwen_3_8b_fp8mixed.safetensors", type="flux2", device="default"),
        "v": n("VAELoader", vae_name="FLUX2\\flux2-vae.safetensors"),
        "pos": n("CLIPTextEncode", clip=["c", 0], text=PROMPT),
        "neg": n("ConditioningZeroOut", conditioning=["pos", 0]),
        "e": n("VAEEncode", pixels=["g", 0], vae=["v", 0]),
        "rp": n("ReferenceLatent", conditioning=["pos", 0], latent=["e", 0]),
        "rn": n("ReferenceLatent", conditioning=["neg", 0], latent=["e", 0]),
        "ic": n("InpaintModelConditioning", positive=["rp", 0], negative=["rn", 0], vae=["v", 0],
                pixels=["g", 0], mask=["p", 1], noise_mask=False),
        "dd": n("DifferentialDiffusion", model=["u", 0], strength=1.0),
        "cg": n("CFGGuider", model=["dd", 0], positive=["ic", 0], negative=["ic", 1], cfg=1.0),
        "ks": n("KSamplerSelect", sampler_name="euler"),
        "sg": n("Flux2Scheduler", steps=4, width=W, height=H),
        "no": n("RandomNoise", noise_seed=seed),
        "la": n("EmptyFlux2LatentImage", width=W, height=H, batch_size=1),
        "s": n("SamplerCustomAdvanced", noise=["no", 0], guider=["cg", 0], sampler=["ks", 0],
               sigmas=["sg", 0], latent_image=["la", 0]),
        "d": n("VAEDecode", samples=["s", 0], vae=["v", 0]),
        "sv": n("SeedVR2LoadVAEModel", model="ema_vae_fp16.safetensors", device="cuda:0",
                encode_tiled=True, encode_tile_size=1024, encode_tile_overlap=128,
                decode_tiled=True, decode_tile_size=1024, decode_tile_overlap=128,
                tile_debug="false", offload_device="cpu", cache_model=False),
        "sm": n("SeedVR2LoadDiTModel", model="seedvr2_ema_7b_sharp-Q4_K_M.gguf", device="cuda:0",
                blocks_to_swap=16, swap_io_components=False, offload_device="cpu",
                cache_model=False, attention_mode="sdpa"),
        "up": n("SeedVR2VideoUpscaler", image=["d", 0], dit=["sm", 0], vae=["sv", 0], seed=2238721498,
                resolution=1200, max_resolution=4096, batch_size=5, uniform_batch_size=False,
                color_correction="lab", temporal_overlap=0, prepend_frames=0, input_noise_scale=0,
                latent_noise_scale=0, offload_device="cpu", enable_debug=False),
        "out": n("PreviewImage", images=["up", 0]),
    }
    pid = api(COMFY + "/prompt", {"prompt": graph})["prompt_id"]
    deadline = time.time() + 600
    while True:
        time.sleep(3)
        history = api(f"{COMFY}/history/{pid}")
        if pid in history:
            break
        if time.time() > deadline:
            raise RuntimeError("ComfyUI took more than 10 minutes")
    result = history[pid]
    if result["status"]["status_str"] != "success":
        raise RuntimeError("ComfyUI failed: " + json.dumps(result["status"])[-300:])
    query = urllib.parse.urlencode(result["outputs"]["out"]["images"][0])
    with urllib.request.urlopen(f"{COMFY}/view?{query}", timeout=60) as r:
        out = Image.open(io.BytesIO(r.read())).convert("RGB")
    return ImageOps.fit(out, SIZE, Image.LANCZOS)


def has_bars(original, result):
    """A flat band along an added edge, where the original's edge wasn't flat."""
    sideways = original.width / original.height < 4 / 3
    if not sideways:  # turn it so the added edges are left and right
        original, result = original.transpose(Image.TRANSPOSE), result.transpose(Image.TRANSPOSE)
    o, r = original.convert("L"), result.convert("L")
    for from_right in (False, True):
        x = o.width - 3 if from_right else 2
        if ImageStat.Stat(o.crop((x, 0, x + 1, o.height))).stddev[0] < 12:
            continue
        flat = 0
        for i in range(r.width // 4):
            x = r.width - 1 - i if from_right else i
            if ImageStat.Stat(r.crop((x, 0, x + 1, r.height))).stddev[0] >= 4:
                break
            flat += 1
        if flat >= r.width * 0.04:
            return True
    return False


def jpeg64(image):
    image = image.copy()
    image.thumbnail((1024, 1024))
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=90)
    return base64.b64encode(buf.getvalue()).decode()


def judge(name, result):
    """(passed True/False, or None if the check couldn't run; what it saw)."""
    original = load(os.path.join(ORIGINALS, name))
    if has_bars(original, result):
        return False, "plain bars left at the edge"
    body = {"model": JUDGE, "stream": False, "think": False,
            "format": {"type": "object", "required": ["problem", "pass"],
                       "properties": {"problem": {"type": "string"}, "pass": {"type": "boolean"}}},
            "options": {"temperature": 0, "num_ctx": 8192, "num_predict": 1500},
            "messages": [{"role": "user", "content": JUDGE_PROMPT,
                          "images": [jpeg64(original), jpeg64(result)]}]}
    try:
        text = api(OLLAMA + "/api/chat", body, timeout=300)["message"]["content"]
        answer = json.loads(text[text.index("{"):text.rindex("}") + 1])
        return bool(answer["pass"]), str(answer["problem"])
    except Exception as e:
        return None, f"check did not run: {e}"


def comfy_idle():
    try:
        q = api(COMFY + "/queue", timeout=10)
    except Exception as e:
        log(f"ImageBeast not reachable, outpainting waits: {e}")
        return False
    if q["queue_running"] or q["queue_pending"]:
        log("ComfyUI is busy, outpainting waits")
        return False
    return True


def free_comfy():
    try:
        api(COMFY + "/free", {"unload_models": True, "free_memory": True})
    except Exception as e:
        log(f"could not unload ComfyUI models: {e}")


def unload_judge():
    try:
        api(OLLAMA + "/api/generate", {"model": JUDGE, "keep_alive": 0})
    except Exception as e:
        log(f"could not unload {JUDGE}: {e}")


def pending(names, state):
    todo = []
    for name in sorted(names):
        path = os.path.join(ORIGINALS, name)
        try:
            if near_4_3(path):
                continue
            mtime = int(os.path.getmtime(path))
        except Exception as e:
            log(f"unreadable, skipped: {name}: {e}")
            continue
        entry = state.get(name)
        if entry and entry["mtime"] != mtime:  # the photo was replaced
            for folder in (READY, REVIEW):
                if os.path.exists(os.path.join(folder, name)):
                    os.remove(os.path.join(folder, name))
            entry = None
        if os.path.exists(os.path.join(READY, name)) or os.path.exists(os.path.join(REVIEW, name)):
            continue
        if not entry:
            entry = state[name] = {"mtime": mtime, "attempts": 0, "errors": 0}
        if entry["errors"] < MAX_ERRORS:
            todo.append(name)
    return todo


def process(names):
    """Outpaint what needs it. Returns one dict per photo that reached an outcome."""
    os.makedirs(READY, exist_ok=True)
    os.makedirs(REVIEW, exist_ok=True)
    state = read_state()
    todo = pending(names, state)
    results = []
    if not todo or not comfy_idle():
        write_state(state)
        return results

    log(f"outpainting {len(todo)} photo(s)")
    for round_no in range(1, TRIES + 1):
        made = {}
        for name in todo:
            entry = state[name]
            try:
                made[name] = outpaint(name, SEED + entry["attempts"])
                entry["attempts"] += 1
                log(f"outpainted {name}")
            except Exception as e:
                entry["errors"] += 1
                log(f"outpaint failed ({entry['errors']}): {name}: {e}")
                if entry["errors"] >= MAX_ERRORS:
                    results.append({"name": name, "status": "error", "note": str(e)[:300], "image": None})
            write_state(state)
        if not made:
            break
        free_comfy()  # make room for the vision model
        todo = []
        for name, image in made.items():
            passed, note = judge(name, image)
            log(f"check {name}: {'pass' if passed else 'unchecked' if passed is None else 'FAIL'}: {note}")
            if passed is False and round_no < TRIES:
                todo.append(name)
                continue
            status = "review" if passed is False else "unchecked" if passed is None else "ok"
            save(image, os.path.join(REVIEW if status == "review" else READY, name))
            results.append({"name": name, "status": status, "note": note, "image": image, "tries": round_no})
        unload_judge()
        if not todo:
            break
    free_comfy()
    return results


LABELS = {"ok": "passed", "unchecked": "in use, but NOT CHECKED", "review": "NEEDS REVIEW",
          "error": "FAILED, giving up", "added": "added, close enough to 4:3 to just crop"}


def thumb(image):
    image = image.copy()
    image.thumbnail((400, 400))
    buf = io.BytesIO()
    image.save(buf, "JPEG", quality=82)
    return buf.getvalue()


def queue_mail(results, added, removed):
    """Write one summary mail to the outbox; send_outbox() delivers it."""
    done = {r["name"] for r in results}
    for name in added:
        path = os.path.join(ORIGINALS, name)
        if name not in done and os.path.exists(path):
            try:
                if near_4_3(path):
                    results.append({"name": name, "status": "added", "note": "", "image": None})
            except Exception:
                pass
    if not results and not removed:
        return

    review = sum(r["status"] in ("review", "error") for r in results)
    subject = f"Photo frame: {len(results)} processed"
    if review:
        subject += f", {review} need attention"
    if removed:
        subject += f", {len(removed)} removed"

    order = ["error", "review", "unchecked", "ok", "added"]
    results.sort(key=lambda r: (order.index(r["status"]), r["name"]))
    pictures, html, text = [], [], [subject, ""]
    for r in results:
        label = LABELS[r["status"]]
        if r.get("tries", 1) > 1:
            label += f" (attempt {r['tries']})"
        note = "" if r["note"].lower() in ("", "none") else r["note"]
        text.append(f"{r['name']}: {label}. {note}")
        html.append(f"<p><b>{escape(r['name'])}</b>: {escape(label)}<br>{escape(note)}</p><p>")
        shown = []
        try:
            shown.append(load(os.path.join(ORIGINALS, r["name"])))
        except Exception:
            pass
        if r["image"] is not None:
            shown.append(r["image"])
        for image in shown:
            cid = make_msgid(domain="frame13")  # short, so the header stays on one line
            pictures.append((cid, thumb(image)))
            html.append(f'<img src="cid:{cid[1:-1]}" style="max-width:48%;vertical-align:middle;margin-right:1%">')
        html.append("</p>")
    if removed:
        line = "Removed (gone from OneDrive): " + ", ".join(removed)
        text.append(line)
        html.append(f"<p>{escape(line)}</p>")
    if review:
        line = f"Rejected versions are in {REVIEW}. Move one to ready/ to use it, or delete it to try again."
        text.append(line)
        html.append(f"<p>{escape(line)}</p>")

    msg = EmailMessage()
    msg["From"] = MAIL_TO
    msg["To"] = MAIL_TO
    msg["Cc"] = MAIL_CC
    msg["Subject"] = subject
    msg.set_content("\n".join(text))
    msg.add_alternative("<html><body>" + "".join(html) + "</body></html>", subtype="html")
    for cid, data in pictures:
        msg.get_payload()[1].add_related(data, "image", "jpeg", cid=cid)

    os.makedirs(OUTBOX, exist_ok=True)
    path = os.path.join(OUTBOX, f"{time.strftime('%Y%m%d-%H%M%S')}.eml")
    with open(path, "wb") as f:
        f.write(bytes(msg))


def send_outbox():
    """Send queued mail; a message that fails stays for the next run."""
    if not os.path.isdir(OUTBOX):
        return
    for entry in sorted(os.listdir(OUTBOX)):
        if not entry.endswith(".eml"):
            continue
        path = os.path.join(OUTBOX, entry)
        with open(path, "rb") as f:
            r = subprocess.run([MSMTP, "--account=icloud", MAIL_TO, MAIL_CC], stdin=f,
                               capture_output=True, timeout=180)
        if r.returncode == 0:
            os.remove(path)
            log(f"mail sent: {entry}")
        else:
            log(f"mail not sent, will retry: {r.stderr.decode(errors='replace').strip()[:200]}")
