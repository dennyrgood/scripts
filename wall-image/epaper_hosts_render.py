#!/usr/bin/env python3
"""Draws the e-ink host sheet from the fleet spreadsheet (SHEET, the only file
to maintain) + inbox/epaper/ (written by epaper_hosts.sh). No networking.
`--list` prints "name address" for each host epaper_hosts.sh should fetch. Output: inbox/epaper/hosts.bin, 800x480,
2 bits per pixel, leftmost pixel in the high bits, 0=black .. 3=white; and
hosts.png as a preview. Rewritten every cycle, so "as of" is the data's age
(the board only fetches at 08:00 or on RESET)."""
import datetime as dt
import json
import os
import re
import sys
import zipfile
import xml.etree.ElementTree as ET

from PIL import Image, ImageDraw, ImageFont

BASE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(BASE, "inbox", "epaper")
W, H = 800, 480
ROW_MAX, ROW_MIN = 22, 19  # rows shrink to fit; below 19 px 15 pt text collides
TOP = 26                   # first table row
X = [6, 72, 260, 382, 508, 606, 704]
BLACK, LIGHT, WHITE = 0, 170, 255
LOW_FREE = 0.10
STALE_H = 24
FONTS = "/System/Library/Fonts/Supplemental/"
R = ImageFont.truetype(FONTS + "Arial.ttf", 15)
B = ImageFont.truetype(FONTS + "Arial Bold.ttf", 15)
S = ImageFont.truetype(FONTS + "Arial.ttf", 12)


SHEET = os.path.expanduser(
    "~/repos/fleet-configs/Fleet/Fleet - SSH Tailscale Fleet Configs Dir Naming.xlsx")
# Display choices, not host data:
HIDE = {"surfacegolaptopgc"}  # in the spreadsheet, not wanted on the panel
DISKS = {  # mounts to show where "first 3 of 20 GB or more" picks wrong
    "9046unix": ["/", "/mnt/archive00p", "/mnt/archive01p"],
    "fleetnas": ["/volume1", "/mnt/@usb/sde2"],
}
IGNORE_NEW = {"denniss-old-macbook-air", "ipad-mini-6th-gen-wifi", "iphone-15-pro-max"}


def sheet_rows():
    """First worksheet as {column letter: text} dicts (stdlib only)."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    with zipfile.ZipFile(SHEET) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            shared = ["".join(t.text or "" for t in si.iter(ns + "t"))
                      for si in ET.fromstring(z.read("xl/sharedStrings.xml"))]
        for row in ET.fromstring(z.read("xl/worksheets/sheet1.xml")).iter(ns + "row"):
            cells = {}
            for c in row:
                v = c.findtext(ns + "v")
                if c.get("t") == "s" and v is not None:
                    v = shared[int(v)]
                elif c.get("t") == "inlineStr":
                    v = "".join(t.text or "" for t in c.iter(ns + "t"))
                if v:
                    cells[re.sub(r"\d", "", c.get("r"))] = v.strip()
            yield cells


def short_lan(text):
    """"10.0.0.152\n/10.0.0.221" -> "10.0.0.152 (.221)"."""
    ips = [p for p in re.split(r"[\s/,]+", text) if p]
    if len(ips) < 2:
        return text.strip() or "-"
    return ips[0] + " (" + ", ".join("." + ip.rsplit(".", 1)[-1] for ip in ips[1:]) + ")"


def config():
    """Columns: A SSH host, B alias, C Tailscale IP, D local IP. GL-* and the
    access point go in the footer. Column G (Notes) is never shown, except that a
    note starting with "Ignore" (then a comma or the end, e.g. "Ignore, a tablet")
    keeps the row off the panel; it still counts as listed in the spreadsheet."""
    hosts, extras, ts_only, sheet_ips, ignored = [], [], [], set(), set()
    for c in list(sheet_rows())[1:]:
        if not c.get("A"):
            continue
        name = c["A"].split()[0]
        lan = c.get("D", "")
        sheet_ips.add(c.get("C", ""))  # any row with this IP counts as listed
        if re.match(r"ignore\b", c.get("G", ""), re.I):
            ignored.add(name)
            continue
        if name.startswith("GL-") or c["A"].startswith("TP Link"):
            label = name if name.startswith("GL-") else "AP"
            if c.get("C"):  # Tailscale address: its own line, in full
                ts_only.append(f"{label} {c['C']}")
            if not lan:
                continue
            extras.append(f"{label} .{lan.rsplit('.', 1)[-1]}")
            continue
        if name in HIDE:
            continue
        # "fleetnas \n(UGreen DXP6800pro)": the model, without the maker, goes after the name
        model = re.search(r"\(([^)]*)\)", c["A"])
        model = model.group(1).split()[-1] if model and model.group(1).split() else ""
        h = {"alias": c.get("B", "-"), "name": name, "lan": short_lan(lan),
             "label": f"{name} ({model})" if model else name,
             "lans": [p for p in re.split(r"[\s/,]+", lan) if p],
             "sheet_ts": c.get("C", ""), "static": not c.get("C")}
        if h["sheet_ts"] and not h["sheet_ts"].startswith("100."):
            h["fetch"] = h["sheet_ts"]  # no Tailscale: reached on its LAN IP
            h["ts"] = "(via wbu)" if name == "fleetnas" else "-"
        hosts.append(h)
    footer = "   ".join(extras) + ("   (192.168.178.x)" if extras else "")
    return {"hosts": hosts, "footer": footer, "ts_only": "   ".join(ts_only),
            "sheet_ips": sheet_ips, "ignored": ignored}


def load(path, default=None):
    try:
        with open(path, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write(path, data):
    with open(path + ".tmp", "wb") as f:
        f.write(data)
    os.replace(path + ".tmp", path)


def pick_disks(info, wanted):
    disks = {d["drive"]: d for d in info.get("disks", [])}
    if wanted:
        return [disks[n] for n in wanted if n in disks]
    mac = "/System/Volumes/Data" in disks
    return [d for n, d in disks.items()
            if d["total_gb"] >= 20
            and not n.startswith(("/boot", "/Volumes/Recovery", "/overlay"))
            and not (mac and n == "/")][:3]


def size_used(free, total):
    """Disk size and percent used, tab separated: each is right-aligned."""
    text = f"{total / 1024:.1f}T" if total >= 1000 else f"{total:.0f}G"
    return f"{text}\t{100 * (total - free) / total:.0f}%"


def age_hours(info):
    try:
        t = dt.datetime.fromisoformat(info["timestamp_utc"].replace("Z", "+00:00"))
        return (dt.datetime.now(dt.timezone.utc) - t).total_seconds() / 3600
    except (KeyError, ValueError, TypeError):
        return None


def main():
    cfg = config()
    ts = load(os.path.join(OUT, "ts.json"), {})
    nodes = [ts.get("Self") or {}, *(ts.get("Peer") or {}).values()]
    peers = {n["DNSName"].split(".")[0]: n for n in nodes if n.get("DNSName")}

    seen_path = os.path.join(OUT, "lan_seen.json")
    lan_seen = load(seen_path, {})  # last LAN address observed per host
    try:
        with open(os.path.join(OUT, "self_ip.txt")) as f:
            self_ip = f.read().strip()
    except OSError:
        self_ip = ""
    me = (ts.get("Self") or {}).get("DNSName", "").split(".")[0]
    diffs = []  # footer text for each address that disagrees with the sheet

    rows = []  # (alias, name, tailscale ip, lan ip, [(text, low)])
    for h in cfg["hosts"]:
        name = h["name"]
        peer = peers.get(name, {})
        # The spreadsheet's values are shown; a disagreement is inverted and the
        # observed address is named at the bottom.
        tsip, lan = h.get("ts") or h["sheet_ts"] or "-", h["lan"]
        live = (peer.get("TailscaleIPs") or [""])[0]
        ts_bad = bool(live and h["sheet_ts"].startswith("100.") and live != h["sheet_ts"])
        if not h["sheet_ts"] and live:
            tsip = live
        if ts_bad:
            diffs.append(f"{h['alias']} Tailscale is {live}")
        # Only home-subnet addresses can be observed from here.
        cur = self_ip if name == me else (peer.get("CurAddr") or "").rsplit(":", 1)[0]
        if cur.startswith("192.168.178."):
            lan_seen[name] = cur
        got = lan_seen.get(name)
        lan_bad = bool(got and got not in h["lans"])
        if lan_bad:
            diffs.append(f"{h['alias']} LAN seen as .{got.rsplit('.', 1)[-1]}")
        cells = []
        if not h.get("static"):
            info = load(os.path.join(OUT, "hosts", name + ".json"))
            if not info:
                cells = [("no data", False)]
            else:
                for d in pick_disks(info, DISKS.get(name)):
                    cells.append((size_used(d["free_gb"], d["total_gb"]),
                                  d["free_gb"] / d["total_gb"] < LOW_FREE))
                age = age_hours(info)
                if age is not None and age > STALE_H:
                    cells = cells[:2] + [(f"{age / 24:.0f}d old", True)]
        rows.append((h["alias"], h["label"], (tsip, ts_bad), (lan, lan_bad), cells))
    write(seen_path, json.dumps(lan_seen).encode())
    known = {h["name"] for h in cfg["hosts"]} | HIDE | IGNORE_NEW | cfg["ignored"]
    new = sorted(n for n in set(peers) - known
                 if (peers[n].get("TailscaleIPs") or [""])[0] not in cfg["sheet_ips"])

    write(os.path.join(OUT, "alive"), b"")  # wall_server: is the loop still running?
    notes = diffs + (["NEW, not in spreadsheet: " + ", ".join(new)] if new else [])
    # The table ends above whatever is printed at the bottom.
    bottom = H - 52 if notes else H - 34 if cfg["ts_only"] else H - 20
    row_h = max(ROW_MIN, min(ROW_MAX, (bottom - TOP) // max(len(rows), 1)))
    fits = (bottom - TOP) // row_h
    if len(rows) > fits:  # say so rather than drawing over the bottom lines
        hidden = len(rows) - fits + 1  # one more row makes room for the warning
        rows = rows[:fits - 1]
    else:
        hidden = 0
    img = Image.new("L", (W, H), WHITE)
    d = ImageDraw.Draw(img)
    d.fontmode = "1"  # no antialiasing: every pixel is one of the panel's shades
    d.rectangle((0, 0, W - 1, 23), fill=BLACK)
    for x, title in zip(X, ["Alias", "SSH host", "Tailscale IP", "LAN IP",
                            "Disk 1  used", "Disk 2  used", "Disk 3  used"]):
        d.text((x, 4), title, font=B, fill=WHITE)
    y = TOP
    for i, (alias, name, tsip, lan, cells) in enumerate(rows):
        if i % 2:
            d.rectangle((0, y, W - 1, y + row_h - 1), fill=LIGHT)
        fixed = [(alias, False), (name, False), tsip, lan]
        for n, (x, (text, bad)) in enumerate(zip(X, fixed + cells)):
            f = B if bad or n == 0 else R
            ink = WHITE if bad else BLACK
            size_s, tab, pct = text.partition("\t")
            if bad:
                right = x + (90 if tab else d.textlength(text, font=f) + 3)
                d.rectangle((x - 3, y + 1, right, y + row_h - 2), fill=BLACK)
            if tab:
                d.text((x + 45 - d.textlength(size_s, font=f), y + 2), size_s, font=f, fill=ink)
                d.text((x + 88 - d.textlength(pct, font=f), y + 2), pct, font=f, fill=ink)
            else:
                d.text((x, y + 2), text, font=f, fill=ink)
        y += row_h
    if hidden:
        warn = f"TABLE TOO LONG: {hidden} spreadsheet rows not shown"
        d.rectangle((0, y, W - 1, y + row_h - 2), fill=BLACK)
        d.text((6, y + 1), warn, font=B, fill=WHITE)
    d.text((6, H - 18), cfg["footer"], font=S, fill=BLACK)
    if cfg["ts_only"]:
        d.text((6, H - 34), cfg["ts_only"], font=S, fill=BLACK)
    if notes:
        d.text((6, H - 52), "   ".join(notes), font=B, fill=BLACK)
    stamp = "as of " + dt.datetime.now().strftime("%d %b %H:%M")  # 24-hour clock
    d.text((W - 10 - d.textlength(stamp, font=B), H - 20), stamp, font=B, fill=BLACK)

    px = img.tobytes()
    packed = bytes((px[i] // 85) << 6 | (px[i + 1] // 85) << 4 | (px[i + 2] // 85) << 2 | (px[i + 3] // 85)
                   for i in range(0, W * H, 4))
    img.save(os.path.join(OUT, "hosts.png"))
    write(os.path.join(OUT, "hosts.bin"), packed)
    print(f"[epaper] new frame, {len(rows)} rows, unlisted: {new or 'none'}, ip diffs: {diffs or 'none'}", flush=True)


if __name__ == "__main__":
    if "--list" in sys.argv:
        for h in config()["hosts"]:
            if not h["static"]:
                print(h["name"], h.get("fetch", h["name"]))
    else:
        os.makedirs(OUT, exist_ok=True)
        main()
