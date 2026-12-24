#!/usr/bin/env python3
"""wall_server.py -- resident daemon serving pixels to fleet_wall_image
ESP32 boards. Generalizes fleet_wall_image_spike/image_server.py's proven
poll/fetch/CRC-verify pattern into two channels PLUS a unified /display
endpoint that switches between them live, via touch:

  /display/frame.hash /display/frame.rgb565  -- whichever channel is
                                                  currently active
  /display/tap (POST {"x":.., "y":..})  -- gesture dispatch, see below
  /fleet/*, /photos/*                    -- the two channels directly,
                                             kept for a future board that's
                                             dedicated to just one of them

Gestures on /display/tap (2026-09-22):
  bottom-right corner (110x70px), either channel -> switch active channel
  fleet, elsewhere    -> existing tapmap hit-test (tile -> detail, tap
                          again -> back to grid)
  photos, left third  -> previous photo
  photos, right third -> next photo
  photos, middle third -> toggle pause/resume (freeze on the current photo)
Prev/next/pause reach photo_producer.py (which owns rotation state and its
own timer) via a tiny inbox/photos/control.json handshake -- this daemon
does not control the producer directly.

Producers own image production and just write files:
  inbox/fleet/grid.rgb565      + grid.json      (tapmap: [{x0,y0,x1,y1,host}, ...])
  inbox/fleet/detail/<host>.rgb565              (no sidecar needed)
  inbox/photos/current.rgb565                   (photo_producer picks/rotates)
  inbox/photos/control.json                     (this daemon writes, photo_producer reads)
This daemon only reads inbox/ and serves whatever's there -- it renders nothing.

Frame format: 800x480 RGB565, little-endian, 768000 bytes -- same as the spike.
Stdlib only (no Flask) so this can run standalone under launchd with no venv.
2026-09-22
"""
import hashlib
import json
import os
import random
import threading
import time
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import frame13_view

W, H = 800, 480
FRAME_BYTES = W * H * 2
BASE = os.path.dirname(os.path.abspath(__file__))
INBOX = os.path.join(BASE, "inbox")
PORT = int(os.environ.get("WALL_SERVER_PORT", "8099"))

# Tap on the detail view auto-returns to the fleet grid after this long with
# no further tap, so a device that never taps again doesn't get stuck showing
# one host forever.
DETAIL_TIMEOUT_S = 120


def _hash_bytes(b: bytes) -> str:
    return hashlib.sha1(b).hexdigest()[:16]


class Channel:
    """One independent frame slot. Thread-safe; polled by GET, mutated by
    either a producer's file drop (fleet/photos) or a tap (fleet only)."""

    def __init__(self, name):
        self.name = name
        self.lock = threading.Lock()
        self.data = b"\x00\x00" * (W * H // 2) + b"\xff\xff" * (W * H // 2)  # placeholder until first producer write
        self.hash = _hash_bytes(self.data)
        self.mtime = 0.0

    def set_bytes(self, data: bytes):
        if len(data) != FRAME_BYTES:
            return False
        h = _hash_bytes(data)
        with self.lock:
            if h != self.hash:
                self.data = data
                self.hash = h
        self.mtime = time.time()
        return True

    def get(self):
        with self.lock:
            return self.hash, self.data


fleet_chan = Channel("fleet")
photos_chan = Channel("photos")

# Fleet-only tap state: which image is "live" (grid vs a detail host), and
# the grid's tapmap so a tap coordinate can be resolved to a host.
_fleet_state_lock = threading.Lock()
_fleet_state = {"mode": "grid", "detail_host": None, "detail_since": 0.0, "tapmap": []}


def _fleet_grid_path():
    return os.path.join(INBOX, "fleet", "grid.rgb565")


def _fleet_detail_path(host):
    safe = "".join(c for c in host if c.isalnum() or c in "-_")
    return os.path.join(INBOX, "fleet", "detail", f"{safe}.rgb565")


def _load_fleet_grid():
    p = _fleet_grid_path()
    if not os.path.exists(p):
        return
    with open(p, "rb") as f:
        data = f.read()
    tapmap = []
    jpath = p[:-len(".rgb565")] + ".json"
    if os.path.exists(jpath):
        try:
            with open(jpath) as f:
                tapmap = json.load(f).get("tapmap", [])
        except (json.JSONDecodeError, OSError):
            tapmap = []
    with _fleet_state_lock:
        _fleet_state["tapmap"] = tapmap
    if _fleet_state["mode"] == "grid":
        fleet_chan.set_bytes(data)


def _load_fleet_detail(host):
    p = _fleet_detail_path(host)
    if not os.path.exists(p):
        return False
    with open(p, "rb") as f:
        return fleet_chan.set_bytes(f.read())


def _load_photo():
    p = os.path.join(INBOX, "photos", "current.rgb565")
    if os.path.exists(p):
        with open(p, "rb") as f:
            photos_chan.set_bytes(f.read())


def _hit_test(x, y, tapmap):
    for cell in tapmap:
        if cell["x0"] <= x < cell["x1"] and cell["y0"] <= y < cell["y1"]:
            return cell.get("host")
    return None


def handle_tap(x, y):
    """Fleet channel only. Grid + hit -> that host's detail. Anything else
    while in detail (a hit, a miss, or a timeout) -> back to the grid."""
    with _fleet_state_lock:
        mode = _fleet_state["mode"]
        tapmap = _fleet_state["tapmap"]

    if mode == "detail":
        with _fleet_state_lock:
            _fleet_state["mode"] = "grid"
            _fleet_state["detail_host"] = None
        _load_fleet_grid()
        return {"mode": "grid"}

    host = _hit_test(x, y, tapmap)
    if host and _load_fleet_detail(host):
        with _fleet_state_lock:
            _fleet_state["mode"] = "detail"
            _fleet_state["detail_host"] = host
            _fleet_state["detail_since"] = time.time()
        return {"mode": "detail", "host": host}
    return {"mode": "grid"}


# --- Unified /display: one endpoint a device always polls; this daemon
# decides which channel is "active" and what a tap zone means. ---
CORNER_W, CORNER_H = 110, 70  # bottom-right hit zone, both channels -- the channel-switch gesture

_display_lock = threading.Lock()
_display_state = {"channel": "fleet", "photos_paused": False}


def _in_corner(x, y):
    return x >= W - CORNER_W and y >= H - CORNER_H


def _active_channel_obj():
    with _display_lock:
        ch = _display_state["channel"]
    return fleet_chan if ch == "fleet" else photos_chan


def _write_photo_control(action):
    path = os.path.join(INBOX, "photos", "control.json")
    # A wall-clock-ms sequence number is enough here (single writer: this
    # daemon) to let photo_producer.py tell "already applied" from "new
    # command" without a shared counter file both processes would need to
    # read-modify-write.
    seq = int(time.time() * 1000)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump({"action": action, "seq": seq}, f)
    os.replace(tmp, path)


def handle_display_tap(x, y):
    with _display_lock:
        channel = _display_state["channel"]

    if _in_corner(x, y):
        new_channel = "photos" if channel == "fleet" else "fleet"
        with _display_lock:
            _display_state["channel"] = new_channel
        if new_channel == "fleet":
            # Land on the grid, not whatever detail screen was showing last
            # time this device was on the fleet channel.
            with _fleet_state_lock:
                _fleet_state["mode"] = "grid"
                _fleet_state["detail_host"] = None
            _load_fleet_grid()
        return {"channel": new_channel, "action": "switch"}

    if channel == "fleet":
        result = handle_tap(x, y)
        return {"channel": "fleet", **result}

    # photos: left third = prev, right third = next, middle = pause/resume.
    # (The corner is carved out above, so "right third" here never overlaps it.)
    if x < W / 3:
        _write_photo_control("prev")
        return {"channel": "photos", "action": "prev"}
    if x > 2 * W / 3:
        _write_photo_control("next")
        return {"channel": "photos", "action": "next"}
    with _display_lock:
        paused = _display_state["photos_paused"]
        _display_state["photos_paused"] = not paused
    _write_photo_control("resume" if paused else "pause")
    return {"channel": "photos", "action": "resume" if paused else "pause"}


def _watch_loop():
    """Polls inbox/ for producer writes. A real filesystem watch (watchdog
    lib) would be nicer, but this stays stdlib-only and 1s latency is fine --
    devices themselves only poll every 15s."""
    last_grid_mtime = last_photo_mtime = 0.0
    while True:
        try:
            gp = _fleet_grid_path()
            if os.path.exists(gp):
                m = os.path.getmtime(gp)
                if m != last_grid_mtime:
                    last_grid_mtime = m
                    _load_fleet_grid()
            pp = os.path.join(INBOX, "photos", "current.rgb565")
            if os.path.exists(pp):
                m = os.path.getmtime(pp)
                if m != last_photo_mtime:
                    last_photo_mtime = m
                    _load_photo()
            with _fleet_state_lock:
                stuck = (
                    _fleet_state["mode"] == "detail"
                    and time.time() - _fleet_state["detail_since"] > DETAIL_TIMEOUT_S
                )
            if stuck:
                with _fleet_state_lock:
                    _fleet_state["mode"] = "grid"
                    _fleet_state["detail_host"] = None
                _load_fleet_grid()
        except OSError as e:
            print(f"[wall_server] watch loop error: {e}", flush=True)
        time.sleep(1)


EPAPER_STALE_S = 45 * 60


def _epaper_frame():
    """TRMNL e-ink host sheet (epaper_hosts_render.py): 96000 bytes, 2 bpp.
    Read per request; the board only asks every few minutes."""
    try:
        # No frame if the data loop has stopped, so the board can say so.
        alive = os.path.getmtime(os.path.join(INBOX, "epaper", "alive"))
        if time.time() - alive > EPAPER_STALE_S:
            return None
        with open(os.path.join(INBOX, "epaper", "hosts.bin"), "rb") as f:
            data = f.read()
    except OSError:
        return None
    return data if len(data) == W * H // 4 else None


EPAPER_WAKE_HOUR = 8  # local time the e-ink board should next wake


def _seconds_to_wake(now=None):
    """The board has no clock, so it is told how long to sleep. A wake less
    than 2 h ahead is skipped: its timer drifts, and waking a little early must
    not cause a second wake minutes later."""
    now = now or time.time()
    t = time.localtime(now)
    for day in range(3):
        # mktime normalises the day overflow and applies that date's DST
        target = time.mktime((t.tm_year, t.tm_mon, t.tm_mday + day,
                              EPAPER_WAKE_HOUR, 0, 0, 0, 0, -1))
        if target - now >= 2 * 3600:
            return int(target - now)


def _record_board(headers, ip):
    """Battery reading the e-ink board sends with its request: latest in
    board.json (read by the FleetDev health monitor and nightly summary),
    history in battery.log."""
    try:
        mv, pct = int(headers["X-Battery-mV"]), int(headers["X-Battery-Pct"])
    except (KeyError, TypeError, ValueError):
        return
    d = os.path.join(INBOX, "epaper")
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    try:
        with open(os.path.join(d, "board.json.tmp"), "w") as f:
            json.dump({"time": now, "mv": mv, "percent": pct, "ip": ip}, f)
        os.replace(os.path.join(d, "board.json.tmp"), os.path.join(d, "board.json"))
        with open(os.path.join(d, "battery.log"), "a") as f:
            f.write(f"{now} {mv} {pct}\n")
    except OSError as e:
        print(f"[wall_server] battery record failed: {e}", flush=True)


# 13.3" colour photo frame (esp-firmware/spectra6_frame). frame13_sync.py fills
# FRAME13_DIR/frames; this picks which one the board gets.
FRAME13_DIR = os.path.expanduser("~/spectra6-frame")
FRAME13_PERIOD_S = 3600  # how often the picture changes
# no changes from the first hour up to the second (local time): asleep
FRAME13_QUIET_HOURS = (0, 8)
FRAME13_BYTES = 1200 * 1600 // 2
_frame13_lock = threading.Lock()


def _record_frame13_battery(mv):
    """The photo frame's battery reading, for frame13_battery.py."""
    if not mv.isdigit():
        return
    try:
        with open(os.path.join(FRAME13_DIR, "battery.log"), "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {mv}\n")
    except OSError as e:
        print(f"[wall_server] battery record failed: {e}", flush=True)


def _frame13_sleep_s(now=None):
    """Seconds the board sleeps. A change that would land in the quiet hours is
    put off until they end; a key press or RESET still works."""
    now = now or time.time()
    first, last = FRAME13_QUIET_HOURS
    if first <= time.localtime(now + FRAME13_PERIOD_S).tm_hour < last:
        t = time.localtime(now)
        for day in range(2):
            # mktime normalises the day overflow and applies that date's DST
            wake = time.mktime((t.tm_year, t.tm_mon, t.tm_mday + day, last, 0, 0, 0, 0, -1))
            if wake > now + FRAME13_PERIOD_S - 3600:
                return int(wake - now)
    return FRAME13_PERIOD_S


def _frame13_dir():
    """The library being shown: 0 is the OneDrive folder, 1 the Immich
    favorites (frame13_immich.py). kick.frame -lib writes the choice."""
    try:
        with open(os.path.join(FRAME13_DIR, "library")) as f:
            if f.read().strip() == "1":
                return os.path.join(FRAME13_DIR, "lib1")
    except OSError:
        pass
    return FRAME13_DIR


def _frame13(go, remote=False):
    """go: auto (timer: advance unless held), next, prev, hold (toggle), or
    anything else to look without moving. remote: from kick.frame, not the board,
    so the board's next timer or RESET shows that picture instead of moving on.
    Returns (frame bytes, held)."""
    with _frame13_lock:
        library = _frame13_dir()
        frames = os.path.join(library, "frames")
        state_file = os.path.join(library, "state.json")
        try:
            names = {n for n in os.listdir(frames) if n.endswith(".bin")}
        except OSError:
            return None, False
        try:
            with open(state_file) as f:
                state = json.load(f)
        except (OSError, ValueError):
            state = {"order": [], "current": None, "held": False}
        order, current = state["order"], state["current"]

        new = sorted(names - set(order))
        random.shuffle(new)
        # position of the current photo, or of whatever follows it if it's gone
        here = order.index(current) if current in order else 0
        here = sum(1 for n in order[:here] if n in names)
        order = [n for n in order if n in names]
        # newly added photos are shown next
        at = here + 1 if current in order else here
        order[at:at] = new
        if not order:
            return None, False
        here %= len(order)

        held = state["held"]
        if go == "hold":
            held = not held
        pinned = state.get("pinned", False)
        if current is not None:
            step = 1 if go == "next" or (go == "auto" and not held and not pinned) else -1 if go == "prev" else 0
            if step == 1 and current not in order:
                step = 0  # already standing on the following photo
            here = (here + step) % len(order)
        if go.startswith("to:") and go[3:] in order:  # the page's queue
            here = order.index(go[3:])
        current = order[here]
        if go in ("auto", "next", "prev") or go.startswith("to:"):
            pinned = remote and go != "auto"

        with open(state_file + ".tmp", "w") as f:
            json.dump({"order": order, "current": current, "held": held, "pinned": pinned}, f)
        os.replace(state_file + ".tmp", state_file)
        try:
            with open(os.path.join(frames, current), "rb") as f:
                data = f.read()
        except OSError:
            return None, held
    return (data if len(data) == FRAME13_BYTES else None), held


# Git panel (esp-firmware/trmnl_gitpanel). gitpanel.sh draws the frame and acts on
# the request files; this server never runs anything itself.
GIT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "inbox", "gitpanel")


def _git_frame():
    try:
        # No frame if the loop has stopped (a fleet pull can take a few minutes).
        if time.time() - os.path.getmtime(os.path.join(GIT_DIR, "alive")) > 1800:
            return None
        with open(os.path.join(GIT_DIR, "frame.bin"), "rb") as f:
            data = f.read()
    except OSError:
        return None
    return data if len(data) == 96000 else None


# --- Browser view of the two e-ink screens (read-only pictures + the git buttons) ---
VIEW_FILES = {"/view/hosts.png": ("epaper", "hosts.png"), "/view/git.png": ("gitpanel", "panel.png")}
VIEW_TEMPLATE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Fleet screens</title>
<style>body{font:15px -apple-system,sans-serif;background:#222;color:#eee;margin:12px}
.row{display:flex;flex-wrap:wrap;gap:16px;align-items:flex-start}.box{flex:1 1 560px;max-width:900px}
img{width:100%;image-rendering:pixelated;background:#fff;border:1px solid #666}
.age{margin:4px 0 8px}.stale{color:#ff6b6b;font-weight:bold}button{font-size:16px;padding:6px 14px;margin-right:8px}</style>
__BODY__
<script>
function ago(s){return s<90?Math.round(s)+' s':s<5400?Math.round(s/60)+' min':(s/3600).toFixed(1)+' h'}
async function refresh(){
  try{const j=await (await fetch('/view/status.json',{cache:'no-store'})).json();
  for(const [k,id,img] of [['hosts','ha','h'],['git','ga','g']]){
    const o=j[k];const e=document.getElementById(id);
    if(!e)continue;
    if(o.picture_age===null){e.textContent='no picture yet';e.className='age stale';continue}
    e.textContent='picture '+ago(o.picture_age)+' old'+(o.checked?' | last check '+o.checked:'')+(o.alive_age>1800?' | LOOP STOPPED '+ago(o.alive_age)+' ago':'');
    e.className='age'+(o.alive_age>1800?' stale':'');
    const el=document.getElementById(img),u='/view/'+k+'.png?v='+o.picture_mtime;
    if(!el.src.endsWith(u))el.src=u}
    document.getElementById('err').textContent=''
  }catch(e){document.getElementById('err').textContent='no contact with FleetDev'}}
async function send(w){const m=document.getElementById('msg');
  try{const r=await fetch('/git/'+w,{method:'POST'});m.textContent=r.ok?w+' requested, screen updates in a few minutes':'failed '+r.status}
  catch(e){m.textContent='no contact with FleetDev'}}
refresh();setInterval(refresh,30000)
</script>"""

_HOSTS_BOX = """<div class=box><div>Host sheet</div><img id=h><div class=age id=ha></div></div>"""
_GIT_BOX = """<div class=box><div>Git panel</div><img id=g><div class=age id=ga></div>
<button onclick="send('pull')">Pull the fleet</button><button onclick="send('check')">Check now</button>
<span id=msg></span></div>"""


def _view_page(title, *boxes):
    links = (("/", "Both"), ("/hosts", "Hosts"), ("/git", "Git"), ("/frame/", "Photo frame"))
    nav = " | ".join(f'<a href="{url}" style="color:#9cf">{name}</a>' for url, name in links)
    body = (f'<div style="margin-bottom:8px">{nav} <span id=err class=stale></span></div>\n'
            '<div class=row>\n' + "\n".join(boxes) + "</div>")
    return VIEW_TEMPLATE.replace("<title>Fleet screens", "<title>" + title).replace("__BODY__", body)


_BOTH = _view_page("Fleet screens", _HOSTS_BOX, _GIT_BOX)
_HOSTS = _view_page("Host sheet", _HOSTS_BOX)
_GIT = _view_page("Git panel", _GIT_BOX)
VIEW_PAGES = {"/": _BOTH, "/view": _BOTH, "/view/": _BOTH,
              "/hosts": _HOSTS, "/hosts/": _HOSTS, "/git": _GIT, "/git/": _GIT}


def _view_status():
    now = time.time()
    out = {}
    for key, (sub, pic) in (("hosts", ("epaper", "hosts.png")), ("git", ("gitpanel", "panel.png"))):
        d = os.path.join(INBOX, sub)
        info = {"picture_age": None, "picture_mtime": 0, "alive_age": 1e9, "checked": ""}
        try:
            m = os.path.getmtime(os.path.join(d, pic))
            info.update(picture_age=now - m, picture_mtime=int(m))
            info["alive_age"] = now - os.path.getmtime(os.path.join(d, "alive"))
        except OSError:
            pass
        if key == "git":
            try:
                with open(os.path.join(d, "checked")) as f:
                    info["checked"] = time.strftime("%d %b %H:%M", time.localtime(int(f.read().strip())))
            except (OSError, ValueError):
                pass
        out[key] = info
    return json.dumps(out).encode()


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="text/plain", headers=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        route = urlsplit(self.path).path
        if route in VIEW_PAGES:
            self._send(200, VIEW_PAGES[route].encode(), "text/html; charset=utf-8")
            return
        if route == "/view/status.json":
            self._send(200, _view_status(), "application/json", {"Cache-Control": "no-store"})
            return
        if route in VIEW_FILES:
            sub, pic = VIEW_FILES[route]
            try:
                with open(os.path.join(INBOX, sub, pic), "rb") as f:
                    self._send(200, f.read(), "image/png", {"Cache-Control": "no-store"})
            except OSError:
                self._send(404, b"no picture yet")
            return
        if route == "/frame/":
            self._send(200, frame13_view.PAGE.encode(), "text/html; charset=utf-8")
            return
        if route == "/frame/status.json":
            self._send(200, json.dumps(frame13_view.status(FRAME13_DIR)).encode(), "application/json",
                       {"Cache-Control": "no-store"})
            return
        if route == "/frame/queue.json":
            self._send(200, json.dumps(frame13_view.queue(FRAME13_DIR)).encode(), "application/json",
                       {"Cache-Control": "no-store"})
            return
        if route == "/frame/thumb":
            jpg = frame13_view.thumb(FRAME13_DIR, parse_qs(urlsplit(self.path).query).get("n", [""])[0])
            if jpg is None:
                self._send(404, b"no thumbnail")
            else:
                self._send(200, jpg, "image/jpeg", {"Cache-Control": "max-age=86400"})
            return
        if route == "/frame/full.jpg":
            jpg = frame13_view.full_colour(FRAME13_DIR)
            if jpg is None:
                self._send(404, b"no colour copy yet")
            else:
                self._send(200, jpg, "image/jpeg", {"Cache-Control": "no-store"})
            return
        if route == "/frame/picture.png":
            png = frame13_view.picture(FRAME13_DIR)
            if png is None:
                self._send(404, b"no picture yet")
            else:
                self._send(200, png, "image/png", {"Cache-Control": "no-store"})
            return
        if self.path.startswith("/frame13/"):
            url = urlsplit(self.path)
            # only frame.hash moves; frame.bin returns what the hash described
            query = parse_qs(url.query)
            go = query.get("go", [""])[0] if url.path == "/frame13/frame.hash" else ""
            data, held = _frame13(go, "remote" in query)
            if "mv" in query:  # only the board sends it
                _record_frame13_battery(query["mv"][0])
            if data is None:
                self._send(503, b"no frame")
            elif url.path == "/frame13/frame.hash":
                self._send(200, f"{zlib.crc32(data):08x}".encode(), "text/plain",
                           {"X-Sleep-Seconds": str(_frame13_sleep_s()), "X-Held": str(int(held))})
            elif url.path == "/frame13/frame.bin":
                self._send(200, data, "application/octet-stream")
            else:
                self._send(404, b"not found")
        elif self.path in ("/git/frame.hash", "/git/frame.bin"):
            data = _git_frame()
            if data is None:
                self._send(503, b"no frame")
            elif self.path == "/git/frame.hash":
                self._send(200, f"{zlib.crc32(data):08x}".encode())
            else:
                self._send(200, data, "application/octet-stream")
        elif self.path.startswith("/epaper/"):
            _record_board(self.headers, self.client_address[0])
            data = _epaper_frame()
            if data is None:
                self._send(503, b"no current frame")
            elif self.path == "/epaper/frame.hash":
                # CRC32 so the board can check the download against it.
                self._send(200, f"{zlib.crc32(data):08x}".encode(), "text/plain",
                           {"X-Sleep-Seconds": str(_seconds_to_wake())})
            elif self.path == "/epaper/frame.bin":
                self._send(200, data, "application/octet-stream")
            else:
                self._send(404, b"not found")
        elif self.path == "/fleet/frame.hash":
            h, _ = fleet_chan.get()
            self._send(200, h.encode())
        elif self.path == "/fleet/frame.rgb565":
            _, d = fleet_chan.get()
            self._send(200, d, "application/octet-stream")
        elif self.path == "/photos/frame.hash":
            h, _ = photos_chan.get()
            self._send(200, h.encode())
        elif self.path == "/photos/frame.rgb565":
            _, d = photos_chan.get()
            self._send(200, d, "application/octet-stream")
        elif self.path == "/display/frame.hash":
            h, _ = _active_channel_obj().get()
            self._send(200, h.encode())
        elif self.path == "/display/frame.rgb565":
            _, d = _active_channel_obj().get()
            self._send(200, d, "application/octet-stream")
        else:
            self._send(200, b"wall_server: /display/* /fleet/* /photos/*\n")

    def _read_tap_body(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length else b"{}"
        body = json.loads(raw)
        return int(body["x"]), int(body["y"])

    def do_POST(self):
        if self.path in ("/git/check", "/git/pull"):
            os.makedirs(GIT_DIR, exist_ok=True)
            open(os.path.join(GIT_DIR, "request_" + self.path[5:]), "w").close()
            self._send(200, b"ok")
            return
        if self.path.startswith("/frame/"):
            url = urlsplit(self.path)
            result = frame13_view.command(FRAME13_DIR, url.path[7:], lambda go: _frame13(go, remote=True),
                                          parse_qs(url.query).get("n", [""])[0])
            self._send(200, json.dumps(result).encode(), "application/json")
            return
        if self.path not in ("/fleet/tap", "/display/tap"):
            self._send(404, b"not found")
            return
        try:
            x, y = self._read_tap_body()
        except (json.JSONDecodeError, KeyError, ValueError):
            self._send(400, b'{"error":"expected {\\"x\\":int,\\"y\\":int}"}', "application/json")
            return
        result = handle_display_tap(x, y) if self.path == "/display/tap" else handle_tap(x, y)
        self._send(200, json.dumps(result).encode(), "application/json")

    def log_message(self, fmt, *args):
        if "GET /git/frame.hash" in fmt % args and " 200 " in fmt % args:
            return  # the panel asks every few seconds
        print(f"{time.strftime('%H:%M:%S')} {self.client_address[0]} {fmt % args}", flush=True)


if __name__ == "__main__":
    for sub in ("fleet", "fleet/detail", "photos"):
        os.makedirs(os.path.join(INBOX, sub), exist_ok=True)
    _load_fleet_grid()
    _load_photo()
    threading.Thread(target=_watch_loop, daemon=True).start()
    print(f"[wall_server] serving on 0.0.0.0:{PORT}, inbox={INBOX}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
