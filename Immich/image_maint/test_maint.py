#!/usr/bin/env python3
"""Run through test_immich.sh. Real searches, changes and undos against an empty throwaway Immich on 127.0.0.1:2299."""
import atexit, http.client, json, os, shutil, struct, subprocess, sys, tempfile, threading, time, urllib.request, uuid, zlib
BASE = 'http://127.0.0.1:2299'
MAIL, PW = 'test@example.com', 'throwaway-pass'


def post(path, body, tok=None, method='POST'):
    h = {'Content-Type': 'application/json', **({'Authorization': 'Bearer ' + tok} if tok else {})}
    with urllib.request.urlopen(urllib.request.Request(BASE + '/api' + path, method=method, headers=h, data=json.dumps(body).encode()), timeout=60) as r:
        d = r.read()
        return json.loads(d) if d else None


def png(k):
    row = bytes([0]) + bytes([k * 37 % 256, k * 91 % 256, k * 53 % 256]) * 64
    c = lambda t, d: struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d))
    return b'\x89PNG\r\n\x1a\n' + c(b'IHDR', struct.pack('>IIBBBBB', 64, 64, 8, 2, 0, 0, 0)) + c(b'IDAT', zlib.compress(row * 64)) + c(b'IEND', b'')


def upload(tok, k, name, when):
    b = uuid.uuid4().hex
    f = {'deviceAssetId': name, 'deviceId': 't', 'fileCreatedAt': when, 'fileModifiedAt': when}
    body = b''.join(f'--{b}\r\nContent-Disposition: form-data; name="{a}"\r\n\r\n{v}\r\n'.encode() for a, v in f.items())
    body += f'--{b}\r\nContent-Disposition: form-data; name="assetData"; filename="{name}"\r\nContent-Type: image/png\r\n\r\n'.encode() + png(k) + f'\r\n--{b}--\r\n'.encode()
    r = urllib.request.Request(BASE + '/api/assets', data=body, headers={'Authorization': 'Bearer ' + tok, 'Content-Type': 'multipart/form-data; boundary=' + b})
    return json.load(urllib.request.urlopen(r, timeout=60))['id']


post('/auth/admin-sign-up', {'email': MAIL, 'password': PW, 'name': 'Test'})
tok = post('/auth/login', {'email': MAIL, 'password': PW})['accessToken']
os.environ.update(IMMICH_BASE=BASE, IMMICH_KEY=post('/api-keys', {'name': 'test', 'permissions': ['all']}, tok)['secret'],
                  MAINT_DATA=tempfile.mkdtemp(prefix='maint-test-'), MAINT_PORT='5947')
ids = [upload(tok, k + 1, f'img{k + 1:03d} pic.png', f'2010-0{1 + k % 6}-15T12:00:00.000Z') for k in range(12)]
atexit.register(shutil.rmtree, os.environ['MAINT_DATA'], ignore_errors=True)
import immich_api as im, maint, maint_server
ok = n = 0


def check(what, good):
    global ok, n
    n += 1; ok += bool(good)
    print(('ok    ' if good else 'FAIL  ') + what, flush=True)


def refused(what, fn):
    try:
        fn(); check(what, False)
    except maint.Refused:
        check(what, True)


for _ in range(60):       # Immich reads each new file in the background; wait until that is over
    a = im.assets(ids)
    if all((x.get('exifInfo') or {}).get('dateTimeOriginal') and x['width'] for x in a.values()):
        break
    time.sleep(1)
time.sleep(3)
S = lambda **q: [p['id'] for p in maint.search(q)['photos']]
check('all photos found', set(S()) == set(ids))
check('dates are inclusive', set(S(**{'from': '2010-02-15', 'to': '2010-03-15'})) == {ids[k] for k in (1, 2, 7, 8)})
check('words, any of them, case ignored', set(S(words='IMG001|img002')) == set(ids[:2]))
refused('from after to', lambda: S(**{'from': '2011-01-01', 'to': '2010-01-01'}))

# albums
A = '2010 01 Trip'
refused('new album name without a date', lambda: maint.act({'op': 'album_add', 'ids': ids[:3], 'album': 'Trip', 'create': True}))
refused('unknown album without create', lambda: maint.act({'op': 'album_add', 'ids': ids[:3], 'album': A}))
r1 = maint.act({'op': 'album_add', 'ids': ids[:3], 'album': A, 'create': True})
check('album made with 3', len(r1['done']) == 3 and im.album_ids(r1['album']) == set(ids[:3]))
r2 = maint.act({'op': 'album_add', 'ids': ids[2:5], 'album': A})
check('only the 2 new ones added', len(r2['done']) == 2 and r2['skipped'] == 1)
check('in album / not in album / no album', set(S(albums=[r1['album']])) == set(ids[:5]) and set(S(notAlbums=[r1['album']])) == set(ids[5:]) == set(S(filed='none')))
check('catch-all album does not count as filed', set(S(filed='loose', catchall='trip')) == set(ids) and set(S(filed='loose', catchall='people')) == set(ids[5:]))
maint.undo(r2['id'])
check('undo add leaves the one that was there before', im.album_ids(r1['album']) == set(ids[:3]))
r = maint.act({'op': 'album_remove', 'ids': ids[:2], 'album': A})
check('taken out', im.album_ids(r1['album']) == {ids[2]})
maint.undo(r['id'])
check('undo take out', im.album_ids(r1['album']) == set(ids[:3]))
refused('undo twice', lambda: maint.undo(r['id']))

# people: a face on photo 7, the album holds 8 and 9; a second person on 9 only
pid = post('/people', {'name': 'Ann Bee'}, tok)['id']
post('/faces', {'assetId': ids[7], 'personId': pid, 'x': 5, 'y': 5, 'width': 20, 'height': 20, 'imageWidth': 64, 'imageHeight': 64}, tok)
pa = maint.act({'op': 'album_add', 'ids': ids[8:10], 'album': 'People - Ann Bee', 'create': True, 'anyname': True})
pb = maint.act({'op': 'album_add', 'ids': ids[9:11], 'album': 'People - Carl', 'create': True, 'anyname': True})
check('person = faces and People album', set(S(people=['Ann Bee'])) == set(ids[7:10]))
check('two people together / either one', S(people=['ann bee', 'Carl']) == [ids[9]] and set(S(people=['Ann Bee', 'Carl'], peopleAny=True)) == set(ids[7:11]))
check('person with a word, with a date', S(people=['Ann Bee'], words='img009') == [ids[8]] and S(people=['Ann Bee'], **{'from': '2010-02-01', 'to': '2010-02-28'}) == [ids[7]])
check('without a person', set(S(notPeople=['Ann Bee'])) == set(ids) - set(ids[7:10]))
refused('unknown person', lambda: S(people=['Nobody']))
for x in (pa, pb):
    maint.undo(x['id'])

# trash
r = maint.act({'op': 'trash', 'ids': ids[:2]})
check('in the trash, not deleted', all(x and x['isTrashed'] for x in im.assets(ids[:2]).values()))
check('trashed photos are not found', set(S()) == set(ids[2:]))
check('trashed photos are not counted in albums', im.album_ids(r1['album']) == {ids[2]})
refused('no change to trashed photos', lambda: maint.act({'op': 'date', 'ids': ids[:1], 'date': '2001-01-01'}))
maint.undo(r['id'])
check('undo trash, album kept', set(S()) == set(ids) and im.album_ids(r1['album']) == set(ids[:3]))

# descriptions
r = maint.act({'op': 'describe', 'ids': ids[:2], 'text': 'first', 'how': 'replace'})
r = maint.act({'op': 'describe', 'ids': ids[:3], 'text': 'second', 'how': 'append'})
check('no description', set(S(blank=True)) == set(ids[3:]) and S(blank=True, words='img004') == [ids[3]])
D = lambda: [maint.text_of(x) for x in im.assets(ids[:3]).values()]
check('added to the end', D() == ['first\nsecond', 'first\nsecond', 'second'])
im.describe([ids[1]], 'changed by hand'); im.settle([ids[1]], lambda i, a: maint.text_of(a) == 'changed by hand')
m = maint.undo(r['id'])['msg']
check('undo keeps a later change: ' + m, D() == ['first', 'changed by hand', ''])

# dates: one move crossing summer time, one photo with a time zone of its own
im.set_times({ids[3]: ['2010-04-15T23:30:00.000', -300]}); im.settle([ids[3]], lambda i, a: maint.clock(a)[1] == -300)
T = lambda: [maint.clock(x)[0] for x in im.assets(ids[:4]).values()]
Z = lambda: [maint.clock(x)[1] for x in im.assets(ids[:4]).values()]
z0 = Z()
t0 = T()
r = maint.act({'op': 'date', 'ids': ids[:4], 'date': '1999-07-04'})
check('dated, clock time kept (%s -> %s)' % (t0[0], T()[0]), all(t[:10] == '1999-07-04' for t in T()) and [t[11:] for t in T()] == [t[11:] for t in t0])
maint.undo(r['id'])
check('undo date, time zone too', T() == t0 and Z() == z0)
check('undo empty new album removes it', 'gone too' in maint.undo(r1['id'])['msg'] and not im.album_list())

# a change cut off halfway: the log has a start and no end
maint.log(step='start', id='cut', t='now', op='trash', ids=[ids[5]], what='cut off'); im.trash([ids[5]])
im.settle([ids[5]], lambda i, a: a['isTrashed'])
check('unfinished change shows and can be undone', maint.history()[0]['state'] == 'unfinished' and maint.undo('cut') and ids[5] in S())

# lists
L = json.dumps({'title': 'Tést list', 'groups': [{'name': 'g', 'photos': [{'id': ids[0], 'note': 'x', 'tick': True}, ids[1], str(uuid.uuid4())]}]})
p = subprocess.run([sys.executable, 'maint_list.py', '-'], input=L, text=True, capture_output=True)
check('list handed over: ' + p.stdout.strip(), p.stdout.strip().endswith('#list=test-list'))
l = maint.open_list('test-list')
check('list opens, missing photo counted', l['gone'] == 1 and l['photos'][0]['tick'] and l['photos'][0]['why'] == ['x'])
refused('no way out of the list folder', lambda: maint.open_list('../sessions'))

# the web side
threading.Thread(target=lambda: maint_server.ThreadingHTTPServer(('127.0.0.1', 5947), maint_server.H).serve_forever(), daemon=True).start()
time.sleep(.3)


def web(method, path, body=None, **h):
    c = http.client.HTTPConnection('127.0.0.1', 5947, timeout=60)
    c.request(method, path, None if body is None else json.dumps(body), h)
    r = c.getresponse(); d = r.read()
    return r.status, d, r.getheader('Set-Cookie')


X = {'X-Maint': '1'}
check('nothing without a login', [web('GET', p)[0] for p in ('/start', '/history', '/thumb/' + ids[0])] == [401] * 3 and web('POST', '/act', {'op': 'trash', 'ids': ids}, **X)[0] == 401)
check('other host names refused', web('GET', '/', Host='evil.example')[0] == 403)
check('wrong password', web('POST', '/login', {'email': MAIL, 'password': 'no'}, **X)[0] == 401)
post('/admin/users', {'email': 'b@example.com', 'password': PW, 'name': 'B'}, tok)
check('another Immich user is refused', web('POST', '/login', {'email': 'b@example.com', 'password': PW}, **X)[0] == 401)
st, _, ck = web('POST', '/login', {'email': MAIL, 'password': PW}, **X)
C = {'Cookie': (ck or '').split(';')[0]}
check('login', st == 200 and 'HttpOnly' in ck and 'SameSite=Strict' in ck)
check('start and picture', web('GET', '/start', **C)[0] == 200 and web('GET', '/thumb/' + ids[0], **C)[0] == 200)
check('changes need the page header', web('POST', '/act', {'op': 'trash', 'ids': ids}, **C)[0] == 403)
check('bad request says why', web('POST', '/act', {'op': 'trash', 'ids': ['x']}, **C, **X)[0] == 400)
check('log out', web('POST', '/logout', {}, **C, **X)[0] == 200 and web('GET', '/start', **C)[0] == 401)
print(f'{ok} of {n} passed')
if '--stay' in sys.argv:
    print('page: http://127.0.0.1:5947  data', os.environ['MAINT_DATA'], flush=True); time.sleep(900)
sys.exit(ok != n)
