#!/usr/bin/env python3
"""Photo search page for Immich: several text-in-photo and picture searches at once.

Read-only on Immich and writes nothing on this machine. Ticked photo ids stay in the browser and can be
downloaded from there. There is NO login: it listens only on 127.0.0.1 and this Mac's Tailscale address.
Run:  venv/bin/python photo_search.py
"""
import html, ipaddress, json, os, re, socket, subprocess, threading, time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

BASE = "http://workbenchunix:2283"
PORT = 5045
NAMES = ["fd.ldmathes.cc", "fd", "fleetdev", "localhost", "127.0.0.1"]

SAMPLE = {
    "text": ["passport", "passeport", "paspoort", "reisepass", "identity card", "identiteitskaart",
             "driver license", "driving licence", "rijbewijs", "residence permit", "verblijfs",
             "social security", "medicare", "mastercard", "visa", "american express", "maestro",
             "IBAN", "account number", "routing number", "password", "date of birth"],
    "pic": ["a passport | 300", "a credit card | 300", "a bank debit card", "a driver's license",
            "a government identity card | 300", "a bank statement", "a medical document",
            "a screenshot showing a password"],
}

# Second sweep: medical, financial, legal and personal.
SAMPLE2 = {
    "text": ["diagnosis", "patient", "prescription", "pharmacy", "hospital", "invoice", "statement", "balance",
             "salary", "tax", "insurance", "policy number", "signature", "contract", "attorney", "confidential",
             "username", "PIN", "recovery", "geboortedatum", "burgerservicenummer", "rekening", "belasting",
             "verzekering", "recept"],
    "pic": ["a doctor's letter or lab results", "a prescription medicine label", "an x-ray or medical scan",
            "a tax form", "a bill or invoice", "a signed legal contract", "a handwritten list of passwords",
            "a cheque", "a birth certificate or marriage certificate", "a computer screen showing account details",
            "a nude person", "a photo of an injury or wound"],
}

with open(os.path.expanduser("~/.config/immich/tools.key")) as f:
    KEY = f.read().strip()
local = threading.local()


def api(method, path, **kw):
    if not hasattr(local, "s"):
        local.s = requests.Session()
        local.s.headers["x-api-key"] = KEY
    r = local.s.request(method, BASE + path, timeout=120, **kw)
    r.raise_for_status()
    return r


def search(kind, body, top=None, batch=1):
    """Every match; or, with top, just the batch-th block of `top` results."""
    out, page = [], batch if top else 1
    while page:
        a = api("POST", f"/api/search/{kind}", json={**body, "page": int(page), "size": top or 500}).json()["assets"]
        out += a["items"]
        page = None if top else a.get("nextPage")
    return out


def line_top(line, default):
    """"a credit card | 300" -> ("a credit card", 300)."""
    term, _, n = line.partition("|")
    return term.strip(), min(max(int(n), 1), 1000) if n.strip().isdigit() else default


def run_search(q):
    extra = {}
    if q["from"]:
        extra["takenAfter"] = q["from"] + "T00:00:00.000Z"
    if q["to"]:
        extra["takenBefore"] = q["to"] + "T23:59:59.999Z"
    jobs = []
    for vis in ["timeline"] + (["archive"] if q["archive"] else []):
        jobs += [("metadata", "text", t, {"ocr": t, "visibility": vis, **extra}, None) for t in q["text"]]
        jobs += [("smart", "pic", t, {"query": t, "visibility": vis, **extra}, n)
                 for t, n in (line_top(x, q["top"]) for x in q["pic"])]
    found = {}
    with ThreadPoolExecutor(4) as pool:
        for (_, how, term, _, _), items in zip(jobs, pool.map(lambda j: search(j[0], j[3], j[4], q["batch"]), jobs)):
            for a in items:
                e = found.setdefault(a["id"], {"id": a["id"], "date": a["localDateTime"][:10],
                                               "file": a["originalFileName"], "text": [], "pic": []})
                if term not in e[how]:
                    e[how].append(term)

        if q["batch"] > 1:  # show only what no earlier batch had (word matches are all in batch 1)
            earlier = [(j, b) for j in jobs if j[1] == "pic" for b in range(1, q["batch"])]
            seen = {a["id"] for items in pool.map(lambda x: search("smart", x[0][3], x[0][4], x[1]), earlier)
                    for a in items}
            found = {k: e for k, e in found.items() if not e["text"] and k not in seen}

        def albums(e):
            e["albums"] = [a["albumName"] for a in api("GET", "/api/albums", params={"assetId": e["id"]}).json()]

        list(pool.map(albums, found.values()))
    return found


def card(e):
    why = []
    if e["text"]:
        why.append("text: " + ", ".join(e["text"]))
    if e["pic"]:
        why.append("looks like: " + ", ".join(e["pic"]))
    al = f'<div class="al">in: {html.escape(", ".join(e["albums"]))}</div>' if e["albums"] else ""
    return (f'<div class="c"><a href="{BASE}/photos/{e["id"]}" target="_blank">'
            f'<img loading="lazy" src="/t/{e["id"]}"></a>'
            f'<label><input type="checkbox" value="{e["id"]}"> sensitive</label>'
            f'<div>{e["date"]} {html.escape(e["file"])}</div>'
            f'<div class="w">{html.escape("; ".join(why))}</div>{al}</div>')


def results(found):
    groups = [("Text and picture both match", lambda e: e["text"] and e["pic"]),
              ("Text match only", lambda e: e["text"] and not e["pic"]),
              ("Picture match only", lambda e: e["pic"] and not e["text"])]
    out = f"<p><b>{len(found)}</b> photos</p>"
    for title, want in groups:
        rows = sorted((e for e in found.values() if want(e)),
                      key=lambda e: (-len(e["text"]) - len(e["pic"]), e["date"]))
        if rows:
            out += (f'<section><h2>{title} ({len(rows)}) <label><input type="checkbox" class="all"> tick all</label></h2>'
                    f'<div class="g">{"".join(map(card, rows))}</div></section>')
    return out


def page(q, body=""):
    lines = lambda key: html.escape("\n".join(q[key]))
    return ("""<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Photo search</title><link rel="icon" type="image/svg+xml" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Crect width='32' height='32' rx='7' fill='%230b63c5'/%3E%3Ccircle cx='14' cy='14' r='7' fill='none' stroke='%23fff' stroke-width='3.5'/%3E%3Cpath d='M19.5 19.5L26 26' stroke='%23fff' stroke-width='4.5' stroke-linecap='round'/%3E%3C/svg%3E"><style>
body{font:13px system-ui;margin:0 16px 70px}textarea{width:100%;height:180px}
.f{display:flex;flex-wrap:wrap;gap:16px}.f>div{flex:1;min-width:250px}small{color:#666}
.g{display:flex;flex-wrap:wrap;gap:10px}.c{width:260px;border:2px solid #ddd;border-radius:6px;padding:6px;overflow-wrap:anywhere}
.c:has(input:checked){border-color:#c00;background:#fee}img{width:100%;height:200px;object-fit:contain;background:#eee}
.w{color:#666}.al{color:#a50}h2 label{font-size:13px;font-weight:400;margin-left:12px}.c label{display:block;font-weight:600;padding:4px 0}
footer{position:fixed;bottom:0;left:0;right:0;background:#fff;border-top:1px solid #ccc;padding:10px 16px}</style>
<h1>Photo search</h1><form action="/search">
<div class="f"><div><b>Words in the photo</b> <small>one per line, every match is returned</small>
<textarea name="text">""" + lines("text") + """</textarea></div>
<div><b>Picture descriptions</b> <small>one per line, closest matches first; add | 300 to give a line its own number</small>
<textarea name="pic">""" + lines("pic") + f"""</textarea></div></div>
<p>Picture matches per line, per batch <input type="number" name="top" min="1" max="1000" value="{q['top']}">
&nbsp; From <input type="date" name="from" value="{q['from']}"> to <input type="date" name="to" value="{q['to']}">
&nbsp; <label><input type="checkbox" name="archive" {'checked' if q['archive'] else ''}> include archived</label>
&nbsp; <button>Search</button> Load: <a href="/">ID and cards</a> | <a href="/?sample=2">medical, financial, legal</a> <span id="wait"></span></p></form>
""" + body + """<footer><b id="n">0</b> ticked (kept across searches)
<button id="save">Download list</button> <button id="clear">Clear all ticks</button></footer><script>
const K='photo-search-ticks',ticks=new Set(JSON.parse(localStorage.getItem(K)||'[]'));
localStorage.removeItem('photo-search-kept');
const boxes=[...document.querySelectorAll('.c input')],alls=[...document.querySelectorAll('.all')];
const inSection=a=>[...a.closest('section').querySelectorAll('.c input')];
const show=()=>{localStorage.setItem(K,JSON.stringify([...ticks]));n.textContent=ticks.size;
alls.forEach(a=>a.checked=inSection(a).every(b=>b.checked))};
const set=(b,on)=>{b.checked=on;on?ticks.add(b.value):ticks.delete(b.value)};
boxes.forEach(b=>{b.checked=ticks.has(b.value);b.onchange=()=>{set(b,b.checked);show()}});
alls.forEach(a=>a.onchange=()=>{const on=a.checked;inSection(a).forEach(b=>set(b,on));show()});show();
document.querySelector('form').onsubmit=()=>{wait.textContent='searching, this can take a minute ...'};
clear.onclick=()=>{if(confirm('Clear all '+ticks.size+' ticks?')){ticks.clear();boxes.forEach(b=>b.checked=false);show()}};
save.onclick=()=>{const a=document.createElement('a');
a.href=URL.createObjectURL(new Blob([JSON.stringify([...ticks])],{type:'application/json'}));
a.download='photo_ids_'+new Date().toISOString().slice(0,19).replace(/[:T]/g,'-')+'.json';a.click()};
</script>""")


def parse(query):
    p = parse_qs(query)
    one = lambda k: p.get(k, [""])[0]
    terms = lambda k: [t.strip() for t in one(k).splitlines() if t.strip()][:60]
    date = lambda k: one(k) if re.fullmatch(r"\d{4}-\d\d-\d\d", one(k)) else ""
    top = int(one("top")) if one("top").isdigit() else 100
    return {"text": terms("text"), "pic": terms("pic"), "top": min(max(top, 1), 1000),
            "from": date("from"), "to": date("to"), "archive": "archive" in p,
            "batch": int(one("batch")) if one("batch").isdigit() and int(one("batch")) > 0 else 1}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, data=b"", ctype="text/html; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        # Refuse other host names, so a web page cannot reach this through DNS rebinding.
        host = (self.headers.get("Host") or "").rsplit(":", 1)[0].lower()
        if host not in NAMES and host != self.server.server_address[0]:
            return self.send(403)
        url = urlsplit(self.path)
        try:
            if url.path == "/":
                q = {**(SAMPLE2 if parse_qs(url.query).get("sample") == ["2"] else SAMPLE), "top": 100, "from": "", "to": "", "archive": True, "batch": 1}
                return self.send(200, page(q).encode())
            if url.path == "/search":
                q = parse(url.query)
                found = run_search(q)
                body = results(found)
                if q["pic"]:
                    nxt = urlencode({**parse_qs(url.query), "batch": q["batch"] + 1}, doseq=True)
                    body = (f"<p>Batch {q['batch']}" + (": only photos not in an earlier batch." if q["batch"] > 1 else "") + "</p>" + body +
                            f'<p><a href="/search?{html.escape(nxt)}"><b>Next batch &rarr;</b></a></p>')
                return self.send(200, page(q, body).encode())
            m = re.fullmatch(r"/t/([0-9a-f-]{36})", url.path)
            if m:
                r = api("GET", f"/api/assets/{m[1]}/thumbnail", params={"size": "preview", "edited": "true"})
                return self.send(200, r.content, r.headers.get("Content-Type", "image/jpeg"))
        except requests.RequestException as e:
            return self.send(502, f"Immich request failed: {html.escape(type(e).__name__)}".encode())
        self.send(404)


def tailscale_ip():
    # Read the interfaces: the Tailscale app's command line fails when started by launchd.
    out = subprocess.run(["/sbin/ifconfig"], capture_output=True, text=True, timeout=10).stdout
    for addr in re.findall(r"inet (\d+\.\d+\.\d+\.\d+)", out):
        if ipaddress.ip_address(addr) in ipaddress.ip_network("100.64.0.0/10"):
            return addr
    return None


def main():
    ip = None
    while not ip:  # at login Tailscale may not be up yet
        ip = tailscale_ip()
        if not ip:
            time.sleep(10)
    NAMES.append(socket.gethostname().lower())
    for addr in ("127.0.0.1", ip):
        srv = ThreadingHTTPServer((addr, PORT), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f"listening on http://{addr}:{PORT}/", flush=True)
    threading.Event().wait()


if __name__ == "__main__":
    main()
