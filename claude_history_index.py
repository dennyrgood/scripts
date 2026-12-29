#!/usr/bin/env python3
"""Rebuild entries for sessions whose transcript is gone, from the prompt history.

Claude Code deletes transcripts after about 30 days but keeps every typed prompt
in ~/.claude/history.jsonl. find-sessions copies that file from each machine to
history/<machine>.jsonl; this script turns the sessions no index knows into
records in index/HISTORY.jsonl (status "history", cannot be resumed), summarized
from the prompts alone. merge_indexes() uses one only if nothing better exists.
Stdlib only. ASCII only.
"""
import argparse
import glob
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import claude_sessions_index as csi


def load_history(out):
    """{session id: {"machine", "cwd", "prompts": [(iso time, text)]}}."""
    found = {}
    # This box began as a copy of mb, so its history holds mb's old sessions too:
    # read it last, and let the first machine that has a session keep it.
    local = os.uname().nodename.split(".")[0].lower()
    files = sorted(glob.glob(os.path.join(out, "history", "*.jsonl")),
                   key=lambda p: (os.path.basename(p)[:-6].lower() == local, p))
    for path in files:
        mine = {}
        with open(path, errors="replace") as fh:
            for line in fh:
                try:
                    o = json.loads(line)
                    sid, ts = o["sessionId"], o["timestamp"] / 1000.0
                except (ValueError, KeyError, TypeError):
                    continue
                r = mine.setdefault(sid, {"machine": os.path.basename(path)[:-6],
                                          "cwd": o.get("project"), "prompts": []})
                text = (o.get("display") or "").strip()
                if text and not text.startswith("/"):
                    iso = datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="seconds")
                    r["prompts"].append((iso, text))
        for sid, r in mine.items():
            found.setdefault(sid, r)
    return found


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--out", default=csi.DEFAULT_OUT)
    ap.add_argument("--model", default=csi.DEFAULT_MODEL)
    ap.add_argument("--timeout", type=int, default=180)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    idxdir = os.path.join(a.out, "index")
    own = os.path.join(idxdir, "HISTORY.jsonl")
    known = {}
    for path in glob.glob(os.path.join(idxdir, "*.jsonl")):
        if path != own:
            known.update(csi.load_index(path))
    for path in glob.glob(os.path.join(a.out, "machines", "*", "*", "*.jsonl")):  # not indexed yet
        known.setdefault(os.path.basename(path)[:-6], {})
    idx, todo = csi.load_index(own), []
    for sid, h in load_history(a.out).items():
        text = os.path.join(a.out, "text", sid + ".txt")
        if not h["prompts"]:
            continue
        info = {"cwd": h["cwd"], "first_ts": h["prompts"][0][0], "last_ts": h["prompts"][-1][0],
                "custom_title": None, "users": [t for _, t in h["prompts"]],
                "turns": [[ts[:10], t, ""] for ts, t in h["prompts"]],
                "msgs": [(ts, "user", t) for ts, t in h["prompts"]]}
        if sid in known:
            if known[sid].get("transcript_gone") and not os.path.exists(text) and not a.dry_run:
                csi.write_text(a.out, sid, info)
            continue
        if (idx.get(sid) or {}).get("summary") and idx[sid]["user_turns"] == len(info["users"]):
            continue
        todo.append((sid, h, info, text))
    print("sessions known only from prompt history: %d, to summarize: %d" % (len(idx), len(todo)))
    if a.dry_run:
        return 0

    state = {"streak": 0}

    def work(item):
        sid, h, info, text = item
        csi.write_text(a.out, sid, info)
        rec = {"id": sid, "machine": h["machine"], "project_dir": None, "cwd": h["cwd"],
               "transcript": text, "first_ts": info["first_ts"], "last_ts": info["last_ts"],
               "user_turns": len(info["users"]), "size": 0, "mtime": 0, "custom_title": None,
               "ai_title": csi.clip(info["users"][0], 90), "first_prompt": csi.clip(info["users"][0], 300),
               "summary": None, "keywords": [], "activities": [], "status": "history",
               "transcript_gone": True}
        try:
            if state["streak"] >= 5:
                raise RuntimeError("skipped, the model is not answering")
            rec["summary"], rec["keywords"], rec["activities"] = csi.summarize(info, a.model, a.timeout)
            state["streak"] = 0
            if rec["activities"]:
                rec["ai_title"] = rec["activities"][0]["what"]
        except Exception as e:
            state["streak"] += 1
            print("  FAILED %s  %s" % (sid[:8], e), file=sys.stderr)
        return rec

    done = failed = 0
    with ThreadPoolExecutor(a.workers) as ex:
        for rec in ex.map(work, todo):
            idx[rec["id"]] = rec
            done, failed = done + bool(rec["summary"]), failed + (not rec["summary"])
            csi.save_index(own, idx)
    print("done: summarized=%d failed=%d" % (done, failed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
