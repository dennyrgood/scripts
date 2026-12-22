#!/usr/bin/env python3
"""Read-only. Contact sheet of every photo Immich has for one date, with description, recognised faces and
current albums under each tile, plus a crop of the top of any envelope scan (files not named img###) for that date.

  venv/bin/python album_survey/contact_sheet.py 1994-10-10 [page]      (page = 1, 2, ... for days with many photos)

Writes PNGs to the scratchpad / temp folder given by --out (default: /tmp) and prints the list. Nothing is changed in Immich.
"""
import json, os, re, sys, urllib.request
from PIL import Image, ImageDraw

BASE = 'http://workbenchunix:2283'
KEY = open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
HERE = os.path.dirname(os.path.abspath(__file__))
PER_PAGE = int(next((a.split('=',1)[1] for a in sys.argv if a.startswith('--per=')), 20))
TILE = int(next((a.split('=',1)[1] for a in sys.argv if a.startswith('--w=')), 250))


def call(m, p, b=None, raw=False):
    r = urllib.request.Request(BASE + p, method=m, data=None if b is None else json.dumps(b).encode(),
                               headers={'x-api-key': KEY, 'Content-Type': 'application/json'})
    d = urllib.request.urlopen(r, timeout=120).read()
    return d if raw else json.loads(d)


def preview(k):
    p = f'{HERE}/cache/thumbs/{k}.prev'
    if not os.path.exists(p):
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, 'wb').write(call('GET', f'/api/assets/{k}/thumbnail?size=preview', raw=True))
    return Image.open(p).convert('RGB')


def main():
    day = sys.argv[1]
    page = int(sys.argv[2]) if len(sys.argv) > 2 and sys.argv[2].isdigit() else 1
    out = next((a.split('=', 1)[1] for a in sys.argv if a.startswith('--out=')), '/tmp')
    nxt = (__import__('datetime').date.fromisoformat(day) + __import__('datetime').timedelta(days=1)).isoformat()
    items = []
    pg = 1
    while True:
        r = call('POST', '/api/search/metadata', {'takenAfter': day + 'T00:00:00.000Z', 'takenBefore': nxt + 'T00:00:00.000Z',
                                                  'withExif': True, 'withPeople': True, 'size': 200, 'page': pg})['assets']
        items += r['items']
        if not r.get('nextPage'):
            break
        pg += 1

    def num(a):
        m = re.search(r'img(\d+)', a['originalFileName'], re.I)
        return int(m.group(1)) if m else 10 ** 9
    items.sort(key=lambda a: (num(a), a['originalFileName']))
    env = [a for a in items if not re.search(r'img\d+', a['originalFileName'], re.I)]
    photos = [a for a in items if re.search(r'img\d+', a['originalFileName'], re.I)] or items
    print(f'{len(items)} photos live on {day} ({len(photos)} scan photos, {len(env)} other files)')
    for a in items:
        d = (a.get('exifInfo') or {}).get('description') or ''
        f = ', '.join(p['name'] for p in a.get('people', []) if p['name'])
        print(f"{a['originalFileName']:28} {a['localDateTime'][11:19]}  desc: {d[:30]:30} faces: {f}")
    chunk = photos[(page - 1) * PER_PAGE: page * PER_PAGE]
    W = TILE
    cols = max(4, 1250 // W)
    rows = (len(chunk) + cols - 1) // cols
    sheet = Image.new('RGB', (W * cols, (W + 32) * rows), '#222')
    dr = ImageDraw.Draw(sheet)
    for n, a in enumerate(chunk):
        im = preview(a['id'])
        im.thumbnail((W, W))
        x, y = (n % cols) * W, (n // cols) * (W + 32)
        sheet.paste(im, (x, y + 32))
        d = (a.get('exifInfo') or {}).get('description') or ''
        f = ', '.join(p['name'] for p in a.get('people', []) if p['name'])
        dr.text((x + 3, y + 3), f"{a['originalFileName'][:14]} {d[:max(8, W // 8 - 15)]}", fill='white')
        dr.text((x + 3, y + 16), 'faces: ' + f[:max(8, W // 7)], fill='#7fd1ff')
    path = f'{out}/sheet_{day}_p{page}.png'
    sheet.save(path)
    print('sheet:', path, f'(page {page} of {max(1, -(-len(photos) // PER_PAGE))})')
    for a in env[:3]:
        im = preview(a['id'])
        w, h = im.size
        ep = f"{out}/envelope_{day}_{re.sub(r'[^0-9A-Za-z]', '', a['originalFileName'])}.png"
        im.crop((0, 0, w, int(h * 0.62))).save(ep)
        print('envelope crop:', ep, a['originalFileName'])


if __name__ == '__main__':
    main()
