"""Every call Image Maint makes to Immich lives in this file, so an Immich upgrade is fixed in one place.

Needs Immich 3.2 or newer (the structured "filter" search). Checked against 3.4.3.
Immich 4 changed photo and album edits from PUT to PATCH; edit() asks the server which one to use."""
import json, os, re, threading, time, urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = os.environ.get('IMMICH_BASE', 'http://workbenchunix:2283')
KEY = os.environ.get('IMMICH_KEY') or open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
UUID = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
SHOWN = {'in': ['timeline', 'archive']}      # never the locked folder or the hidden video half of live photos


class ImmichError(Exception):
    pass


def call(method, path, body=None, raw=False, key=True):
    headers = {'Content-Type': 'application/json', 'Accept': '*/*' if raw else 'application/json'}
    if key:
        headers['x-api-key'] = KEY
    req = urllib.request.Request(BASE + '/api' + path, method=method, headers=headers,
                                 data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            d = r.read()
            return (d, r.headers.get('Content-Type')) if raw else (json.loads(d) if d else None)
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read()).get('message')
        except Exception:
            msg = ''
        err = ImmichError(f'Immich said {e.code}: {msg}')
        err.code = e.code
        raise err from None
    except OSError as e:
        raise ImmichError(f'cannot reach Immich ({e})') from None


def edit(path, body):
    return call('PATCH' if call('GET', '/server/version')['major'] >= 4 else 'PUT', path, body)


def pool(fn, items, n=8):
    with ThreadPoolExecutor(n) as ex:
        return list(ex.map(fn, items))


# ---- reading
def live(flt):
    """The structured search also returns photos in the trash unless told not to (the old one did not)."""
    return {'visibility': SHOWN, 'trashedAt': {'eq': None}, **flt}


def find(flt, limit, exif=True):
    """Photos matching a filter, newest first. Returns (items, stopped_early)."""
    out, cursor = [], None
    while True:
        body = {'filter': live(flt), 'size': 1000, 'withExif': exif}
        if cursor:
            body['cursor'] = cursor
        r = call('POST', '/search/metadata', body)['assets']
        out += r['items']
        cursor = r.get('nextCursor')
        if not cursor:
            return out, False
        if len(out) >= limit:
            return out[:limit], True


def smart(flt, n, query=None, asset=None):
    """The n pictures (1000 at most, Immich's limit) closest to a description or to another picture."""
    body = {'filter': live(flt), 'size': min(n, 1000), 'withExif': True}
    body.update({'query': query} if query else {'queryAssetId': asset})
    return call('POST', '/search/smart', body)['assets']['items']


def asset(i):
    return call('GET', '/assets/' + i)


def assets(ids):
    """{id: asset}, with None for photos Immich no longer has."""
    def one(i):
        try:
            return asset(i)
        except ImmichError as e:
            if getattr(e, 'code', 0) in (400, 404):
                return None
            raise
    return dict(zip(ids, pool(one, ids)))


def album_list():
    return call('GET', '/albums')


def album_ids(aid):
    return {a['id'] for a in find({'albumIds': {'any': [aid]}}, 10 ** 7, exif=False)[0]}


def stacks():
    return call('GET', '/stacks')


def people():
    out, page = [], 1
    while True:
        r = call('GET', f'/people?size=1000&page={page}')
        out += [{'id': p['id'], 'name': p['name']} for p in r['people'] if p['name']]
        if not r.get('hasNextPage'):
            return sorted(out, key=lambda p: p['name'].lower())
        page += 1


def suggestions(kind):
    return [v for v in call('GET', '/search/suggestions?type=' + kind) if v]


def thumb(i, size):
    return call('GET', f'/assets/{i}/thumbnail?size={size}&edited=true', raw=True)


def login(email, password):
    """True if this is the Immich account the API key belongs to. The Immich session is closed again at once."""
    try:
        r = call('POST', '/auth/login', {'email': email, 'password': password}, key=False)
    except ImmichError as e:
        if getattr(e, 'code', 0) in (400, 401):
            return False
        raise
    try:
        req = urllib.request.Request(BASE + '/api/auth/logout', method='POST', data=b'',
                                     headers={'Authorization': 'Bearer ' + r['accessToken']})
        urllib.request.urlopen(req, timeout=20).close()
    except OSError:
        pass
    return r['userId'] == call('GET', '/users/me')['id']


# ---- writing
def chunks(ids, n=500):
    return [ids[k:k + n] for k in range(0, len(ids), n)]


def album_create(name):
    return call('POST', '/albums', {'albumName': name})['id']


def album_put(aid, ids):
    for c in chunks(ids):
        call('PUT', f'/albums/{aid}/assets', {'ids': c})


def album_take(aid, ids):
    for c in chunks(ids):
        call('DELETE', f'/albums/{aid}/assets', {'ids': c})


def album_delete(aid):
    call('DELETE', '/albums/' + aid)


def set_times(times):
    """{id: (local time, minutes ahead of UTC)}. Exact times, because Immich's own "shift by minutes" also moves the
    clock of photos that have no time zone."""
    def one(x):
        i, (local, off) = x
        edit('/assets/' + i, {'dateTimeOriginal': '%s%s%02d:%02d' % (local, '-' if off < 0 else '+', abs(off) // 60, abs(off) % 60)})
    pool(one, times.items())


def describe(ids, text):
    for c in chunks(ids):
        edit('/assets', {'ids': c, 'description': text})


def trash(ids):
    for c in chunks(ids):
        call('DELETE', '/assets', {'ids': c, 'force': False})     # force stays False: trash only, never a real delete


def restore(ids):
    for c in chunks(ids):
        call('POST', '/trash/restore/assets', {'ids': c})


def settle(ids, ok, tries=20):
    """Immich applies some edits in the background: read the photos until ok(id, asset) holds. Returns (assets, bad ids)."""
    got, todo = {}, list(ids)
    for t in range(tries):
        got.update(assets(todo))
        todo = [i for i in todo if not (got[i] and ok(i, got[i]))]
        if not todo:
            break
        time.sleep(0.5 if t < 6 else 1.5)
    return got, todo
