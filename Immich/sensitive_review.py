#!/usr/bin/env python3
"""Local review page for possibly sensitive photos (passports, cards, ...).

Read-only on Immich. Thumbnails are passed through from Immich on demand and never written to disk;
no OCR text is fetched. The only file written is the list of asset ids you tick, when you press Save.
Run:  venv/bin/python sensitive_review.py      (Ctrl-C to stop)
"""
import html, json, os, re, secrets, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import requests

BASE = "http://workbenchunix:2283"
PORT = 5077
OCR_TERMS = ["passport", "passeport", "paspoort", "reisepass", "identity card", "identiteitskaart",
             "driver license", "driving licence", "rijbewijs", "residence permit", "verblijfs",
             "social security", "medicare", "mastercard", "visa", "american express", "maestro",
             "IBAN", "account number", "routing number", "password", "date of birth"]
PICTURE_QUERIES = ["a passport", "a credit card", "a bank debit card", "a driver's license",
                   "a government identity card", "a bank statement", "a medical document",
                   "a screenshot showing a password"]
PICTURE_TOP = 100

S = requests.Session()
with open(os.path.expanduser("~/.config/immich/tools.key")) as f:
    S.headers["x-api-key"] = f.read().strip()


def search(kind, body, limit=None):
    out, page = [], 1
    while page:
        r = S.post(f"{BASE}/api/search/{kind}", json={**body, "page": int(page), "size": limit or 500}, timeout=120)
        r.raise_for_status()
        a = r.json()["assets"]
        out += a["items"]
        page = None if limit else a.get("nextPage")
    return out


def collect():
    found = {}

    def add(items, label, text):
        for a in items:
            e = found.setdefault(a["id"], {"id": a["id"], "date": a["localDateTime"][:10],
                                           "file": a["originalFileName"], "text": [], "pic": []})
            if label not in e[text]:
                e[text].append(label)

    for vis in ("timeline", "archive"):
        for t in OCR_TERMS:
            add(search("metadata", {"ocr": t, "visibility": vis}), t, "text")
        for q in PICTURE_QUERIES:
            add(search("smart", {"query": q, "visibility": vis}, PICTURE_TOP), q, "pic")
    for e in found.values():
        r = S.get(f"{BASE}/api/albums", params={"assetId": e["id"]}, timeout=60)
        r.raise_for_status()
        e["albums"] = [a["albumName"] for a in r.json()]
    return found


def card(e):
    why = []
    if e["text"]:
        why.append("text: " + ", ".join(e["text"]))
    if e["pic"]:
        why.append("looks like: " + ", ".join(e["pic"]))
    albums = f'<div class="al">in: {html.escape(", ".join(e["albums"]))}</div>' if e["albums"] else ""
    return (f'<div class="c"><a href="{BASE}/photos/{e["id"]}" target="_blank">'
            f'<img loading="lazy" src="t/{e["id"]}"></a>'
            f'<label><input type="checkbox" value="{e["id"]}"> sensitive</label>'
            f'<div>{e["date"]} {html.escape(e["file"])}</div><div class="w">{html.escape("; ".join(why))}</div>{albums}</div>')


def page(found):
    groups = [("Text and picture both match", lambda e: e["text"] and e["pic"]),
              ("Text match only", lambda e: e["text"] and not e["pic"]),
              ("Picture match only (weakest)", lambda e: e["pic"] and not e["text"])]
    body = ""
    for title, want in groups:
        rows = sorted((e for e in found.values() if want(e)), key=lambda e: (-len(e["text"]) - len(e["pic"]), e["date"]))
        body += f'<h2>{title} ({len(rows)})</h2><div class="g">{"".join(map(card, rows))}</div>'
    return """<!doctype html><meta charset="utf-8"><title>Sensitive photo review</title><style>
body{font:13px system-ui;margin:0 16px 40px}header{position:sticky;top:0;background:#fff;padding:10px 0;border-bottom:1px solid #ccc}
.g{display:flex;flex-wrap:wrap;gap:10px}.c{width:260px;border:2px solid #ddd;border-radius:6px;padding:6px;overflow-wrap:anywhere}
.c:has(input:checked){border-color:#c00;background:#fee}img{width:100%;height:200px;object-fit:contain;background:#eee}
.w{color:#666}.al{color:#a50}label{display:block;font-weight:600;padding:4px 0}</style>
<header><b id="n">0</b> ticked <button id="save">Save list</button> <span id="msg"></span>
&nbsp; Click a picture to open it in Immich. Nothing in Immich changes.</header>""" + body + """<script>
const K='sensitive-ticks',boxes=[...document.querySelectorAll('input')];
const ticked=()=>boxes.filter(b=>b.checked).map(b=>b.value);
const was=new Set(JSON.parse(localStorage.getItem(K)||'[]'));boxes.forEach(b=>b.checked=was.has(b.value));
const count=()=>n.textContent=ticked().length;count();
document.addEventListener('change',()=>{localStorage.setItem(K,JSON.stringify(ticked()));count()});
save.onclick=async()=>{const r=await fetch('save',{method:'POST',body:JSON.stringify(ticked())});msg.textContent=await r.text()};
</script>"""


def main():
    print("searching Immich ...", flush=True)
    found = collect()
    doc = page(found).encode()
    token = secrets.token_urlsafe(16)
    hosts = {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, data=b"", ctype="text/plain; charset=utf-8"):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def rest(self):
            prefix = f"/{token}/"
            if self.headers.get("Host") in hosts and self.path.startswith(prefix):
                return self.path[len(prefix):]
            return None

        def do_GET(self):
            p = self.rest()
            if p == "":
                return self.send(200, doc, "text/html; charset=utf-8")
            if p and p.startswith("t/") and p[2:] in found:
                r = S.get(f"{BASE}/api/assets/{p[2:]}/thumbnail", params={"size": "preview", "edited": "true"}, timeout=60)
                return self.send(r.status_code, r.content, r.headers.get("Content-Type", "image/jpeg"))
            self.send(404)

        def do_POST(self):
            if self.rest() != "save":
                return self.send(404)
            ids = [i for i in json.loads(self.rfile.read(int(self.headers["Content-Length"]))) if i in found]
            path = os.path.expanduser(f"~/Downloads/sensitive_ids_{time.strftime('%Y%m%d-%H%M%S')}.json")
            with open(path, "x") as f:
                json.dump(ids, f)
            self.send(200, f"saved {len(ids)} ids to {path}".encode())

    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    url = f"http://127.0.0.1:{PORT}/{token}/"
    both = sum(1 for e in found.values() if e["text"] and e["pic"])
    text = sum(1 for e in found.values() if e["text"] and not e["pic"])
    print(f"{len(found)} candidates: both={both} text-only={text} picture-only={len(found) - both - text}")
    print(url, flush=True)
    webbrowser.open(url)
    srv.serve_forever()


if __name__ == "__main__":
    main()
