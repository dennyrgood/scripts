#!/Users/dennishmathes/repos/scripts/Immich/venv/bin/python
"""Immich tagger viewer.

Our own window onto Immich: the photo, plus a description box. By default it SAVES: the draft is
written to Immich (PUT /assets/{id}, description only) when you leave a photo, and
only if it changed. With --no-save it is READ-ONLY (GET requests only; drafts live
in memory). On exit, any drafts that differ from what Immich holds are printed.

Run:  venv/bin/python immich_viewer.py [--start YYYY-MM-DD | --newest] [--no-save] [--albums] [--next-newer]
      With no --start it reopens on the last photo shown (remembered per machine in
      ~/.local/share/immich-tagger/position.json); the first time, or with --newest, the newest photo.
      venv/bin/python immich_viewer.py --selftest [--start YYYY-MM-DD]   (no window)

Typing: every key types normally (digits, punctuation, everything).
  Names: type the start of one (people.json); a suggestion shows under the box.
         Tab accepts it and stays; Return accepts it AND goes to the next photo.
         (With no suggestion showing, Return just goes to the next photo.)
  Shift+Return = previous photo.  Arrow keys move the cursor.
  Esc = undo the last save: restores that photo's old description and goes back to it.
  The on-screen buttons add a name too, and < / > move between photos.
"Next photo" is the older one by default; --next-newer flips it.
"""
import argparse
import io
import json
import os
import re
import subprocess
import sys
import threading
import webbrowser
from datetime import datetime

import requests

BASE = "http://workbenchunix:2283/api"
KEY_FILE = os.path.expanduser("~/.config/immich/tools.key")
HERE = os.path.dirname(os.path.abspath(__file__))
SAVE_LOG = os.path.expanduser("~/.local/share/immich-tagger/save-log.jsonl")  # one JSON line per saved description
POS_FILE = os.path.expanduser("~/.local/share/immich-tagger/position.json")  # last photo shown, for resuming
IMG_W, IMG_H = 860, 460

with open(KEY_FILE) as f:
    S = requests.Session()
    S.headers["x-api-key"] = f.read().strip()


def get(path, **params):
    r = S.get(BASE + path, params=params or None, timeout=30)
    r.raise_for_status()
    return r


_EDIT_METHOD = None


def edit_method():
    """HTTP method that edits an asset: PATCH on Immich 4+, PUT on 2 and 3. Read from the server once;
    if it cannot be read, stop rather than guess (a wrong method would fail every save)."""
    global _EDIT_METHOD
    if _EDIT_METHOD is None:
        try:
            major = int(get("/server/version").json()["major"])
        except Exception as e:
            sys.exit(f"cannot read the Immich server version ({e}); refusing to save without knowing PUT or PATCH")
        _EDIT_METHOD = "PATCH" if major >= 4 else "PUT"
    return _EDIT_METHOD


def put_description(asset_id, text):
    """The ONLY write in this program (skipped with --no-save): set one asset's description."""
    r = S.request(edit_method(), f"{BASE}/assets/{asset_id}", json={"description": text}, timeout=30)
    r.raise_for_status()


SHARED_HOST = "workbenchunix"   # the one shared copy of the position lives here, so every machine resumes in the same place
SHARED_POS = ".local/share/immich-tagger/position.json"   # relative to the remote home
_SSH = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=3", SHARED_HOST]


def _valid(p):
    return p if isinstance(p, dict) and p.get("id") and p.get("at") else None


def load_position():
    """Where the last session stopped: {"id", "at"} or None. The shared copy on wbu wins;
    if wbu cannot be reached, this machine's own file is used."""
    try:
        r = subprocess.run(_SSH + ["cat", SHARED_POS], capture_output=True, text=True, timeout=6)
        if r.returncode == 0:
            p = _valid(json.loads(r.stdout))
            if p:
                return p
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    try:
        with open(POS_FILE, encoding="utf-8") as f:
            return _valid(json.load(f))
    except (OSError, ValueError):
        return None


_push = {"latest": None, "running": False, "lock": threading.Lock()}


def _push_worker():
    while True:
        with _push["lock"]:
            data = _push["latest"]
            _push["latest"] = None
            if data is None:
                _push["running"] = False
                return
        try:
            subprocess.run(_SSH + [f"mkdir -p $(dirname {SHARED_POS}) && cat > {SHARED_POS}.tmp && mv {SHARED_POS}.tmp {SHARED_POS}"],
                           input=data, text=True, capture_output=True, timeout=8)
        except (OSError, subprocess.SubprocessError):
            pass   # wbu unreachable: the local file still has it


def _push_shared(data):
    """Send the newest position to wbu in the background (older ones are dropped, never reordered)."""
    with _push["lock"]:
        _push["latest"] = data
        if _push["running"]:
            return
        _push["running"] = True
    threading.Thread(target=_push_worker).start()   # non-daemon: a final push finishes before exit


def save_position(asset_id, at):
    try:
        os.makedirs(os.path.dirname(POS_FILE), exist_ok=True)
        with open(POS_FILE, "w", encoding="utf-8") as f:
            json.dump({"id": asset_id, "at": at}, f)
    except OSError as e:
        print(f"[position] could not write {POS_FILE}: {e}")
    _push_shared(json.dumps({"id": asset_id, "at": at}))


def log_save(asset_id, filename, old, new, undo=False):
    """Append one line to the save log: Immich keeps no description history, so this is the undo trail."""
    try:
        os.makedirs(os.path.dirname(SAVE_LOG), exist_ok=True)
        with open(SAVE_LOG, "a", encoding="utf-8") as f:
            entry = {"at": datetime.now().isoformat(timespec="seconds"), "id": asset_id, "file": filename,
                     "old": old, "new": new}
            if undo:
                entry["undo"] = True
            f.write(json.dumps(entry) + "\n")
    except OSError as e:
        print(f"[save-log] could not write {SAVE_LOG}: {e}")


def description(asset):
    return ((asset.get("exifInfo") or {}).get("description") or asset.get("description") or "").strip()


def load_people():
    """(names in priority order, labels, special_cases) from people.json."""
    with open(os.path.join(HERE, "people.json"), encoding="utf-8") as f:
        d = json.load(f)
    return d["names"], d.get("labels", {}), d.get("special_cases", {})


class Timeline:
    """Date-ordered walk through the library using GET /timeline/buckets (month buckets, newest first)."""

    def __init__(self):
        self.buckets = [b["timeBucket"] for b in get("/timeline/buckets").json()]
        self.cache = {}
        self.bi = self.i = 0

    def rows(self, bi):
        key = self.buckets[bi]
        if key not in self.cache:
            d = get("/timeline/bucket", timeBucket=key).json()
            rows = [(t, i) for i, t, gone in zip(d["id"], d["fileCreatedAt"], d["isTrashed"]) if not gone]
            rows.sort(reverse=True)  # newest first within the month
            self.cache[key] = rows
        return self.cache[key]

    def current(self):
        t, i = self.rows(self.bi)[self.i]
        return i, t

    def where(self):
        return f"{self.buckets[self.bi][:7]}  #{self.i + 1}/{len(self.rows(self.bi))}"

    def locate(self, date, aid):
        """Jump to a known photo (date = its timeline date, aid = its id); falls back to that date."""
        for bi, k in enumerate(self.buckets):
            if k[:7] == date[:7]:
                for j, (_, i) in enumerate(self.rows(bi)):
                    if i == aid:
                        self.bi, self.i = bi, j
                        return True
        self.start_at(date[:10])
        return False

    def start_at(self, date):
        """Newest photo ON `date` (YYYY-MM-DD), so stepping older walks that whole day. If nothing was taken that
        day: the oldest photo after it. The newest photo of the library if date is None or too new."""
        self.bi = self.i = 0
        if not date:
            return
        for bi, k in enumerate(self.buckets):
            if k[:7] == date[:7]:
                for j, (t, _) in enumerate(self.rows(bi)):  # rows are newest-first
                    if t[:10] == date:
                        self.bi, self.i = bi, j
                        return
        later = [bi for bi, k in enumerate(self.buckets) if k[:7] >= date[:7]]
        for bi in sorted(later, reverse=True):  # oldest candidate month first, then toward newer
            hits = [j for j, (t, _) in enumerate(self.rows(bi)) if t[:10] >= date]
            if hits:
                self.bi, self.i = bi, max(hits)  # rows are newest-first, so max index = oldest hit
                return

    def step(self, older):
        """Move one photo; False at either end of the library."""
        if older:
            if self.i + 1 < len(self.rows(self.bi)):
                self.i += 1
                return True
            bi = self.bi + 1
            while bi < len(self.buckets) and not self.rows(bi):
                bi += 1
            if bi >= len(self.buckets):
                return False
            self.bi, self.i = bi, 0
            return True
        if self.i > 0:
            self.i -= 1
            return True
        bi = self.bi - 1
        while bi >= 0 and not self.rows(bi):
            bi -= 1
        if bi < 0:
            return False
        self.bi, self.i = bi, len(self.rows(bi)) - 1
        return True


def has_word(haystack, needle):
    return re.search(r"(?<!\w)" + re.escape(needle.lower()) + r"(?!\w)", haystack.lower()) is not None


def suggest(text, names):
    """Complete the word being typed at the END of `text`: returns (typed_tail, name) or None.

    The first name in priority order that starts with what was typed wins, so "S" gives Steph
    and "Sa" gives Sarah. Longer names match on the last two or three words ("Billy Ke" -> Billy Keefer).
    Names already in the draft are not offered again.
    """
    if not text or text[-1].isspace():
        return None
    for k in (3, 2, 1):
        m = re.search(r"\S+(?:\s+\S+){%d}$" % (k - 1), text)
        if not m:
            continue
        tail = m.group(0)
        frag = " ".join(tail.split()).lower()
        before = text[: len(text) - len(tail)]
        if any(n.lower() == frag for n in names):
            return None          # a complete name was typed: keep it ("Deb" must not become "Deb Bowers")
        for n in names:
            if n.lower().startswith(frag) and n.lower() != frag and not has_word(before, n):
                return tail, n
    return None


def auto_names(asset, albums, existing, special, use_albums):
    """Names to add on arrival: Immich's recognised people (+ optionally album names)."""
    found = [p["name"] for p in asset.get("people", []) if p.get("name")]
    if use_albums:
        found += [a["albumName"] for a in albums]
    out, seen = [], existing
    for name in found:
        n = " ".join(name.split())
        if not n or n[:4].isdigit() or n.startswith("0"):
            continue
        n = special.get(n, n)
        if has_word(seen, n):  # whole-word, so "Eli" is not mistaken for "Relila"
            continue
        out.append(n)
        seen += " " + n
    return out


COLORS = {"orig": "#808080", "auto": "#1f5fd6", "mine": "#0b7a2e"}  # grey / blue / green
TAGS = tuple(COLORS)


def build_segments(existing, names):
    """Draft as [(text, source)] where source is 'orig' (already in Immich), 'auto' or 'mine'."""
    segs = [(existing + " ", "orig")] if existing else []
    return segs + [(n + " ", "auto") for n in names]


def plain(segs):
    return "".join(t for t, _ in segs)


def selftest(args):
    names, labels, special = load_people()
    print(f"people.json: {len(names)} names, {len(special)} special cases; first 5: {names[:5]}")
    cases = [("Be", "Bekah"), ("S", "Steph"), ("Sa", "Sarah Joy"), ("Dennis Bi", "Billy Keefer"),
             ("Billy Ke", "Billy Keefer"), ("Ben G", "Ben Gayman"), ("Dennis D", "Deb"), ("Dennis Den", None), ("Pepe", None),
             ("Dennis ", None), ("Eli", None), ("Steph S", "Sarah Joy"),
             ("Ti", "Tim McCausland"), ("Tim R", None), ("Jer", "Jerry Lee"), ("Ben B", "Ben Breech"),
             ("Wi", "William (Bill) Ray Mathes"), ("Betty J", "Betty Jean Manning Mathes"), ("Aunt Jane", "Aunt Janet"),
            ("Mar", "Martha Jacobs"), ("Ri", "Richard Jacobs"), ("Em", "Emily Jacobs"), ("Chr", "Chris Mathes"), ("Stephe", "Stephen"),
             ("Deb", None), ("Deb B", "Deb Bowers"), ("Jeff", None), ("Laura Jeff J", "Jeff Jacobs"), ("Stephen", None),
             ("Stephen N", "Stephen Nori"), ("Steph", None), ("William (Bill) B", "William (Bill) Burns"),
             ("Aunt Jani", "Aunt Janis Heath"), ("Gen", "Gene George Bowers"), ("Dennis Robbie", None)]
    bad = 0
    for text, want in cases:
        s = suggest(text, names)
        got = s[1] if s else None
        bad += got != want
        print(f"  suggest({text!r:14}) -> {got!r:15} {'ok' if got == want else 'WRONG, wanted ' + repr(want)}")
    print("autocomplete:", "all ok" if not bad else f"{bad} WRONG")
    tl = Timeline()
    print(f"{len(tl.buckets)} month buckets; newest {tl.buckets[0][:7]}, oldest {tl.buckets[-1][:7]}")
    tl.start_at(args.start)
    for label, older, n in [("start", True, 0), ("older", True, 3), ("newer", False, 3)]:
        for _ in range(n):
            tl.step(older)
        i, t = tl.current()
        print(f"{label:6} {t} {i[:8]} [{tl.where()}]")
    aid, t = tl.current()
    tl2 = Timeline()
    tl2.locate(t, aid)
    print("resume check (locate by remembered id+date):", "ok" if tl2.current()[0] == aid else "WRONG")
    a = get(f"/assets/{tl.current()[0]}").json()
    names_added = auto_names(a, [], description(a), special, False)
    print("auto-add for current:", names_added, "| draft:", build_segments(description(a), names_added))


def run_gui(args):
    if args.save:
        edit_method()   # read the server version once, now; stops with an error if it cannot be read
    import tkinter as tk
    from tkinter import ttk
    from PIL import Image, ImageTk

    names, labels, special = load_people()
    tl = Timeline()
    next_older = not args.next_newer
    root = tk.Tk()
    root.title("Immich tagger - SAVING ON" if args.save else "Immich tagger viewer - SAVING OFF (drafts only)")

    st = dict(req=0, cur=None, asset=None, existing={}, drafts={}, photo=None, sug=None, saved=0,
              undo=[], noauto=set())  # undo: saves made this session; noauto: photos where auto-add is off after an undo

    top = ttk.Frame(root, padding=4)
    top.pack(fill="x")
    ttk.Button(top, text="<", width=3, command=lambda: nav(not next_older)).pack(side="left")
    ttk.Button(top, text=">", width=3, command=lambda: nav(next_older)).pack(side="left", padx=(2, 10))
    ttk.Label(top, text="Start date (YYYY-MM-DD):").pack(side="left")
    date_var = tk.StringVar(value=args.start or "")
    date_entry = ttk.Entry(top, textvariable=date_var, width=12)
    date_entry.pack(side="left", padx=4)
    ttk.Button(top, text="Go", command=lambda: go_date()).pack(side="left")
    if args.save:
        tk.Label(top, text="  SAVING ON - changes are written when you leave a photo", fg="#0b7a2e").pack(side="left", padx=10)
    else:
        tk.Label(top, text="  SAVING OFF - nothing is written to Immich", fg="red").pack(side="left", padx=10)
    status = ttk.Label(top, text="")
    status.pack(side="right")

    img_label = tk.Label(root, width=IMG_W, height=IMG_H, bg="black")
    img_label.pack()

    def open_in_browser(_event=None):
        """Left-click the photo: open it in Immich in Firefox (read-only; no draft or save is touched)."""
        if not st["cur"]:
            return
        url = f"{BASE[:-4]}/photos/{st['cur']}"
        if sys.platform == "darwin" and subprocess.run(["open", "-a", "Firefox", url]).returncode == 0:
            return
        webbrowser.open(url)   # Firefox not installed (or not a Mac): the default browser

    img_label.bind("<Button-1>", open_in_browser)
    info = ttk.Label(root, text="", justify="left", wraplength=IMG_W, font=("Courier", 11))
    info.pack(fill="x", padx=6, pady=2)
    text = tk.Text(root, height=3, width=60, wrap="word", font=("Helvetica", 20), undo=True,
                   bg="white", fg=COLORS["mine"], insertbackground="black")
    for tag, color in COLORS.items():
        text.tag_config(tag, foreground=color)
    text.tag_config("ghost", foreground="#b0b0b0")  # the suggested rest of a name; never part of the draft
    text.pack(fill="x", padx=6, pady=4)
    hint = ttk.Label(root, text="", font=("Helvetica", 14))
    hint.pack(fill="x", padx=8)
    legend = tk.Frame(root)
    legend.pack(fill="x", padx=6)
    for tag, label in (("orig", "already in Immich"), ("auto", "auto-added (recognised people)"), ("mine", "added by you")):
        tk.Label(legend, text="\u25a0 " + label, fg=COLORS[tag]).pack(side="left", padx=8)
    buttons = ttk.Frame(root)
    buttons.pack(fill="x", padx=6, pady=(2, 6))

    def snapshot():
        """Current box contents as [(text, source)], read from the colour tags."""
        segs, active = [], set()
        for key, val, _ in text.dump("1.0", "end-1c", text=True, tag=True):
            if key == "tagon":
                active.add(val)
            elif key == "tagoff":
                active.discard(val)
            elif key == "text" and "ghost" not in active:
                segs.append((val, next((t for t in TAGS if t in active), "mine")))
        return segs

    def commit():
        if st["cur"]:
            st["drafts"][st["cur"]] = snapshot()

    def save_current():
        """Unless --no-save: write the draft of the photo being left, if it changed. True if written."""
        aid = st["cur"]
        if not (args.save and aid and aid in st["drafts"]):
            return False
        new = plain(st["drafts"][aid]).strip()
        if new == st["existing"].get(aid, ""):
            return False
        try:
            put_description(aid, new)
        except Exception as e:
            status.config(text=f"SAVE FAILED: {e}")  # draft stays in memory; listed again on exit
            return False
        fname = (st["asset"] or {}).get("originalFileName")
        old = st["existing"].get(aid, "")
        log_save(aid, fname, old, new)
        st["undo"].append(dict(aid=aid, file=fname, old=old, new=new, bi=tl.bi, i=tl.i))  # Esc undoes these
        st["existing"][aid] = new
        st["drafts"].pop(aid, None)  # revisiting re-reads it from Immich, shown as already saved (grey)
        st["saved"] += 1
        return True

    def clear_ghost():
        r = text.tag_ranges("ghost")
        if r:
            text.delete(r[0], r[1])

    def refresh_suggestion(_e=None):
        """Show the rest of the suggested name as grey ghost text after the cursor, plus a hint line."""
        clear_ghost()
        at_end = text.compare("insert", "==", "end-1c")
        st["sug"] = suggest(text.get("1.0", "end-1c"), names) if at_end else None
        if st["sug"]:
            tail, n = st["sug"]
            pos = text.index("insert")
            text.insert("end-1c", n[len(" ".join(tail.split())):], "ghost")
            text.mark_set("insert", pos)  # cursor stays before the ghost
            hint.config(text=f"Tab: {n}      Return: {n} + next photo", foreground="#0b5cd6")
        else:
            hint.config(text="Type to add text. Start a name, then Tab or Return to complete it.", foreground="#777")

    def accept():
        """Replace the typed fragment with the suggested name; True if one was accepted."""
        clear_ghost()
        sug = suggest(text.get("1.0", "end-1c"), names) if text.compare("insert", "==", "end-1c") else None
        if sug:
            tail, name = sug
            text.delete(f"end-1c-{len(tail)}c", "end-1c")
            text.insert("end-1c", name + " ", "mine")
            text.mark_set("insert", "end-1c")
        refresh_suggestion()
        return sug is not None

    def add_name(name):
        """Button / click path: append a name after whatever is there."""
        clear_ghost()
        cur = text.get("1.0", "end-1c")
        text.insert("end-1c", ("" if not cur or cur[-1].isspace() else " ") + name + " ", "mine")
        text.mark_set("insert", "end-1c")
        text.see("end")
        text.focus_set()
        refresh_suggestion()

    for i, n in enumerate(names):  # wrapped, so the window stays narrow enough for a laptop
        ttk.Button(buttons, text=n, command=lambda n=n: add_name(n)).grid(row=i // 9, column=i % 9, padx=1, pady=1, sticky="ew")

    def load_current():
        aid, _ = tl.current()
        st["req"] += 1
        req = st["req"]
        status.config(text="loading...")
        threading.Thread(target=fetch, args=(aid, req), daemon=True).start()

    def fetch(aid, req):
        try:
            asset = get(f"/assets/{aid}").json()
            img = get(f"/assets/{aid}/thumbnail", size="preview", edited="true").content
            albums = get("/albums", assetId=aid).json()
        except Exception as e:
            root.after(0, lambda: status.config(text=f"error: {e}"))
            return
        root.after(0, lambda: show(aid, req, asset, img, albums))

    def show(aid, req, asset, img, albums):
        if req != st["req"]:
            return  # user already moved on
        st["cur"], st["asset"] = aid, asset
        tid, tdate = tl.current()
        if tid == aid:
            save_position(tid, tdate)  # so the next launch can resume here
        existing = description(asset)
        st["existing"][aid] = existing
        if aid in st["drafts"]:
            draft, added = st["drafts"][aid], []
        else:
            added = [] if aid in st["noauto"] else auto_names(asset, albums, existing, special, args.albums)
            draft = build_segments(existing, added)
        im = Image.open(io.BytesIO(img))
        im.thumbnail((IMG_W, IMG_H))
        st["photo"] = ImageTk.PhotoImage(im)
        img_label.config(image=st["photo"], width=IMG_W, height=IMG_H)
        taken = (asset.get("localDateTime") or asset.get("fileCreatedAt") or "?")[:19]
        people = [p.get("name") or "(unnamed)" for p in asset.get("people", [])]
        info.config(text=f"{asset.get('originalFileName', '?')}   {taken}   [{tl.where()}]\n"
                         f"saved description: {existing!r}\n"
                         f"Immich people: {people}   albums: {[a['albumName'] for a in albums]}\n"
                         f"auto-added on arrival: {added}")
        text.delete("1.0", "end")
        for seg, source in draft:
            text.insert("end-1c", seg, source)
        text.mark_set("insert", "end-1c")
        text.see("end")
        text.focus_set()
        refresh_suggestion()
        status.config(text=f"saved this session: {st['saved']}" if args.save else "")

    def undo_last():
        """Esc: restore the previous description of the photo saved last, and go back to it."""
        if not st["undo"]:
            status.config(text="nothing to undo this session (saving must be on)")
            return
        commit()  # the photo we are on keeps its unsaved draft
        u = st["undo"].pop()
        try:
            put_description(u["aid"], u["old"])
        except Exception as e:
            st["undo"].append(u)
            status.config(text=f"UNDO FAILED: {e}")
            return
        log_save(u["aid"], u["file"], u["new"], u["old"], undo=True)
        st["existing"][u["aid"]] = u["old"]
        st["drafts"].pop(u["aid"], None)
        st["noauto"].add(u["aid"])  # else arrival would re-add the recognised people we just undid
        st["saved"] -= 1
        tl.bi, tl.i = u["bi"], u["i"]
        load_current()

    def nav(older):
        commit()
        save_current()
        if tl.step(older):
            load_current()
        else:
            status.config(text="end of library" if older else "newest photo")

    def go_date():
        d = date_var.get().strip()
        if d and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            status.config(text="use YYYY-MM-DD")
            return
        commit()
        save_current()
        tl.start_at(d or None)
        load_current()

    def on_key(e):
        ks = e.keysym
        if not ks.endswith(("_L", "_R")) and ks != "Caps_Lock":  # not a bare modifier press
            clear_ghost()
        if ks in ("Return", "KP_Enter"):
            if e.state & 0x1:  # Shift+Return: previous photo
                nav(not next_older)
            else:  # Return: accept any suggestion, then next photo
                accept()
                nav(next_older)
            return "break"
        if ks == "Tab":
            accept()
            return "break"
        if ks == "Escape":
            undo_last()
            return "break"
        ctrl, cmd = bool(e.state & 0x4), bool(e.state & 0x8)
        if e.char and e.char.isprintable() and not ctrl and not cmd:
            if text.tag_ranges("sel"):
                text.delete("sel.first", "sel.last")
            text.insert("insert", e.char, "mine")  # typed text is tagged as yours
            text.see("insert")
            return "break"
        return None  # BackSpace, arrows, Cmd+C/V/Z, ... use Tk's own bindings

    text.bind("<KeyPress>", on_key)
    text.bind("<KeyRelease>", refresh_suggestion)
    text.bind("<ButtonRelease-1>", refresh_suggestion)
    date_entry.bind("<Return>", lambda e: go_date())

    def quit_():
        commit()
        save_current()
        if args.save:
            print(f"\nsaved {st['saved']} description(s) to Immich this session.")
        changed = [(i, d) for i, d in st["drafts"].items() if plain(d).strip() != st["existing"].get(i, "")]
        print(f"\n{len(changed)} draft(s) differ from what Immich holds (NOT saved):")
        for i, d in changed:
            print(f"  {i}: {st['existing'].get(i, '')!r} -> {plain(d).strip()!r}")
            print("      " + " ".join(f"[{s}:{t.strip()}]" for t, s in d if t.strip()))
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", quit_)
    if args.autoquit:
        root.after(int(args.autoquit * 1000), quit_)
    pos = None if (args.start or args.newest) else load_position()
    if pos:
        tl.locate(pos["at"], pos["id"])  # resume on the last photo shown
    else:
        tl.start_at(args.start)  # --start date, or the newest photo
    load_current()
    root.mainloop()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", help="start at the newest photo ON this date (YYYY-MM-DD) so Return walks the whole day (none that day: the oldest after it); "
                                    "without it (and without --newest) the last photo shown is reopened")
    ap.add_argument("--newest", action="store_true", help="ignore the remembered position; start at the newest photo")
    ap.add_argument("--no-save", dest="save", action="store_false", help="read-only: do not write descriptions to Immich (default: save when leaving a photo)")
    ap.add_argument("--save", dest="save", action="store_true", help=argparse.SUPPRESS)  # old flag, now the default
    ap.add_argument("--albums", action="store_true", help="also auto-add album names (off: albums are shown only)")
    ap.add_argument("--next-newer", action="store_true", help="Return goes to the newer photo (default: older)")
    ap.add_argument("--selftest", action="store_true", help="no window: check people.json, autocomplete, timeline")
    ap.add_argument("--autoquit", type=float, help="close the window after N seconds (for testing)")
    a = ap.parse_args()
    selftest(a) if a.selftest else run_gui(a)
