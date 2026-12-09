"""Draw fleet-git-check's output as a host x repo grid for the 800x480 4-grey
panel. Reads inbox/gitpanel/check.txt, writes frame.bin (2 bpp) and panel.png.
The frame is rewritten when the grid changes, and otherwise about hourly to move
the "checked" time, so the panel does not flash every cycle. Never touches the network."""
import argparse
import json
import os
import time

from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "inbox", "gitpanel")
W, H = 800, 480
BLACK, DARK, LIGHT, WHITE = 0, 85, 170, 255
# With a check about every 16 min, the third unchanged one redraws (~50 min).
RESTAMP_S = 45 * 60
FONTS = "/System/Library/Fonts/Supplemental/"
# repo directory name -> column title
REPOS = {"fleet-configs": "fleet-configs", "scripts": "scripts",
         "dennyrgood.github.io": "github.io", "google-photos": "google-photos",
         "standing-up-llm": "llm", "money": "money"}


def font(size, bold=False):
    return ImageFont.truetype(FONTS + ("Arial Bold.ttf" if bold else "Arial.ttf"), size)


def parse(text):
    """{host: {repo: label}} plus {host: problem} for hosts with no answer."""
    hosts, problems = {}, {}
    for line in text.splitlines():
        p = line.split()
        if len(p) < 2 or p[0] in ("HOST", "----", "Repos", "All"):
            continue
        host = p[0]
        if "UNREACHABLE" in line:
            hosts.setdefault(host, {})
            problems[host] = "NO ANSWER"
        elif "no repos found" in line:
            hosts.setdefault(host, {})
            problems[host] = "NO REPOS"
        elif len(p) >= 6:
            repo, ahead, behind, dirty = p[1], p[3], p[4], p[5]
            flags = []
            if ahead == "no-upstream":
                flags.append("NO UPSTR")
            elif ahead != "0":
                flags.append("PUSH " + ahead)
            if behind not in ("0", "-"):
                flags.append("PULL " + behind)
            if dirty != "0":
                flags.append("DIRTY " + dirty)
            label = "ok" if not flags else flags[0] + (" +" if len(flags) > 1 else "")
            hosts.setdefault(host, {})[repo] = label
    return dict(sorted(hosts.items())), problems


def pull_summary():
    """Counts from fleet-git-pull's table: HOST REPO BRANCH RESULT DETAIL."""
    try:
        with open(os.path.join(OUT, "pull.txt")) as f:
            rows = [line.split() for line in f]
    except OSError:
        return ""
    pulled = sum(len(r) > 3 and r[3] == "pulled" for r in rows)
    failed = sum(len(r) > 3 and r[3] in ("failed", "error") for r in rows)
    dirty = sum(len(r) > 4 and r[4].startswith("dirty") for r in rows)
    silent = sum("UNREACHABLE" in r for r in rows)
    return (f"last pull: {pulled} pulled, {dirty} skipped (dirty), "
            f"{failed} failed, {silent} no answer")


def grid(hosts, problems):
    img = Image.new("L", (W, H), WHITE)
    d = ImageDraw.Draw(img)

    def centre(x, y, text, f, ink):
        d.text((x - d.textlength(text, font=f) / 2, y), text, font=f, fill=ink)

    other = sorted({r for h in hosts.values() for r in h} - set(REPOS))
    cols = [270 + i * 98 for i in range(len(REPOS))]
    d.rectangle((0, 0, W - 1, 29), fill=BLACK)
    d.text((8, 5), "HOST", font=font(17, True), fill=WHITE)
    for x, title in zip(cols, REPOS.values()):
        centre(x, 5 if len(title) < 12 else 6, title,
               font(17 if len(title) < 12 else 14, True), WHITE)

    row_h = min(25, (H - 66) // max(len(hosts), 1))
    attention = 0
    for row, (host, repos) in enumerate(hosts.items()):
        y = 32 + row * row_h
        if row % 2:
            d.rectangle((0, y, W - 1, y + row_h - 1), fill=LIGHT)
        d.text((8, y + 3), host, font=font(17), fill=BLACK)
        if host in problems:
            attention += 1
            d.rectangle((cols[0] - 44, y + 2, cols[1] + 44, y + row_h - 3), fill=BLACK)
            centre((cols[0] + cols[1]) / 2, y + 3, problems[host], font(17, True), WHITE)
            continue
        for x, repo in zip(cols, REPOS):
            label = repos.get(repo)
            if label == "ok":
                centre(x, y + 3, label, font(17), BLACK if row % 2 else DARK)
            elif label:
                attention += 1
                d.rectangle((x - 46, y + 2, x + 46, y + row_h - 3), fill=BLACK)
                centre(x, y + 3, label, font(16 if len(label) < 8 else 14, True), WHITE)

    d.text((8, H - 30), f"{attention} need attention" if attention else "all in sync",
           font=font(17, True), fill=BLACK)
    d.text((200, H - 28), "KEY1 or KEY3 = pull   KEY2 = check now", font=font(13), fill=BLACK)
    if other:
        d.text((8, H - 12), "not shown: " + ", ".join(other), font=font(11), fill=BLACK)
    return img


def write(path, data):
    with open(path + ".tmp", "wb") as f:
        f.write(data)
    os.replace(path + ".tmp", path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="redraw even if unchanged")
    ap.add_argument("--banner", help="message over the current grid")
    ap.add_argument("--pulled", action="store_true", help="show the pull result")
    args = ap.parse_args()

    try:
        with open(os.path.join(OUT, "check.txt")) as f:
            hosts, problems = parse(f.read())
    except OSError:
        hosts, problems = {}, {}
    if not hosts and not args.banner:
        return

    sig = json.dumps([hosts, problems])
    sig_file = os.path.join(OUT, "signature")
    if not (args.force or args.banner):
        try:
            drawn = os.path.getmtime(os.path.join(OUT, "frame.bin"))
            with open(sig_file) as f:
                if f.read() == sig and time.time() - drawn < RESTAMP_S:
                    return
        except OSError:
            pass

    img = grid(hosts, problems)
    d = ImageDraw.Draw(img)
    if args.banner:
        d.rectangle((150, 200, 650, 280), fill=BLACK, outline=WHITE, width=3)
        f = font(30, True)
        d.text((400 - d.textlength(args.banner, font=f) / 2, 222), args.banner, font=f, fill=WHITE)
    try:
        with open(os.path.join(OUT, "checked")) as f:
            checked = int(f.read())
    except (OSError, ValueError):
        checked = time.time()
    stamp = "checked " + time.strftime("%d %b %H:%M", time.localtime(checked))
    d.text((W - 8 - d.textlength(stamp, font=font(15, True)), H - 29), stamp,
           font=font(15, True), fill=BLACK)
    if args.pulled:
        text = pull_summary()
        d.text((W - 8 - d.textlength(text, font=font(11)), H - 12), text, font=font(11), fill=BLACK)

    levels = img.point(lambda v: round(v / 85)).tobytes()  # 0 black .. 3 white
    packed = bytes((levels[i] << 6) | (levels[i + 1] << 4) | (levels[i + 2] << 2) | levels[i + 3]
                   for i in range(0, W * H, 4))
    write(os.path.join(OUT, "frame.bin"), packed)
    img.point(lambda v: round(v / 85) * 85).save(os.path.join(OUT, "panel.png"))
    write(sig_file, b"" if args.banner else sig.encode())


if __name__ == "__main__":
    main()
