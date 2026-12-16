"""Browser page for the 13.3" photo frame: what is on it, and buttons.

Served by wall_server.py at /frame/. Stdlib only, because the server runs under
/usr/bin/python3 without Pillow. The picture is rebuilt from the six-colour
frame file the board downloads, so it is what the panel shows.
"""
import json
import os
import struct
import time
import zlib

import frame13_battery

# panel code -> (name, RGB brightened as convert.py's preview does, so paper looks white)
CODES = {0xF: (2, 2, 2), 0x0: (179, 182, 171), 0xB: (201, 184, 0),
         0x6: (117, 10, 0), 0xD: (0, 47, 107), 0x2: (33, 69, 40)}
ORDER = [0xF, 0x0, 0xB, 0x6, 0xD, 0x2]
PW, PH = 1200, 1600  # the panel as it scans; the picture is turned to landscape
LIBRARIES = ("OneDrive folder", "Immich favorites")
_cache = {}


def library_dir(root, n):
    return root if n == 0 else os.path.join(root, "lib1")


def active(root):
    try:
        with open(os.path.join(root, "library")) as f:
            return 1 if f.read().strip() == "1" else 0
    except OSError:
        return 0


def _state(root, n):
    try:
        with open(os.path.join(library_dir(root, n), "state.json")) as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def _count(root, n):
    try:
        return sum(1 for e in os.listdir(os.path.join(library_dir(root, n), "frames")) if e.endswith(".bin"))
    except OSError:
        return 0


def _label(name):
    """The photo's name for people: a library1 date, or a library0 file name."""
    name = name[:-4] if name.endswith(".bin") else name
    if name.endswith(".png") or name.endswith(".jpg"):
        name = name[:-4]
    return name[:10] + (" (two photos)" if "+" in name else "") if name[:4].isdigit() and "_" in name else name


def status(root):
    n = active(root)
    st = _state(root, n)
    out = {"library": n, "library_name": LIBRARIES[n], "count": _count(root, n),
           "counts": [_count(root, 0), _count(root, 1)],
           "current": None, "position": None, "held": False, "pinned": False, "picture_mtime": 0,
           "battery_pct": None, "battery_mv": None, "checkin_age": None}
    if st and st.get("current") in st.get("order", []):
        out.update(current=_label(st["current"]), position=st["order"].index(st["current"]) + 1,
                   held=bool(st.get("held")), pinned=bool(st.get("pinned")))
        try:
            out["picture_mtime"] = int(os.path.getmtime(
                os.path.join(library_dir(root, n), "frames", st["current"])))
        except OSError:
            pass
    rows = frame13_battery.readings_from(os.path.join(root, "battery.log"))
    if rows:
        mv, pct = frame13_battery.level([v for _, v in rows])
        out.update(battery_mv=mv, battery_pct=pct, checkin_age=int(time.time() - rows[-1][0]))
    return out


def _png(width, height, palette, rows):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))
    raw = b"".join(b"\0" + r for r in rows)
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 3, 0, 0, 0))
            + chunk(b"PLTE", bytes(c for code in ORDER for c in palette[code]))
            + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def picture(root):
    """PNG of the frame file now showing, or None."""
    n = active(root)
    st = _state(root, n)
    if not st or not st.get("current"):
        return None
    path = os.path.join(library_dir(root, n), "frames", st["current"])
    try:
        mtime = os.path.getmtime(path)
        if _cache.get("key") == (path, mtime):
            return _cache["png"]
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None
    if len(data) != PW * PH // 2:
        return None
    index = {code: i for i, code in enumerate(ORDER)}
    hi = bytes(index.get(v >> 4, 0) for v in range(256))
    lo = bytes(index.get(v & 15, 0) for v in range(256))
    pix = bytearray(PW * PH)
    pix[0::2] = data.translate(hi)
    pix[1::2] = data.translate(lo)
    # the panel is the landscape picture turned a quarter clockwise: undo that
    rows = [bytes(pix[(PW - 1 - y)::PW]) for y in range(PW)]
    png = _png(PH, PW, CODES, rows)
    _cache.update(key=(path, mtime), png=png)
    return png


def full_colour(root):
    """The picture before it was reduced to six colours (JPEG), or None."""
    n = active(root)
    st = _state(root, n)
    if not st or not st.get("current"):
        return None
    try:
        with open(os.path.join(library_dir(root, n), "color", st["current"] + ".jpg"), "rb") as f:
            return f.read()
    except OSError:
        return None


def queue(root):
    """The active library's queue, starting at the picture on screen."""
    st = _state(root, active(root))
    if not st or st.get("current") not in st.get("order", []):
        return []
    order, here = st["order"], st["order"].index(st["current"])
    return [{"name": order[(here + i) % len(order)], "label": _label(order[(here + i) % len(order)]), "ahead": i}
            for i in range(len(order))]


def thumb(root, name):
    """Small JPEG for one queue entry. Only names in the queue are served."""
    n = active(root)
    st = _state(root, n)
    if not st or name not in st.get("order", []):
        return None
    try:
        with open(os.path.join(library_dir(root, n), "thumb", name + ".jpg"), "rb") as f:
            return f.read()
    except OSError:
        return None


def command(root, action, move, arg=""):
    """Do what kick.frame does. move(go) is wall_server's _frame13(go, remote=True)."""
    if action in ("prev", "next", "hold"):
        move(action)
        return {"ok": True, "message": {
            "prev": "Previous picture lined up. Press RESET on the frame, or wait for its next check-in.",
            "next": "Next picture lined up. Press RESET on the frame, or wait for its next check-in.",
            "hold": "Hold toggled."}[action]}
    if action == "goto":
        st = _state(root, active(root))
        if not st or arg not in st.get("order", []):
            return {"ok": False, "message": "That picture is not in the queue."}
        move("to:" + arg)
        return {"ok": True, "message": "%s lined up. Press RESET on the frame, or wait for its next check-in." % _label(arg)}
    if action in ("lib0", "lib1"):
        n = int(action[-1])
        if not _count(root, n):
            return {"ok": False, "message": "Library%d has no pictures yet." % n}
        with open(os.path.join(root, "library"), "w") as f:
            f.write("%d\n" % n)
        return {"ok": True, "message": "Library%d (%s). Its next picture shows at the frame's next check-in, or after RESET." % (n, LIBRARIES[n])}
    return {"ok": False, "message": "unknown action"}


PAGE = """<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Photo frame</title>
<style>body{font:15px -apple-system,sans-serif;background:#222;color:#eee;margin:12px;max-width:1000px}
img{width:100%;background:#fff;border:1px solid #666}.line{margin:6px 0}.warn{color:#ff6b6b;font-weight:bold}
button{font-size:16px;padding:6px 14px;margin:4px 8px 4px 0}button.on{background:#4a7;color:#fff}
#q{display:grid;grid-template-columns:repeat(auto-fill,minmax(120px,1fr));gap:6px}
#q div{font-size:11px;color:#aaa;text-align:center}#q img{width:100%;border:2px solid #444;cursor:pointer}#q .cur img{border-color:#4a7}a{color:#9cf}</style>
<div class=line><a href="/">Fleet screens</a></div>
<img id=p alt="the frame">
<div class=line><button id=fc onclick="toggleFull()">Full colour</button> <span id=fcnote></span></div>
<div class=line id=info></div><div class=line id=bat></div>
<div class=line><button onclick="go('prev')">&#9664; Previous</button><button onclick="go('next')">Next &#9654;</button>
<button id=hold onclick="go('hold')">Hold</button></div>
<div class=line>Library: <button id=l0 onclick="go('lib0')">0 OneDrive</button><button id=l1 onclick="go('lib1')">1 Immich favorites</button></div>
<div class=line id=msg></div>
<div class=line>Queue, in the order it will show (tap one to line it up):</div>
<div id=q></div>
<script>
let full=false;
function toggleFull(){full=!full;document.getElementById('p').src='';refresh()}
function ago(s){return s<90?Math.round(s)+' s':s<5400?Math.round(s/60)+' min':(s/3600).toFixed(1)+' h'}
async function refresh(){
  try{const j=await (await fetch('/frame/status.json',{cache:'no-store'})).json();
  const lib='Library'+j.library+' ('+j.library_name+')';
  document.getElementById('info').textContent=j.current===null?lib+': nothing yet':
    (j.pinned?'Lined up, press RESET to show: ':'On screen: ')+j.current+' | '+lib+', '+j.position+' of '+j.count+(j.held?' | HELD':'');
  const b=document.getElementById('bat');
  b.textContent=j.battery_pct===null?'No battery reading yet':'Battery about '+j.battery_pct+'% ('+(j.battery_mv/1000).toFixed(2)+' V), last check-in '+ago(j.checkin_age)+' ago';
  b.className='line'+(j.battery_pct!==null&&(j.battery_pct<=15||j.checkin_age>13*3600)?' warn':'');
  document.getElementById('hold').textContent=j.held?'Resume':'Hold';
  document.getElementById('l0').className=j.library==0?'on':'';document.getElementById('l1').className=j.library==1?'on':'';
  const u=(full?'/frame/full.jpg?v=':'/frame/picture.png?v=')+j.library+'-'+j.picture_mtime+'-'+j.position;
  const el=document.getElementById('p');if(!el.src.endsWith(u))el.src=u;
  document.getElementById('fc').className=full?'on':'';
  document.getElementById('fcnote').textContent=full?'the original, not what the panel can show':'as the panel shows it';
  drawQueue();
  }catch(e){document.getElementById('msg').textContent='no contact with FleetDev'}}
let queueKey='';
async function drawQueue(){
  const j=await (await fetch('/frame/queue.json',{cache:'no-store'})).json();
  const key=j.map(e=>e.name).join('|');if(key===queueKey)return;queueKey=key;
  const q=document.getElementById('q');q.innerHTML='';
  for(const e of j){const d=document.createElement('div');if(!e.ahead)d.className='cur';
    const i=document.createElement('img');i.loading='lazy';i.src='/frame/thumb?n='+encodeURIComponent(e.name);
    i.onclick=()=>goto(e.name);d.appendChild(i);d.appendChild(document.createTextNode(e.ahead?'+'+e.ahead+' '+e.label:'now '+e.label));q.appendChild(d)}}
async function goto(n){const m=document.getElementById('msg');
  try{const r=await fetch('/frame/goto?n='+encodeURIComponent(n),{method:'POST'});m.textContent=(await r.json()).message;queueKey='';refresh()}
  catch(e){m.textContent='no contact with FleetDev'}}
async function go(a){const m=document.getElementById('msg');
  try{const r=await fetch('/frame/'+a,{method:'POST'});const j=await r.json();m.textContent=j.message;queueKey='';refresh()}
  catch(e){m.textContent='no contact with FleetDev'}}
refresh();setInterval(refresh,30000)
</script>"""
