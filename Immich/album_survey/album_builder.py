#!/usr/bin/env python3
"""RETIRED 2026-12-28: replaced by Image Maint (../image_maint, port 5047). Kept for reference; no longer started.

Local album builder for any date range (default: everything up to the end of 1999).

Serves a page on port 5046: 127.0.0.1 and this Mac's Tailscale address only (run as the LaunchAgent
com.dennis.album-builder on FleetDev; reached at http://fd.ldmathes.cc:5046). There is NO login, so anyone on
the tailnet can use it: it can only ADD photos to albums. The Immich API key stays in this process.
Reads Immich freely (photo list, thumbnails, smart search, album membership).
WRITES only when you press the add/create button (or a thumbnail's +) AND confirm in the page:
  - album name matches exactly one existing album -> photos are ADDED to it
  - album name matches none -> a NEW album is created (name must start with YYYY MM or YYYY MM DD)
The one other write is 'remove selected from this album' (takes photos OUT of an album only; a photo is never
deleted from Immich; logged to cache/builder_remove_log_<time>.json, undo = add them back). Each write is read back and logged to
cache/builder_log_<time>.json. Stop with Ctrl-C (or kill the pid it prints).

Link parameters (the page reads them on load): /?from=YYYY-MM-DD&to=YYYY-MM-DD&all=1&tf=a|b|c
  from/to = date range (inclusive); all=1 = also show photos already in an album;
  tf = show only photos whose description or file name contains ANY of the words separated by |.

Example use - gather unrelated photos on one screen: a set of recovered scans (e.g. 160 files imported on
2026-12-23, named like "img500 (1997-08-14).jpg") had dates spread over 1993-1999 and no common album. A link with
the full date range, all=1 and tf= set to those 160 file names joined by | shows exactly those photos in one grid,
so they can be double-clicked (opens the real Immich photo), selected and added to albums. Build such a link
from any list of file names (or description words) with urllib.parse.urlencode; ~4 KB of names works fine.
"""
import ipaddress, json, os, re, socket, subprocess, sys, time, datetime, threading, urllib.request, urllib.error
from concurrent.futures import ThreadPoolExecutor
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
BASE = 'http://workbenchunix:2283'
KEY = open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
PORT = 5046
NAMES = ['fd.ldmathes.cc', 'fd', 'fleetdev', 'localhost', '127.0.0.1']   # Host headers we answer (DNS-rebinding guard)
LOCK = threading.Lock()
os.makedirs('cache/thumbs', exist_ok=True)
UUID = re.compile(r'^[0-9a-f-]{36}$')
NAME_OK = re.compile(r'^\d{4} \d{2}( \d{2})? \S')
MAX_ASSETS = 20000

ALB = {}    # album id -> {'name', 'n'}
MEMB = {}   # asset id -> set of album ids


def call(method, path, body=None, raw=False):
    req = urllib.request.Request(BASE + path, method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={'x-api-key': KEY, 'Content-Type': 'application/json', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=120) as r:
        d = r.read()
        return d if raw else (json.loads(d) if d else None)


def album_ids(aid, count=None):
    """Ids of all photos in an album. Immich 3 and later no longer list photos in GET /albums/{id}, so ask search (works on 2, 3 and 4).
    Checked against Immich's own count (read again once, in case the album just changed), so a failed
    lookup is an error and never looks like an empty album.
    Immich 2 can repeat some photos and skip others between pages when dates are equal
    (fixed in 3), so the second try also reads the album in the opposite order."""
    for orders in (('desc',), ('desc', 'asc')):
        ids = set()
        for vis, order in ((v, o) for v in ('timeline', 'archive') for o in orders):
            page = 1
            while page:
                r = call('POST', '/api/search/metadata',
                         {'albumIds': [aid], 'visibility': vis, 'order': order, 'size': 1000, 'page': int(page)})['assets']
                ids.update(x['id'] for x in r['items'])
                page = r.get('nextPage')
        if count is None:
            count = next(a['assetCount'] for a in call('GET', '/api/albums') if a['id'] == aid)
        if len(ids) == count:
            return ids
        found, expected, count = len(ids), count, None
    raise RuntimeError(f'album {aid}: found {found} photos, Immich counts {expected}')


def load_albums():
    lst = call('GET', '/api/albums')

    def one(a):
        return a['id'], a['albumName'], album_ids(a['id'], a['assetCount'])
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(one, lst))
    alb, memb = {}, {}
    for aid, name, ids in res:
        alb[aid] = {'id': aid, 'name': name, 'n': len(ids)}
        for i in ids:
            memb.setdefault(i, set()).add(aid)
    with LOCK:
        ALB.clear(); ALB.update(alb)
        MEMB.clear(); MEMB.update(memb)


def bounds(frm, to):
    b = {}
    if frm:
        b['takenAfter'] = frm + 'T00:00:00.000Z'
    if to:   # "to" is inclusive
        end = datetime.date.fromisoformat(to) + datetime.timedelta(days=1)
        b['takenBefore'] = end.isoformat() + 'T00:00:00.000Z'
    return b


def fetch_assets(frm, to):
    # visibility: Immich 3 and later also return the hidden video halves of live photos if this is left out
    body = {'size': 1000, 'withExif': True, 'visibility': 'timeline', 'order': 'asc', **bounds(frm, to)}
    out, page, trunc = [], 1, False
    while True:
        body['page'] = page
        r = call('POST', '/api/search/metadata', body)['assets']
        for a in r['items']:
            out.append({'id': a['id'], 't': a['localDateTime'], 'fn': a['originalFileName'], 'type': a['type'],
                        'desc': (a.get('exifInfo') or {}).get('description') or ''})
        if not r.get('nextPage'):
            break
        if len(out) >= MAX_ASSETS:
            trunc = True
            break
        page += 1
    # stacks: Immich lists only a stack's cover in most views; mark every member of a stack with 2+ live photos
    # and add the hidden members that fall in the date range, so a whole stack shows side by side.
    have = {x['id']: x for x in out}
    lo = frm or ''
    hi = to or '9999-99-99'
    for st in call('GET', '/api/stacks'):
        live = [a for a in st['assets'] if not a.get('isTrashed')]
        if len(live) < 2:
            continue
        for a in live:
            x = have.get(a['id'])
            if x is None:
                t = a['localDateTime']
                if not (lo <= t[:10] <= hi):
                    continue
                x = {'id': a['id'], 't': t, 'fn': a['originalFileName'], 'type': a['type'],
                     'desc': (a.get('exifInfo') or {}).get('description') or ''}
                out.append(x)
                have[a['id']] = x
            x['stk'] = len(live)
            x['sid'] = st['id']
            x['cover'] = a['id'] == st['primaryAssetId']
    out.sort(key=lambda x: (x['t'], x['fn']))
    with LOCK:
        for x in out:
            x['albums'] = sorted(MEMB.get(x['id'], ()))
    return {'photos': out, 'truncated': trunc}


def remove(name, ids):
    """Take photos OUT OF one album (never deletes a photo from Immich). Read back and logged."""
    name = name.strip()
    ids = list(dict.fromkeys(ids))
    if not ids or any(not UUID.match(i) for i in ids):
        raise ValueError('no photos, or bad photo ids')
    live = [a for a in call('GET', '/api/albums') if a['albumName'] == name]
    if len(live) != 1:
        raise ValueError('need exactly one album with that name')
    aid = live[0]['id']
    before = album_ids(aid)
    todo = [i for i in ids if i in before]
    if not todo:
        raise ValueError('none of the selected photos are in that album')
    call('DELETE', f'/api/albums/{aid}/assets', {'ids': todo})
    after = album_ids(aid)
    gone = [i for i in todo if i not in after]
    with LOCK:
        ALB[aid] = {'id': aid, 'name': name, 'n': len(after)}
        for i in gone:
            MEMB.get(i, set()).discard(aid)
    json.dump({'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'mode': 'remove', 'albumName': name, 'albumId': aid,
               'requested': len(ids), 'in_album': len(todo), 'removed': len(gone), 'assetIds': gone},
              open(f'cache/builder_remove_log_{time.strftime("%Y%m%d-%H%M%S")}.json', 'w'))
    return {'album': ALB[aid], 'removed': gone, 'still_in': len(todo) - len(gone)}


def search(q, frm, to):
    ids = []
    for page in range(1, 6):
        r = call('POST', '/api/search/smart', {'query': q, 'visibility': 'timeline', 'size': 100, 'page': page, **bounds(frm, to)})['assets']
        ids += [i['id'] for i in r['items']]
        if not r.get('nextPage'):
            break
        time.sleep(0.1)
    return ids


def add(name, ids, expect):
    name = name.strip()
    ids = list(dict.fromkeys(ids))
    if not ids or any(not UUID.match(i) for i in ids):
        raise ValueError('no photos, or bad photo ids')
    live = [a for a in call('GET', '/api/albums') if a['albumName'] == name]
    if len(live) > 1:
        raise ValueError('more than one album has that exact name')
    state = 'add' if live else 'create'
    if state != expect:
        raise ValueError(f'albums changed in Immich (this would now be "{state}"); press "reload" and try again')
    if state == 'create':
        if not NAME_OK.match(name):
            raise ValueError('new album names must start with YYYY MM or YYYY MM DD, then a title')
        aid = call('POST', '/api/albums', {'albumName': name, 'assetIds': ids})['id']
    else:
        aid = live[0]['id']
        call('PUT', f'/api/albums/{aid}/assets', {'ids': ids})
    have = album_ids(aid)
    added = [i for i in ids if i in have]
    with LOCK:
        ALB[aid] = {'id': aid, 'name': name, 'n': len(have)}
        for i in added:
            MEMB.setdefault(i, set()).add(aid)
    json.dump({'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'mode': state, 'albumName': name, 'albumId': aid,
               'requested': len(ids), 'missing_after_readback': len(ids) - len(added), 'assetIds': ids},
              open(f'cache/builder_log_{time.strftime("%Y%m%d-%H%M%S")}.json', 'w'))
    return {'mode': state, 'album': ALB[aid], 'added': added, 'missing': len(ids) - len(added)}


def _asset_t(i):
    return call('GET', f'/api/assets/{i}')['localDateTime']


def _shift(groups):
    # Immich 4 edits photos with PATCH, 2 and 3 with PUT. Asked each time: this server outlives an upgrade.
    edit = 'PATCH' if call('GET', '/api/server/version')['major'] >= 4 else 'PUT'
    for mins, ids in groups.items():
        for k in range(0, len(ids), 500):
            call(edit, '/api/assets', {'ids': ids[k:k + 500], 'dateTimeRelative': mins})


def _readback(ids, check, tries=6):
    """Read each asset's date until check(date_string) is true for all, or tries run out. Returns (times, bad ids)."""
    for _ in range(tries):
        with ThreadPoolExecutor(8) as ex:
            ts = dict(zip(ids, ex.map(_asset_t, ids)))
        bad = [i for i in ids if not check(i, ts[i])]
        if not bad:
            break
        time.sleep(1.5)
    return ts, bad


def setdate(ids, date):
    ids = list(dict.fromkeys(ids))
    if not ids or any(not UUID.match(i) for i in ids):
        raise ValueError('no photos, or bad photo ids')
    target = datetime.date.fromisoformat(date)
    if not (1800 <= target.year <= datetime.date.today().year):
        raise ValueError('date out of range')
    with ThreadPoolExecutor(8) as ex:
        before = dict(zip(ids, ex.map(_asset_t, ids)))
    groups = {}
    for i in ids:
        days = (target - datetime.date.fromisoformat(before[i][:10])).days
        if days:
            groups.setdefault(days * 1440, []).append(i)
    changed = [i for g in groups.values() for i in g]
    if not changed:
        return {'changed': [], 'note': 'all of those photos already have that date'}
    _shift(groups)
    ts, bad = _readback(changed, lambda i, t: t[:10] == date)
    stamp = time.strftime('%Y%m%d-%H%M%S')
    log = {'time': stamp, 'target': date, 'groups': {str(k): v for k, v in groups.items()},
           'before': {i: before[i] for i in changed}, 'after': ts, 'undone': False}
    if bad:   # did not take effect as expected: put everything back
        _shift({-m: g for m, g in groups.items()})
        log['reverted_because'] = f'{len(bad)} photos did not read back as {date}'
        log['undone'] = True
        json.dump(log, open(f'cache/datechange_log_{stamp}.json', 'w'))
        raise ValueError(f'{len(bad)} photos did not get the date {date}; all changes were reverted')
    json.dump(log, open(f'cache/datechange_log_{stamp}.json', 'w'))
    return {'changed': [{'id': i, 't': ts[i]} for i in changed], 'count': len(changed)}


def undodate():
    logs = sorted(f for f in os.listdir('cache') if f.startswith('datechange_log_'))
    for f in reversed(logs):
        log = json.load(open('cache/' + f))
        if log.get('undone'):
            continue
        groups = {-int(m): v for m, v in log['groups'].items()}
        _shift(groups)
        ids = list(log['before'])
        ts, bad = _readback(ids, lambda i, t: t[:10] == log['before'][i][:10])
        log['undone'] = True
        json.dump(log, open('cache/' + f, 'w'))
        return {'restored': [{'id': i, 't': ts[i]} for i in ids], 'count': len(ids), 'mismatch': len(bad), 'was': log['target']}
    raise ValueError('no date change left to undo')


def thumb(i, size):
    if not UUID.match(i):
        return None
    # '.e' = edited picture (photos turned in Immich); older cache files without it hold the unturned one
    p = f'cache/thumbs/{i}.e.img' if size == 'thumbnail' else f'cache/thumbs/{i}.e.prev'
    if not os.path.exists(p):
        open(p, 'wb').write(call('GET', f'/api/assets/{i}/thumbnail?size={size}&edited=true', raw=True))
    return open(p, 'rb').read()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, ctype='application/json'):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'max-age=86400' if ctype == 'image/webp' else 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def host_ok(self):
        host = (self.headers.get('Host') or '').rsplit(':', 1)[0].lower()
        return host in NAMES or host == self.server.server_address[0]

    def do_GET(self):
        if not self.host_ok():
            return self.send(403, {'error': 'bad host'})
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if u.path == '/':
                return self.send(200, PAGE.replace('__BASE__', BASE), 'text/html; charset=utf-8')
            if u.path == '/albums':
                if q.get('refresh'):
                    load_albums()
                with LOCK:
                    return self.send(200, {'albums': sorted(ALB.values(), key=lambda a: a['name'])})
            if u.path == '/assets':
                return self.send(200, fetch_assets(q.get('from', ''), q.get('to', '')))
            if u.path.startswith('/thumb/'):
                d = thumb(u.path[7:], 'preview' if q.get('s') == 'p' else 'thumbnail')
                return self.send(404, 'no', 'text/plain') if d is None else self.send(200, d, 'image/webp')
            if u.path == '/search':
                return self.send(200, {'ids': search(q['q'], q.get('from', ''), q.get('to', ''))})
        except Exception as e:
            return self.send(500, {'error': str(e)})
        self.send(404, {'error': 'not found'})

    def do_POST(self):
        if not self.host_ok() or self.headers.get('X-Builder') != '1':
            return self.send(403, {'error': 'forbidden'})
        body = json.loads(self.rfile.read(int(self.headers.get('Content-Length', 0))) or b'{}')
        try:
            if self.path == '/setdate':
                with LOCK:
                    return self.send(200, setdate(body['ids'], body['date']))
            if self.path == '/undodate':
                with LOCK:
                    return self.send(200, undodate())
            if self.path == '/remove':
                return self.send(200, remove(body['name'], body['ids']))
            if self.path == '/add':
                return self.send(200, add(body['name'], body['ids'], body['expect']))
        except urllib.error.HTTPError as e:
            return self.send(500, {'error': f'Immich HTTP {e.code}'})
        except Exception as e:
            return self.send(400, {'error': str(e)})
        self.send(404, {'error': 'not found'})


PAGE = r'''<!DOCTYPE html><html><head><meta charset="utf-8"><title>Photo album builder</title>
<style>
body{font:14px -apple-system,sans-serif;margin:0;background:#1b1b1f;color:#e6e6e6}
#top{position:sticky;top:0;z-index:5;background:#2a2a30;padding:8px 12px;display:flex;flex-direction:column;gap:6px;border-bottom:1px solid #444}.r{display:flex;gap:10px;align-items:center;flex-wrap:wrap}summary{cursor:pointer}
#main{display:flex}#grid{flex:1;padding:6px 12px;min-width:0;display:flex;flex-wrap:wrap;gap:4px;align-content:flex-start}
#side{width:360px;flex:none;position:sticky;top:var(--th,48px);align-self:flex-start;max-height:calc(100vh - var(--th,48px));overflow:auto;background:#24242a;padding:10px;border-left:1px solid #444}
input,select,button{font:inherit;padding:4px 8px;background:#3a3a42;color:#eee;border:1px solid #555;border-radius:4px}button{cursor:pointer}button:hover:not(:disabled){background:#4a4a55}button:disabled{opacity:.4;cursor:default}
.dh{flex-basis:100%;margin-top:10px;display:flex;gap:10px;align-items:baseline;border-bottom:1px solid #333;padding-bottom:3px}.dh b{font-size:15px}.dim{color:#999}.warn{color:#e8b04a}.bad{color:#ff8a8a}.sm{font-size:12px}
.ph{position:relative;width:126px;background:#101014;cursor:pointer;border:3px solid transparent;box-sizing:border-box;align-self:flex-start}.ph img{width:100%;height:120px;object-fit:cover;display:block;background:#000}
.ph.sel{border-color:#4aa3ff}.ph.hit{outline:2px solid #ffd54a}
.ph .b{font-size:10px;padding:2px 3px;color:#ccc;line-height:12px;max-height:25px;overflow:hidden}
.ph .al,.ph .pp{font-size:10px;padding:1px 3px;background:#1d7a4d;color:#fff}.ph .pp{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;line-height:12px}.ph .ig,.ph .pp i{font-style:italic;opacity:.7}.ph .al div{white-space:nowrap;overflow:hidden;text-overflow:ellipsis;line-height:12px}
.stkb{position:absolute;top:2px;left:2px;background:#000c;color:#ffd54a;font-size:10px;padding:1px 4px;border-radius:3px}
.plus{position:absolute;top:2px;right:2px;width:24px;height:24px;border-radius:12px;background:#4aa3ffee;color:#000;font-weight:bold;font-size:18px;text-align:center;line-height:23px;cursor:pointer}.plus:hover{background:#fff}
#aname{width:100%;box-sizing:border-box}#alist{margin-top:6px;max-height:42vh;overflow:auto;border:1px solid #444;border-radius:4px}
.row{padding:3px 6px;cursor:pointer;border-bottom:1px solid #333;font-size:12px}.row:hover{background:#3a3a46}
.chip{display:inline-block;padding:1px 7px;margin:2px 3px 2px 0;border-radius:9px;background:#3b4a63;font-size:12px;cursor:pointer}
#pop{position:fixed;display:none;z-index:15;width:340px;max-height:420px;background:#2a2a30;border:1px solid #777;border-radius:6px;padding:6px;box-shadow:0 4px 18px #000a}#pop input{width:100%;box-sizing:border-box}#plist{margin-top:5px;max-height:350px;overflow:auto}
#lb{position:fixed;inset:0;background:#000d;display:none;align-items:center;justify-content:center;z-index:20}#lb img{max-width:92vw;max-height:92vh}
</style></head><body>
<div id="top">
 <div class="r"><b>Photo album builder</b>
  <label class="sm">from <input type="date" id="from"></label><label class="sm">to (inclusive) <input type="date" id="to"></label>
  <button id="load">Load</button><button id="pre2000" title="everything up to 1999-12-31">pre-2000</button>
  <label class="sm" style="background:#34343c;padding:3px 8px;border-radius:4px"><input type="checkbox" id="incl"> show ALL photos (also those already in albums)</label>
  <select id="sort" title="date: photos in date order, one heading per day. scan order: by the file number img###, so each envelope scanned together stays together"><option value="date">sort: by date</option><option value="scan">sort: scan order (img number)</option></select>
  <label class="sm" style="background:#34343c;padding:3px 8px;border-radius:4px" title="only photos that are in an Immich stack of 2 or more photos. Immich shows just the cover of a stack in its timeline; here every member is shown, with the cover marked. Ignores the filed/unfiled setting."><input type="checkbox" id="stkonly"> stacks only</label>
 <label class="sm" style="background:#34343c;padding:3px 8px;border-radius:4px" title="Immich's timeline shows only the cover of a stack. Ticked: the other photos of a stack are hidden here too, so you see what the timeline shows. Unticked: every member is shown. 'stacks only' always shows all members."><input type="checkbox" id="hidestk" checked> hide stack members (cover only)</label>
 <button id="all">select all shown</button><span id="stat" class="sm dim"></span></div>
 <div class="r"><span class="sm dim">narrow what is shown:</span>
  <input id="tf" size="22" placeholder="description/file contains (a|b)" title="Show only photos whose description or file name contains any of these words, separated by |">
  <input id="q" placeholder="image search, e.g. camping" size="22"><button id="sq">Highlight</button><label class="sm"><input type="checkbox" id="onlyhits"> only matches</label></div>
 <details id="adet"><summary class="sm" id="dsum">album settings: which albums count as "filed"</summary>
  <div class="r" style="margin-top:6px"><span class="sm dim">only matters when "show ALL photos" is unticked, and for the count and italics:</span>
  <label class="sm" title="catch-all albums: words separated by |, matched anywhere in the album name, case ignored. A photo whose only albums are catch-alls still counts as not filed. Their names show in italics.">catch-all albums (words, separated by |) <input id="ign" size="26"></label>
  <label class="sm" title="Optional pattern (regular expression, case ignored). When filled in, ONLY albums whose name matches count as filed; all others are treated like catch-alls. Example: ^1\d{3}  means albums whose name starts with a year 1000-1999. Leave empty to count every album.">only albums matching <input id="cnt" size="12" placeholder="e.g. ^1\d{3}"></label></div>
 </details>
</div>
<div id="main"><div id="grid"></div>
<div id="side">
 <div><b>Selected:</b> <span id="nsel">0</span> <button id="clr">clear</button></div>
 <div style="margin:4px 0"><button id="setdatesel" class="sm" title="change the date of the selected photos">set date of selected...</button> <button id="undodate" class="sm" title="put back the dates changed by the most recent date change">undo last date change</button></div>
 <p class="sm dim" style="margin:6px 0">Click a photo to select, shift-click for a range, double-click to open the real photo in Immich (new tab). The blue + on a photo opens a picker: choose the album and that photo is added at once.</p>
 <div><b>Album</b> <span class="sm dim">(type a name, or click one below)</span></div>
 <input id="aname" placeholder="existing album, or new e.g. 1997 05 11 Camping" autocomplete="off">
 <div id="pfxline" class="sm" style="margin:4px 0"></div>
 <div id="tmsg" class="sm" style="margin:4px 0"></div>
 <button id="go" style="width:100%" disabled>Add</button>
 <button id="rm" style="width:100%;margin-top:4px" disabled>Remove from this album</button>
 <label class="sm" style="display:block;margin:4px 0"><input type="checkbox" id="onlyalb"> show only photos in this album (any date in range, ignores the filed/unfiled filter)</label>
 <div id="recent" style="margin-top:6px"></div>
 <div id="alist"></div>
 <p class="sm dim">Adding only adds. Nothing is removed from albums or deleted. Each write is confirmed first, read back, and logged in cache/.</p>
 <button id="reload" class="sm">reload albums + photos from Immich</button>
</div></div>
<div id="pop"><input id="pq" placeholder="type to find an album, or a new name" autocomplete="off"><div id="plist"></div></div>
<div id="lb"><img id="lbi"></div>
<script>
const $=s=>document.querySelector(s);
const esc=s=>String(s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const api=(p,b)=>fetch(p,b?{method:'POST',headers:{'X-Builder':'1','Content-Type':'application/json'},body:JSON.stringify(b)}:{}).then(r=>r.json());
const NAME_OK=/^\d{4} \d{2}( \d{2})? \S/;
let GR=[],P=[],PM={},AL={},sel=new Set(),hits=new Set(),VIDS=[],last=-1,RECENT=JSON.parse(localStorage.recent||'[]');
{const sv=localStorage.getItem('ign');$('#ign').value=(sv===null||sv==='people')?'people|1960s|1960 and before':sv};$('#cnt').value=localStorage.getItem('cnt')||'';$('#from').value=localStorage.from||'';$('#to').value=localStorage.to||'1999-12-31';
function bounds(){return 'from='+$('#from').value+'&to='+$('#to').value}
async function load(refresh){
 $('#stat').textContent='loading...';localStorage.from=$('#from').value;localStorage.to=$('#to').value;
 const l=await api('/albums'+(refresh?'?refresh=1':''));if(l.error){$('#stat').textContent=l.error;return}
 const a=await api('/assets?'+bounds());if(a.error){$('#stat').textContent=a.error;return}
 AL={};l.albums.forEach(x=>AL[x.id]=x);P=a.photos;PM={};P.forEach(p=>PM[p.id]=p);sel.clear();hits=new Set();last=-1;
 render();updTarget();if(a.truncated)$('#stat').textContent+=' (stopped at 20000 photos: narrow the range)'}
const ign=n=>{const l=n.toLowerCase();return $('#ign').value.split('|').map(x=>x.trim().toLowerCase()).filter(Boolean).some(x=>l.includes(x))};
const cnt=n=>{const v=$('#cnt').value.trim();if(!v)return true;try{return new RegExp(v,'i').test(n)}catch(e){return true}};
const dim=n=>ign(n)||!cnt(n);
const real=p=>p.albums.filter(a=>AL[a]&&!dim(AL[a].name));
const vis=p=>{if($('#stkonly').checked)return (p.stk||0)>=2;if($('#hidestk').checked&&(p.stk||0)>=2&&!p.cover)return false;const ex=exact($('#aname').value.trim());if($('#onlyalb').checked&&ex.length==1)return p.albums.includes(ex[0].id);return $('#incl').checked||real(p).length==0};
function render(){
 const oh=$('#onlyhits').checked&&hits.size;
 $('#dsum').textContent='album settings: which albums count as "filed"'+(($('#ign').value.trim()||$('#cnt').value.trim())?'  (active)':'');
 const tw=$('#tf').value.split('|').map(x=>x.trim().toLowerCase()).filter(Boolean);
 const V=P.filter(p=>vis(p)&&(!oh||hits.has(p.id))&&(!tw.length||tw.some(w=>((p.desc||'')+' '+p.fn).toLowerCase().includes(w))));const scan=$('#sort').value=='scan',num=p=>{const m=/img(\d+)/i.exec(p.fn);return m?+m[1]:null};
 let V2=V;if(scan)V2=[...V].sort((a,b)=>(num(a)??1e9)-(num(b)??1e9)||a.t.localeCompare(b.t)||a.fn.localeCompare(b.fn));
 VIDS=V2.map(p=>p.id);GR=[];
 V2.forEach(p=>{const d=p.t.slice(0,10),g=GR[GR.length-1];if(g&&g.d==d)g.p.push(p);else GR.push({d,p:[p]})});
 let h='';
 GR.forEach((g,k)=>{const ns=g.p.map(num).filter(x=>x!==null);
  const rng=scan&&ns.length?`<span class="dim">img${Math.min(...ns)}-${Math.max(...ns)}</span>`:'';
  h+=`<div class="dh"><b>${g.d}</b><span>${g.p.length} photos</span>${rng}${g.d.endsWith('-01')?'<span class="warn">1st of month: date probably unknown</span>':''}<button onclick="selGrp(${k})">select these</button><button onclick="setDateGrp(${k})" title="change the date of every photo shown under this heading">set date...</button></div>`+g.p.map(ph).join('')});
 $('#grid').innerHTML=h||'<p class="dim">No photos to show. (Tick "show photos already in albums" to include those.)</p>';
 $('#stat').textContent=`${V.length} shown of ${P.length} in range, ${P.filter(p=>real(p).length==0).length} in no album`;upd()}
const PEOPLE='People - ';
function ph(p){const all=p.albums.filter(a=>AL[a]).map(a=>AL[a].name),reg=all.filter(n=>!n.startsWith(PEOPLE)),ppl=all.filter(n=>n.startsWith(PEOPLE)).map(n=>n.slice(PEOPLE.length));
 const strip=(reg.length||ppl.length)?`<div class="albs">${reg.length?`<div class="al">${reg.map(n=>'<div'+(dim(n)?' class="ig"':'')+'>'+esc(n)+'</div>').join('')}</div>`:''}${ppl.length?`<div class="pp">People: ${ppl.map(n=>dim(PEOPLE+n)?'<i>'+esc(n)+'</i>':esc(n)).join(', ')}</div>`:''}</div>`:'';
 return `<div class="ph${sel.has(p.id)?' sel':''}${hits.has(p.id)?' hit':''}" data-i="${p.id}" title="${all.length?'In: '+esc(all.join(' | ')):'In no album'}" onclick="clk(event,'${p.id}')" ondblclick="zoom('${p.id}')"><img loading="lazy" src="/thumb/${p.id}">${p.stk>1?`<span class="stkb" title="in an Immich stack of ${p.stk} photos${p.cover?' (this is the cover shown in the timeline)':' (hidden in the timeline)'}">stack ${p.stk}${p.cover?' ★':''}</span>`:''}<span class="plus" title="add this photo to an album (you choose)" onclick="plus(event,'${p.id}')">+</span>${strip}<span class="b">${esc(p.desc||p.fn)}</span></div>`}
function clk(e,id){const k=VIDS.indexOf(id);
 if(e.shiftKey&&last>=0){for(let j=Math.min(last,k);j<=Math.max(last,k);j++)sel.add(VIDS[j])}else{sel.has(id)?sel.delete(id):sel.add(id)}
 last=k;upd();updTarget()}
function upd(){$('#nsel').textContent=sel.size;document.querySelectorAll('.ph').forEach(el=>el.classList.toggle('sel',sel.has(el.dataset.i)))}
function selGrp(k){GR[k].p.forEach(p=>sel.add(p.id));upd();updTarget()}
function setDateGrp(k){setDateIds(GR[k].p.map(p=>p.id),GR[k].d)}
async function setDateIds(ids,def){
 if(!ids.length){alert('nothing to change');return}
 const d=prompt(`New date for ${ids.length} photo${ids.length>1?'s':''} (YYYY-MM-DD). Time of day is kept. The old dates are logged and "undo last date change" puts them back.`,def||'');
 if(d===null)return;if(!/^\d{4}-\d{2}-\d{2}$/.test(d.trim())){alert('use the form YYYY-MM-DD');return}
 $('#stat').textContent='changing dates...';
 const r=await api('/setdate',{ids,date:d.trim()});if(r.error){alert('Not done: '+r.error);render();return}
 r.changed.forEach(c=>{if(PM[c.id])PM[c.id].t=c.t});P.sort((a,b)=>a.t<b.t?-1:a.t>b.t?1:a.fn<b.fn?-1:1);
 const y=scrollY;render();scrollTo(0,y);$('#stat').textContent+=r.note?' | '+r.note:` | ${r.count} photos now dated ${d.trim()}`}
async function undoDate(){
 const r=await api('/undodate',{});if(r.error){alert(r.error);return}
 r.restored.forEach(c=>{if(PM[c.id])PM[c.id].t=c.t});P.sort((a,b)=>a.t<b.t?-1:a.t>b.t?1:a.fn<b.fn?-1:1);
 const y=scrollY;render();scrollTo(0,y);$('#stat').textContent+=` | undid the change to ${r.was}: ${r.count} photos restored`+(r.mismatch?` (${r.mismatch} did not read back as before)`:'')}
$('#sort').onchange=render;
$('#undodate').onclick=undoDate;$('#setdatesel').onclick=()=>setDateIds([...sel],'');
$('#all').onclick=()=>{VIDS.forEach(i=>sel.add(i));upd();updTarget()};
$('#clr').onclick=()=>{sel.clear();upd();updTarget()};
const IMMICH='__BASE__';
function zoom(i){window.open(IMMICH+'/photos/'+i,'_blank')}
$('#lb').onclick=()=>$('#lb').style.display='none';document.onkeydown=e=>{if(e.key=='Escape'){$('#lb').style.display='none';$('#pop').style.display='none'}};
$('#sq').onclick=async()=>{const q=$('#q').value.trim();if(!q)return;$('#stat').textContent='searching...';
 const r=await api('/search?q='+encodeURIComponent(q)+'&'+bounds());if(r.error){$('#stat').textContent=r.error;return}
 hits=new Set(r.ids);render();$('#stat').textContent+=` | ${hits.size} image-search matches (weak signal)`};
$('#q').onkeydown=e=>{if(e.key=='Enter')$('#sq').click()};
$('#load').onclick=()=>load(false);$('#reload').onclick=()=>load(true);$('#incl').onchange=render;$('#stkonly').onchange=render;$('#hidestk').onchange=render;$('#tf').oninput=render;$('#ign').oninput=()=>{localStorage.setItem('ign',$('#ign').value);render();updTarget()};
$('#cnt').oninput=()=>{localStorage.setItem('cnt',$('#cnt').value);render();updTarget()};$('#onlyhits').onchange=render;
$('#pre2000').onclick=()=>{$('#from').value='';$('#to').value='1999-12-31';load(false)};
const exact=n=>Object.values(AL).filter(a=>a.name===n);
function prefix(){const ds=[...sel].map(i=>PM[i].t.slice(0,10)).sort();if(!ds.length)return '';
 return ds[0].slice(0,4)+' '+ds[0].slice(5,7)+(ds[0]==ds[ds.length-1]?' '+ds[0].slice(8,10):'')+' '}
function updTarget(){
 const name=$('#aname').value.trim(),ex=exact(name),n=sel.size;let msg='',ok=false;
 if(!name)msg='Type an album name, or click one in the list.';
 else if(ex.length>1)msg='<span class="bad">Two albums share this exact name.</span>';
 else if(ex.length==1){msg=`Will <b>ADD</b> to the existing album (${ex[0].n} photos now).`;ok=true}
 else if(NAME_OK.test(name)){msg='Will <b>CREATE</b> a new album with this name.';ok=true}
 else msg='<span class="warn">A new album name must start with YYYY MM or YYYY MM DD, then a title.</span>';
 $('#tmsg').innerHTML=msg;const p=prefix();
 $('#pfxline').innerHTML=p?`suggested date prefix for the selection: <a href="#" onclick="setp();return false" style="color:#8cf">${p.trim()}</a>`:'';
 const inAlb=ex.length==1?[...sel].filter(i=>PM[i].albums.includes(ex[0].id)).length:0;
 $('#rm').disabled=!inAlb;$('#rm').textContent=ex.length==1?`Remove ${inAlb} selected from this album (photos are NOT deleted)`:'Remove from this album';
 $('#go').disabled=!ok||!n;$('#go').textContent=ex.length==1?`Add ${n} selected to this album`:`Create new album with ${n} selected`;
 const f=name.toLowerCase();
 $('#recent').innerHTML=RECENT.filter(r=>exact(r).length==1).map(r=>`<span class="chip" onclick="pick(this.dataset.n)" data-n="${esc(r)}">${esc(r)}</span>`).join('');
 const L=Object.values(AL).filter(a=>!f||a.name.toLowerCase().includes(f)).sort((a,b)=>a.name<b.name?-1:1);
 $('#alist').innerHTML=L.map(a=>`<div class="row" data-n="${esc(a.name)}" onclick="pick(this.dataset.n)" ${ign(a.name)?'style="opacity:.6;font-style:italic"':''}>${esc(a.name)} <span class="dim">(${a.n})</span></div>`).join('')}
function setp(){$('#aname').value=prefix();$('#aname').focus();updTarget()}
function pick(n){$('#aname').value=n;updTarget()}
$('#aname').oninput=updTarget;
async function go(ids,nameOverride){
 const name=(nameOverride??$('#aname').value).trim(),ex=exact(name);
 if(!ids.length){alert('nothing selected');return}
 if(!name){alert('type or pick an album name first (right panel)');return}
 if(ex.length>1){alert('two albums have this exact name');return}
 if(!ex.length&&!NAME_OK.test(name)){alert('a new album name must start with YYYY MM or YYYY MM DD, then a title');return}
 const expect=ex.length?'add':'create',s=ids.length>1?'s':'';
 const r=await api('/add',{name,ids,expect});if(r.error){alert('Not done: '+r.error);return}
 AL[r.album.id]=r.album;r.added.forEach(i=>{if(!PM[i].albums.includes(r.album.id))PM[i].albums.push(r.album.id);sel.delete(i)});
 RECENT=[name,...RECENT.filter(x=>x!=name)].slice(0,6);localStorage.recent=JSON.stringify(RECENT);
 const y=scrollY;render();scrollTo(0,y);updTarget();
 if(r.missing)alert(r.missing+' photo(s) were NOT in the album after read-back.');
 $('#stat').textContent+=` | ${r.mode=='add'?'added to':'created'} "${name}": now ${r.album.n} photos`}
$('#go').onclick=()=>go([...sel]);
$('#onlyalb').onchange=()=>{render();updTarget()};
$('#rm').onclick=async()=>{const name=$('#aname').value.trim(),ex=exact(name);if(ex.length!=1)return;
 const ids=[...sel].filter(i=>PM[i].albums.includes(ex[0].id));if(!ids.length)return;
 const r=await api('/remove',{name,ids});if(r.error){alert('Not done: '+r.error);return}
 AL[r.album.id]=r.album;r.removed.forEach(i=>{PM[i].albums=PM[i].albums.filter(a=>a!=r.album.id);sel.delete(i)});
 const y=scrollY;render();scrollTo(0,y);updTarget();
 if(r.still_in)alert(r.still_in+' photo(s) were STILL in the album after read-back.');
 $('#stat').textContent+=` | removed ${r.removed.length} from "${name}": now ${r.album.n} photos (log in cache/)`};
let popId=null;
function plus(e,id){e.stopPropagation();popId=id;const pop=$('#pop');pop.style.display='block';
 pop.style.left=Math.max(4,Math.min(e.clientX,innerWidth-344))+'px';pop.style.top=Math.max(52,Math.min(e.clientY,innerHeight-430))+'px';
 $('#pq').value='';drawPop();$('#pq').focus()}
function drawPop(){const raw=$('#pq').value.trim(),f=raw.toLowerCase(),ex=exact(raw);let h='';
 if(raw&&!ex.length)h+=NAME_OK.test(raw)?`<div class="row" style="background:#1d4d7a" data-n="${esc(raw)}" onclick="popGo(this.dataset.n)">+ Create NEW album "${esc(raw)}"</div>`:'<div class="row warn">a new album name must start with YYYY MM or YYYY MM DD, then a title</div>';
 const rec=RECENT.filter(n=>exact(n).length==1&&(!f||n.toLowerCase().includes(f)));
 const rest=Object.values(AL).filter(a=>!rec.includes(a.name)&&(!f||a.name.toLowerCase().includes(f))).sort((a,b)=>a.name<b.name?-1:1);
 const row=(n,c,st)=>`<div class="row" ${st||''} data-n="${esc(n)}" onclick="popGo(this.dataset.n)">${esc(n)}${c!=null?` <span class="dim">(${c})</span>`:''}</div>`;
 h+=rec.map(n=>row(n,exact(n)[0].n,'style="background:#2c3b52"')).join('')+rest.map(a=>row(a.name,a.n,ign(a.name)?'style="opacity:.6;font-style:italic"':'')).join('');
 $('#plist').innerHTML=h}
function popGo(n){const id=popId;$('#pop').style.display='none';go([id],n)}
$('#pq').oninput=drawPop;
$('#pq').onkeydown=e=>{if(e.key!='Enter')return;const raw=$('#pq').value.trim();
 if(raw&&(exact(raw).length==1||(!exact(raw).length&&NAME_OK.test(raw))))return popGo(raw);
 const first=$('#plist .row[data-n]');if(first)popGo(first.dataset.n)};
document.addEventListener('click',e=>{if(!e.target.closest('#pop'))$('#pop').style.display='none'});
const QP=new URLSearchParams(location.search);   // optional: /?from=1990-05-01&to=1990-05-01&all=1&tf=word
if(QP.has('from'))$('#from').value=QP.get('from');if(QP.has('to'))$('#to').value=QP.get('to');
if(QP.get('all')=='1')$('#incl').checked=true;if(QP.has('tf'))$('#tf').value=QP.get('tf');
const fitTop=()=>document.documentElement.style.setProperty('--th',$('#top').offsetHeight+'px');
addEventListener('resize',fitTop);$('#adet').addEventListener('toggle',fitTop);new ResizeObserver(fitTop).observe($('#top'));fitTop();
load(false);
</script></body></html>'''

def tailscale_ip():
    # Read the interfaces: the Tailscale app's command line fails when started by launchd.
    out = subprocess.run(['/sbin/ifconfig'], capture_output=True, text=True, timeout=10).stdout
    for addr in re.findall(r'inet (\d+\.\d+\.\d+\.\d+)', out):
        if ipaddress.ip_address(addr) in ipaddress.ip_network('100.64.0.0/10'):
            return addr
    return None


if __name__ == '__main__':
    load_albums()
    print(f'{len(ALB)} albums, {len(MEMB)} assets in albums', flush=True)
    ip = None
    while not ip:   # at login Tailscale may not be up yet
        ip = tailscale_ip()
        if not ip:
            time.sleep(10)
    NAMES.append(socket.gethostname().lower())
    for addr in ('127.0.0.1', ip):
        srv = ThreadingHTTPServer((addr, PORT), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f'listening on http://{addr}:{PORT}/ (pid {os.getpid()})', flush=True)
    if '--open' in sys.argv:
        os.system(f'open http://127.0.0.1:{PORT}')
    threading.Event().wait()
