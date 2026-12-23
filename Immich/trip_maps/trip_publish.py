#!/usr/bin/env python3
"""Turn finished trip pages into locked pages that hold no photos, plus a locked index, for the Immich address.

Each page is AES-GCM encrypted. The key sits in the description of one small picture in Immich
(trip-maps-key.png), so only a browser logged in as someone who can see that picture can open a page.
Thumbnails come from Immich. Do not delete that picture or edit its description.
Trashed photos are left out. Writes to Immich only to create the key picture; refuses to overwrite output.

    ../venv/bin/python trip_publish.py OUTDIR PAGE.html [...] [--replaced OLDID=NEWID ...]
"""
import base64, hashlib, html, io, json, os, re, secrets, sys, time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from PIL import Image, ImageDraw

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import photo_search as p

KEY_FILE, PREFIX = "trip-maps-key.png", "tripkey:"
# Everything is inside a function so it leaves no globals behind for the unlocked page to collide with.
SHELL = """<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Trip maps</title>
<body style="font:16px system-ui;margin:20px"><p id="msg">Opening ...</p><script>
(async()=>{const bytes=t=>Uint8Array.from(atob(t),c=>c.charCodeAt(0));
const say=h=>{document.getElementById("msg").innerHTML=h};
try{const r=await fetch("/api/assets/KEYID",{credentials:"same-origin",cache:"no-store"});
if(!r.ok)return say('<a href="/auth/login?continue='+encodeURIComponent(location.pathname)+'">Log in to the photo server</a>');
const d=(await r.json()).exifInfo.description;
const key=await crypto.subtle.importKey("raw",bytes(d.slice(8)),"AES-GCM",false,["decrypt"]);
const data=bytes("DATA");
const plain=await crypto.subtle.decrypt({name:"AES-GCM",iv:data.slice(0,12)},key,data.slice(12));
document.open();document.write(new TextDecoder().decode(plain));document.close();
}catch(e){say("This page could not be opened.")}})();
</script>"""


def trip_key():
    """(asset id, key bytes) of the key picture, creating it the first time."""
    for a in p.search("metadata", {"originalFileName": KEY_FILE}):
        d = (p.api("GET", f"/api/assets/{a['id']}").json().get("exifInfo") or {}).get("description") or ""
        if a["originalFileName"] == KEY_FILE and d.startswith(PREFIX):
            return a["id"], base64.b64decode(d[len(PREFIX):])
    img = Image.new("RGB", (640, 200), "white")
    ImageDraw.Draw(img).text((20, 90), "Trip maps key - do not delete or edit the description", fill="black")
    buf = io.BytesIO()
    img.save(buf, "PNG")
    when = "1970-01-01T12:00:00.000Z"
    up = p.api("POST", "/api/assets", data={"deviceAssetId": "trip-maps-key", "deviceId": "trip-publish",
               "fileCreatedAt": when, "fileModifiedAt": when},
               files={"assetData": (KEY_FILE, buf.getvalue(), "image/png")}).json()
    assert up["status"] == "created", up
    for _ in range(60):  # let Immich read the file first, or it would overwrite the description
        a = p.api("GET", f"/api/assets/{up['id']}").json()
        if (a.get("exifInfo") or {}).get("exifImageWidth") and a.get("thumbhash"):
            break
        time.sleep(2)
    time.sleep(3)
    key = secrets.token_bytes(32)
    # Immich 4 edits photos with PATCH, 2 and 3 with PUT.
    edit = "PATCH" if p.api("GET", "/api/server/version").json()["major"] >= 4 else "PUT"
    p.api(edit, f"/api/assets/{up['id']}", json={"description": PREFIX + base64.b64encode(key).decode()})
    return up["id"], key


def lock(doc, key_id, key):
    iv = secrets.token_bytes(12)
    data = base64.b64encode(iv + AESGCM(key).encrypt(iv, doc.encode(), None)).decode()
    return SHELL.replace("KEYID", key_id).replace("DATA", data)


def page_name(src, key):
    """A meaningless file name that stays the same on a rebuild."""
    stem = re.sub(r"_interactive_v\d+\.html$", "", os.path.basename(src))
    return hashlib.sha256(key + stem.encode()).hexdigest()[:16] + ".html"


OLD_SRC = 'im.src="data:image/jpeg;base64,"+D.thumbs[id];'
NEW_SRC = 'im.src="/api/assets/"+id+"/thumbnail?size=thumbnail&edited=true";'


def convert(src, replaced):
    with open(src) as f:
        s = f.read()
    m = re.search(r'(<script[^>]*id="d"[^>]*>)(.*?)(</script>)', s, re.S)
    d = json.loads(m[2])
    gone, state = 0, {}
    for g in d["groups"].values():
        items = []
        for item in g["items"]:
            i = replaced.get(item[0], item[0])
            if i not in state:
                state[i] = p.api("GET", f"/api/assets/{i}").json()["isTrashed"]
            if state[i]:
                gone += 1
            else:
                items.append([i] + item[1:])
        g["items"] = items
    d["thumbs"], d["immich"] = {}, ""
    s = s[:m.start(2)] + json.dumps(d).replace("</", "<\\/") + s[m.end(2):]
    assert s.count(OLD_SRC) == 1, f"{src}: unexpected page layout"
    s = s.replace(OLD_SRC, NEW_SRC).replace("<head>", '<head><meta name="robots" content="noindex">', 1)
    title = re.search(r"<title>(.*?)</title>", s, re.S)
    return s, (title[1] if title else os.path.basename(src)), d, gone


def main():
    args, replaced = sys.argv[1:], {}
    if "--replaced" in args:
        at = args.index("--replaced")
        args, replaced = args[:at], dict(x.split("=") for x in args[at + 1:])
    out, pages = args[0], args[1:]
    key_id, key = trip_key()
    trips = []
    for src in pages:
        name = page_name(src, key)
        s, title, d, gone = convert(src, replaced)
        with open(os.path.join(out, name), "x") as f:
            f.write(lock(s, key_id, key))
        trips.append((d["start"], d["end"], title, name))
        print(f"{name}: {len(s)} bytes, {gone} trashed photo entries left out")
    rows, year = "", ""
    for start, end, title, name in sorted(trips, reverse=True):
        y = re.search(r"\d{4}", title + " " + start)
        if y and y[0] != year:
            year = y[0]
            rows += f"<h2>{year}</h2>"
        rows += f'<p><a href="/trips/{name}">{title}</a> <small>{html.escape(start)} to {html.escape(end)}</small></p>'
    with open(os.path.join(out, "index.html"), "x") as f:
        f.write(lock('<!doctype html><meta charset="utf-8"><meta name="robots" content="noindex">'
                '<meta name="viewport" content="width=device-width,initial-scale=1"><title>Trip maps</title>'
                '<style>body{font:16px system-ui;margin:20px}small{color:#666}</style><h1>Trip maps</h1>'
                + rows, key_id, key))


if __name__ == "__main__":
    main()
