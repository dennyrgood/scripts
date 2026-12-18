#!/usr/bin/env python3
"""Immich tagger viewer -- READ-ONLY prototype. SAVING IS OFF.

Our own window onto Immich: the photo, plus a description box you edit with the
original tagger's keys. Drafts live in memory only; nothing is ever written to
Immich (GET requests only). On exit, the drafts that differ are printed.

Run:  venv/bin/python immich_viewer.py [--start YYYY-MM-DD] [--albums]
      venv/bin/python immich_viewer.py --selftest [--start YYYY-MM-DD]   (no window)

Keys (names.json + keystroke_handler.py, copied from the retired google-photos tagger):
  Ctrl+letter  append that name          Ctrl+SHIFT+letter  append + next photo
  1..0         append a group            shifted 1..0       append group + next
  Tab          append "Dennis " + next   =  clear the draft  -  cursor to end
  Right / Left next / previous photo (Right = older by default; --right-newer flips)
  anything else is typed into the box as normal text (BackSpace/Delete included)
"""
import argparse
import contextlib
import io
import os
import re
import sys
import threading

import requests

BASE = "http://workbenchunix:2283/api"
KEY_FILE = os.path.expanduser("~/.config/immich/tools.key")
HERE = os.path.dirname(os.path.abspath(__file__))  # keystroke_handler.py + names.json live beside this script
IMG_W, IMG_H = 900, 560

with open(KEY_FILE) as f:
    S = requests.Session()
    S.headers["x-api-key"] = f.read().strip()


def get(path, **params):
    r = S.get(BASE + path, params=params or None, timeout=30)
    r.raise_for_status()
    return r


def description(asset):
    return ((asset.get("exifInfo") or {}).get("description") or asset.get("description") or "").strip()


def load_keymap():
    """KeystrokeHandler + special_cases, copied here from the original Google Photos tagger."""
    import json
    sys.path.append(HERE)
    from keystroke_handler import KeystrokeHandler
    names_file = os.path.join(HERE, "names.json")
    with contextlib.redirect_stdout(io.StringIO()):  # it prints a line per registered key
        kh = KeystrokeHandler(None, names_file=names_file)
    with open(names_file, encoding="utf-8") as f:
        special = json.load(f).get("special_cases", {})
    return kh, special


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

    def start_at(self, date):
        """Oldest photo on/after `date` (YYYY-MM-DD); newest photo of the library if date is None or too new."""
        self.bi = self.i = 0
        if not date:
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


def auto_names(asset, albums, existing, special, use_albums):
    """Names to add on arrival: Immich's recognised people (+ optionally album names), original filters."""
    found = [p["name"] for p in asset.get("people", []) if p.get("name")]
    if use_albums:
        found += [a["albumName"] for a in albums]
    out, seen = [], existing
    for name in found:
        n = " ".join(name.split())
        if not n or n[:4].isdigit() or n.startswith("0"):
            continue
        n = special.get(n, n)
        if has_word(seen, n):  # whole-word, unlike the original's substring test ("eli" in "relila")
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
    kh, special = load_keymap()
    print("keymap:", {k: kh.on_key_press(k, ctrl=c) for k, c in [("k", True), ("K", True), ("1", False), ("!", False), ("=", False)]})
    tl = Timeline()
    print(f"{len(tl.buckets)} month buckets; newest {tl.buckets[0][:7]}, oldest {tl.buckets[-1][:7]}")
    tl.start_at(args.start)
    for label, older, n in [("start", True, 0), ("older", True, 3), ("newer", False, 3)]:
        for _ in range(n):
            tl.step(older)
        i, t = tl.current()
        print(f"{label:6} {t} {i[:8]} [{tl.where()}]")
    a = get(f"/assets/{tl.current()[0]}").json()
    names = auto_names(a, [], description(a), special, False)
    print("auto-add for current:", names, "| draft:", build_segments(description(a), names))
    print("whole-word check: 'Eli' vs 'Relila' ->", has_word("relila", "Eli"), "(want False)")


def run_gui(args):
    import tkinter as tk
    from tkinter import ttk
    from PIL import Image, ImageTk

    kh, special = load_keymap()
    tl = Timeline()
    root = tk.Tk()
    root.title("Immich tagger viewer - SAVING OFF (drafts only)")

    st = dict(req=0, cur=None, asset=None, existing={}, drafts={}, photo=None)
    right_is_older = not args.right_newer

    top = ttk.Frame(root, padding=4)
    top.pack(fill="x")
    ttk.Label(top, text="Start date (YYYY-MM-DD):").pack(side="left")
    date_var = tk.StringVar(value=args.start or "")
    date_entry = ttk.Entry(top, textvariable=date_var, width=12)
    date_entry.pack(side="left", padx=4)
    ttk.Button(top, text="Go", command=lambda: go_date()).pack(side="left")
    tk.Label(top, text="  SAVING OFF - nothing is written to Immich", fg="red").pack(side="left", padx=10)
    status = ttk.Label(top, text="")
    status.pack(side="right")

    img_label = tk.Label(root, width=IMG_W, height=IMG_H, bg="black")
    img_label.pack()
    info = ttk.Label(root, text="", justify="left", wraplength=IMG_W, font=("Courier", 11))
    info.pack(fill="x", padx=6, pady=2)
    text = tk.Text(root, height=4, width=60, wrap="word", font=("Helvetica", 20), undo=True,
                   bg="white", fg=COLORS["mine"], insertbackground="black")
    for tag, color in COLORS.items():
        text.tag_config(tag, foreground=color)
    text.pack(fill="x", padx=6, pady=4)
    legend = tk.Frame(root)
    legend.pack(fill="x", padx=6)
    for tag, label in (("orig", "already in Immich"), ("auto", "auto-added (recognised people)"), ("mine", "added by you")):
        tk.Label(legend, text="\u25a0 " + label, fg=COLORS[tag]).pack(side="left", padx=8)
    shortcuts = ttk.Label(root, text="  ".join(kh.get_names_list()), wraplength=IMG_W, font=("Courier", 10))
    shortcuts.pack(fill="x", padx=6, pady=(0, 6))

    def snapshot():
        """Current box contents as [(text, source)], read from the colour tags."""
        segs, active = [], set()
        for key, val, _ in text.dump("1.0", "end-1c", text=True, tag=True):
            if key == "tagon":
                active.add(val)
            elif key == "tagoff":
                active.discard(val)
            elif key == "text":
                segs.append((val, next((t for t in TAGS if t in active), "mine")))
        return segs

    def commit():
        if st["cur"]:
            st["drafts"][st["cur"]] = snapshot()

    def load_current():
        aid, _ = tl.current()
        st["req"] += 1
        req = st["req"]
        status.config(text="loading...")
        threading.Thread(target=fetch, args=(aid, req), daemon=True).start()

    def fetch(aid, req):
        try:
            asset = get(f"/assets/{aid}").json()
            img = get(f"/assets/{aid}/thumbnail", size="preview").content
            albums = get("/albums", assetId=aid).json()
        except Exception as e:
            root.after(0, lambda: status.config(text=f"error: {e}"))
            return
        root.after(0, lambda: show(aid, req, asset, img, albums))

    def show(aid, req, asset, img, albums):
        if req != st["req"]:
            return  # user already moved on
        st["cur"], st["asset"] = aid, asset
        existing = description(asset)
        st["existing"][aid] = existing
        if aid in st["drafts"]:
            draft, added = st["drafts"][aid], []
        else:
            added = auto_names(asset, albums, existing, special, args.albums)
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
        status.config(text="")

    def nav(older):
        commit()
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
        tl.start_at(d or None)
        load_current()

    def append(s):
        text.insert("end-1c", s, "mine")
        text.see("end")

    def on_key(e):
        ks, ctrl = e.keysym, bool(e.state & 0x04)
        if ks in ("Left", "Right"):
            nav((ks == "Right") == right_is_older)
            return "break"
        if ks in ("BackSpace", "Delete"):
            return None  # plain editing, as in any text box
        if ks == "Tab":
            key = "Tab"
        elif ctrl:
            key = ks if len(ks) == 1 else None  # event.char is a control code under Ctrl
        else:
            key = e.char or ks
        if key is None:
            return None
        if not ctrl and len(key) == 1 and key.isprintable() and key not in "=-0123456789!@#$%^&*()":
            if e.state & 0x8:  # Command held (Cmd+C, Cmd+V, ...): leave to Tk's own bindings
                return None
            if text.tag_ranges("sel"):
                text.delete("sel.first", "sel.last")
            text.insert("insert", key, "mine")  # typed text is tagged as yours
            text.see("insert")
            return "break"
        action = kh.on_key_press(key, ctrl=ctrl, keysym=ks)
        if not action:
            return None
        kind, data = action
        if kind == "name":
            append(data)
        elif kind == "name_and_next":
            append(data)
            nav(right_is_older)
        elif kind == "tab_dennis":
            append("Dennis ")
            nav(right_is_older)
        elif kind == "delete_all":
            text.delete("1.0", "end")
        elif kind == "cursor_to_end":
            text.mark_set("insert", "end-1c")
            text.see("end")
        return "break"

    text.bind("<KeyPress>", on_key)
    date_entry.bind("<Return>", lambda e: go_date())

    def quit_():
        commit()
        changed = [(i, d) for i, d in st["drafts"].items() if plain(d).strip() != st["existing"].get(i, "")]
        print(f"\n{len(changed)} draft(s) differ from what Immich holds (NOT saved):")
        for i, d in changed:
            print(f"  {i}: {st['existing'].get(i, '')!r} -> {plain(d).strip()!r}")
            print("      " + " ".join(f"[{s}:{t.strip()}]" for t, s in d if t.strip()))
        root.destroy()

    root.protocol("WM_DELETE_WINDOW", quit_)
    if args.autoquit:
        root.after(int(args.autoquit * 1000), quit_)
    tl.start_at(args.start)
    load_current()
    root.mainloop()


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--start", help="start at the oldest photo on/after this date (YYYY-MM-DD)")
    ap.add_argument("--albums", action="store_true", help="also auto-add album names (off: albums are shown only)")
    ap.add_argument("--right-newer", action="store_true", help="Right arrow goes to newer photos (default: older)")
    ap.add_argument("--selftest", action="store_true", help="no window: check timeline, keymap and name logic")
    ap.add_argument("--autoquit", type=float, help="close the window after N seconds (for testing)")
    a = ap.parse_args()
    selftest(a) if a.selftest else run_gui(a)
