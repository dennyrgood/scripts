"""Image Maint's own rules: searching, changing photos, the change log and undo, and lists handed over by Claude."""
import datetime, itertools, json, os, re, threading, time, unicodedata
import immich_api as im

DATA = os.path.expanduser(os.environ.get('MAINT_DATA', '~/.local/share/immich-maint'))
LISTS, LOG = DATA + '/lists', DATA + '/changes.jsonl'
MAX_SHOWN, MAX_CHANGE = 20000, 5000
NAME_OK = re.compile(r'^\d{4} \d{2}( \d{2})? \S')
SLUG = re.compile(r'[a-z0-9][a-z0-9-]{0,80}')
WRITE, CACHE = threading.Lock(), threading.Lock()
ALB, SEEN = {}, {}       # album id -> {id, name, n, ids}; album id -> what it looked like when it was read
STK = {}                 # photo id -> {id, n, cover}
os.makedirs(LISTS, mode=0o700, exist_ok=True)


class Refused(Exception):
    """A request that was turned down before anything changed."""


# ---- albums and stacks, kept in memory and refreshed when Immich reports a change
def refresh(force=False):
    with CACHE:
        now = im.album_list()
        mark = {a['id']: (a['albumName'], a['assetCount'], a['updatedAt'], a.get('lastModifiedAssetTimestamp')) for a in now}
        todo = [a for a in now if force or SEEN.get(a['id']) != mark[a['id']]]
        for a, ids in zip(todo, im.pool(lambda a: im.album_ids(a['id']), todo)):
            ALB[a['id']] = {'id': a['id'], 'name': a['albumName'], 'n': len(ids), 'ids': ids}
            SEEN[a['id']] = mark[a['id']]
        for gone in set(ALB) - set(mark):
            ALB.pop(gone), SEEN.pop(gone, None)
        stk = {}
        for s in im.stacks():
            m = [a['id'] for a in s['assets'] if not a.get('isTrashed')]
            if len(m) > 1:
                stk.update({i: {'id': s['id'], 'n': len(m), 'cover': i == s['primaryAssetId']} for i in m})
        STK.clear(), STK.update(stk)


def albums():
    return sorted(({k: a[k] for k in ('id', 'name', 'n')} for a in list(ALB.values())), key=lambda a: a['name'])


def words(v):
    return [w.strip() for w in str(v or '').split('|') if w.strip()]


# ---- search
def day(v):
    try:
        return datetime.date.fromisoformat(v) if v else None
    except ValueError:
        raise Refused(f'"{v}" is not a date')


PEOPLE = 'people - '


def everyone():
    """{lower case name: {name, person ids, album ids}}: Immich's named faces and the "People - NAME" albums, joined by name.
    The albums hold thousands of photos face recognition missed, and the faces a few that are not in the albums yet."""
    out = {}
    for name, kind, i in ([(p['name'], 'person', p['id']) for p in im.people()] +
                          [(a['name'][len(PEOPLE):], 'album', a['id']) for a in list(ALB.values()) if a['name'].lower().startswith(PEOPLE)]):
        name = name.strip()
        out.setdefault(name.lower(), {'name': name, 'person': [], 'album': []})[kind].append(i)
    return out


def who(names):
    known = everyone()
    gone = [n for n in names if n.lower() not in known]
    if gone:
        raise Refused(f'there is no person called "{gone[0]}"')
    return [known[n.lower()] for n in names]


def either(p):
    """The ways a photo can show this person."""
    return [{'person': [i]} for i in p['person']] + [{'album': [i]} for i in p['album']]


def build_filter(q):
    f = {'visibility': im.SHOWN if q.get('archive') else {'eq': 'timeline'}}
    for k in ('country', 'state', 'city', 'model'):
        if q.get(k):
            f[k] = {'eq': q[k]}
    if q.get('type') in ('IMAGE', 'VIDEO'):
        f['type'] = {'eq': q['type']}
    if q.get('blank'):
        f['description'] = {'eq': ''}       # Immich stores no description as empty text, never as null
    if q.get('fav'):
        f['isFavorite'] = {'eq': True}
    alb = {}
    if q.get('albums'):
        alb['any'] = q['albums']
    out = list(q.get('notAlbums') or [])
    if q.get('notPeople'):
        no = who(q['notPeople'])
        out += [i for p in no for i in p['album']]
        faces = [i for p in no for i in p['person']]
        if faces:
            f['personIds'] = {'none': faces}
    if q.get('filed') == 'none':
        f['hasAlbums'] = {'eq': False}
    elif q.get('filed') == 'loose':       # in no album except the catch-all ones
        skip = [w.lower() for w in words(q.get('catchall'))]
        out += [a['id'] for a in list(ALB.values()) if not any(w in a['name'].lower() for w in skip)]
    if out:
        alb['none'] = out
    if alb:
        f['albumIds'] = alb
    a, b = day(q.get('from')), day(q.get('to'))
    if a and b and a > b:
        raise Refused('the "from" date is after the "to" date')
    if a or b:        # Immich compares in UTC: ask for a day extra on both sides, keep() then uses the photo's own clock
        f['takenAt'] = {}
        if a:
            f['takenAt']['gte'] = f'{a - datetime.timedelta(days=1)}T00:00:00.000Z'
        if b:
            f['takenAt']['lt'] = f'{b + datetime.timedelta(days=2)}T00:00:00.000Z'
    # Immich takes one list of alternatives, so write out every combination of (this person, that person, a word)
    seen = [either(p) for p in who(q.get('people') or [])]
    if q.get('peopleAny') and seen:
        seen = [sum(seen, [])]
    w = words(q.get('words'))
    if w:
        seen.append([{k: {'like': x}} for x in w for k in ('description', 'originalFileName')])
    if seen:
        n = 1
        for s in seen:
            n *= len(s)
        if n > 400:
            raise Refused('too many people and words at once')
        f['or'] = []
        for combo in itertools.product(*seen):
            b = {}
            for part in combo:
                for k, v in part.items():
                    if k in ('person', 'album'):
                        b.setdefault(k + 'Ids', {'all': []})['all'].extend(v)
                    else:
                        b[k] = v
            f['or'].append(b)
    return f


def keep(a, q):
    d = a['localDateTime'][:10]
    return (not q.get('from') or d >= q['from']) and (not q.get('to') or d <= q['to'])


def member_map(ids):
    want, out = set(ids), {i: [] for i in ids}
    for a in list(ALB.values()):
        for i in want & a['ids']:
            out[i].append(a['id'])
    return out


def pack(items, why=None):
    memb = member_map([a['id'] for a in items])
    out = []
    for a in items:
        x = a.get('exifInfo') or {}
        p = {'id': a['id'], 't': a['localDateTime'][:19], 'fn': a['originalFileName'], 'desc': x.get('description') or '',
             'place': ', '.join(v for v in (x.get('city'), x.get('country')) if v), 'albums': memb[a['id']]}
        if a['type'] == 'VIDEO':
            p['video'] = 1
        if a.get('isFavorite'):
            p['fav'] = 1
        if a.get('isTrashed'):
            p['trashed'] = 1
        if a['id'] in STK:
            p['stk'] = STK[a['id']]
        if why:
            p['why'] = why[a['id']]
        out.append(p)
    return out


def merge(found):
    """[(label, items in order)] -> items, best first. A photo found by several searches, or high in one, comes first."""
    score, why, item = {}, {}, {}
    for label, items in found:
        for k, a in enumerate(items):
            i = a['id']
            item.setdefault(i, a)
            score[i] = score.get(i, 0) + 1 / (60 + k)
            if label:
                why.setdefault(i, []).append(label)
    order = sorted(item, key=lambda i: -score[i])
    return [item[i] for i in order], {i: why.get(i, []) for i in order}


def search(q):
    """pic and ocr are lists: a photo matching any one entry of a list is shown. Everything else narrows the result,
    pic and ocr together too."""
    refresh()
    flt = build_filter(q)
    pic, ocr = [x for x in q.get('pic') or [] if x.strip()][:40], [x for x in q.get('ocr') or [] if x.strip()][:60]
    n = min(max(int(q.get('top') or 200), 1), 1000)
    like = [i for i in q.get('like') or [] if im.UUID.fullmatch(i)][:25]
    cut = False
    if like:
        found = im.pool(lambda i: ('', im.smart(flt, n, asset=i)), like, 4)
        found = [(lab, [a for a in items if a['id'] not in like]) for lab, items in found]
    elif pic or ocr:
        jobs = list(itertools.product(ocr or [''], pic or ['']))
        if len(jobs) > 80:
            raise Refused('too many texts and descriptions at once')

        def run(j):
            t, look = j[0].strip(), j[1].strip()
            g = {**flt, 'ocr': {'matches': t}} if t else flt
            label = '; '.join(x for x in (t and 'text: ' + t, look and 'looks like: ' + look) if x)
            if look:
                return label, im.smart(g, n, query=look), False
            return label, *im.find(g, MAX_SHOWN)
        res = im.pool(run, jobs, 4)
        cut = any(r[2] for r in res)
        found = [r[:2] for r in res]
    else:
        items, cut = im.find(flt, MAX_SHOWN)
        found = [('', items)]
    items, why = merge(found)
    items = [a for a in items if keep(a, q)]
    if like:
        items = items[:n]
    return {'photos': pack(items, why), 'cut': cut, 'ranked': bool(pic or ocr or like)}


# ---- the change log. A line "start" is written before Immich is touched, "end" after the result was read back.
def log(**k):
    with open(os.open(LOG, os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600), 'a') as f:
        f.write(json.dumps(k) + '\n')
        f.flush()
        os.fsync(f.fileno())


def entries():
    out = {}
    if os.path.exists(LOG):
        for line in open(LOG):
            try:
                r = json.loads(line)
            except ValueError:      # a line cut off by a crash
                continue
            if r['step'] == 'start':
                out[r['id']] = {**r, 'state': 'unfinished'}
            elif r['id'] in out:
                out[r['id']].update({k: v for k, v in r.items() if k not in ('step', 'id', 't')})
                if r['step'] == 'undone':
                    out[r['id']]['state'] = 'undone'
    return out


def history(n=60):
    keys = ('id', 't', 'what', 'state', 'ok', 'failed', 'undo_note')
    return [{k: e.get(k) for k in keys} for e in list(entries().values())[::-1][:n]]


def text_of(a):
    return (a.get('exifInfo') or {}).get('description') or ''


def clean_ids(ids):
    if not isinstance(ids, list) or not ids or any(not isinstance(i, str) or not im.UUID.fullmatch(i) for i in ids):
        raise Refused('no photos, or bad photo ids')
    ids = list(dict.fromkeys(ids))
    if len(ids) > MAX_CHANGE:
        raise Refused(f'at most {MAX_CHANGE} photos in one go')
    return ids


def present(ids):
    now = im.assets(ids)
    bad = [i for i in ids if not now[i] or now[i]['isTrashed']]
    if bad:
        raise Refused(f'{len(bad)} of these photos are in the trash or gone; search again first')
    return now


def set_members(aid, ids, inside):
    (im.album_put if inside else im.album_take)(aid, ids)
    after = im.album_ids(aid)
    with CACHE:
        if aid in ALB:
            ALB[aid].update(ids=after, n=len(after))
    return [i for i in ids if (i in after) == inside]


def clock(a):
    """[local time as Immich shows it, minutes ahead of UTC]"""
    f = lambda k: datetime.datetime.fromisoformat(a[k][:19])
    return [a['localDateTime'][:23], round((f('localDateTime') - f('fileCreatedAt')).total_seconds() / 60)]


def act(body):
    op, ids = body.get('op'), clean_ids(body.get('ids'))
    n = f'{len(ids)} photo' + ('s' if len(ids) != 1 else '')
    with WRITE:
        rec = {'step': 'start', 'id': f'{time.strftime("%Y%m%d-%H%M%S")}-{time.time_ns() % 10 ** 6:06d}',
               't': time.strftime('%Y-%m-%d %H:%M'), 'op': op}
        if op in ('album_add', 'album_remove'):
            present(ids) if op == 'album_add' else None
            name = str(body.get('album') or '').strip()
            hits = [a for a in im.album_list() if a['albumName'] == name]
            if len(hits) > 1:
                raise Refused('two albums have exactly that name')
            if not hits and op == 'album_remove':
                raise Refused('there is no album with that name')
            if not hits and not body.get('create'):
                raise Refused('that album no longer exists; reload the page')
            if hits and body.get('create'):
                raise Refused('an album with that name exists by now; pick it from the list')
            if not hits and not NAME_OK.match(name) and not body.get('anyname'):
                raise Refused('a new album name starts with YYYY MM or YYYY MM DD, then a title')
            aid = hits[0]['id'] if hits else im.album_create(name)
            before = im.album_ids(aid)
            inside = op == 'album_add'
            todo = [i for i in ids if (i in before) != inside]
            what = f'Added {len(todo)} to' if inside else f'Took {len(todo)} out of'
            rec.update(ids=todo, album=aid, name=name, created=not hits, what=f'{what} "{name}"' + ('' if hits else ' (new album)'))
            if not todo:
                raise Refused('all of them are already in that album' if inside else 'none of them are in that album')
            log(**rec)
            ok = set_members(aid, todo, inside)
            changed = {}
            refresh()
        elif op == 'date':
            target = day(body.get('date'))
            if not target or not 1800 <= target.year <= datetime.date.today().year:
                raise Refused('that date is not possible')
            now = present(ids)
            before = {i: clock(now[i]) for i in ids}
            after = {i: [f'{target}{t[10:]}', off] for i, (t, off) in before.items() if t[:10] != str(target)}
            todo = list(after)
            if not todo:
                raise Refused('they all have that date already')
            rec.update(ids=todo, before={i: before[i] for i in todo}, after=after, what=f'Dated {len(todo)} to {target}')
            log(**rec)
            im.set_times(after)
            _, bad = im.settle(todo, lambda i, a: clock(a) == after[i])
            ok = [i for i in todo if i not in bad]
            changed = {i: {'t': after[i][0][:19]} for i in ok}
        elif op == 'describe':
            text, how = str(body.get('text') or '').strip(), body.get('how')
            if how not in ('replace', 'append') or (how == 'append' and not text) or len(text) > 4000:
                raise Refused('nothing to write')
            now = present(ids)
            before = {i: text_of(now[i]) for i in ids}
            after = {i: text if how == 'replace' or not before[i] else before[i] + '\n' + text for i in ids}
            todo = [i for i in ids if after[i] != before[i]]
            if not todo:
                raise Refused('they all have that description already')
            rec.update(ids=todo, before={i: before[i] for i in todo}, after={i: after[i] for i in todo},
                       what=('Set' if how == 'replace' else 'Added to') + f' the description of {len(todo)}: "{text[:60]}"')
            log(**rec)
            write_text({i: after[i] for i in todo})
            got, bad = im.settle(todo, lambda i, a: text_of(a) == after[i])
            ok = [i for i in todo if i not in bad]
            changed = {i: {'desc': after[i]} for i in ok}
        elif op == 'trash':
            present(ids)
            todo = ids
            rec.update(ids=ids, what=f'Moved {n} to the Immich trash')
            log(**rec)
            im.trash(ids)
            got, bad = im.settle(ids, lambda i, a: a['isTrashed'])
            ok = [i for i in ids if i not in bad]
            changed = {}
            refresh()
        else:
            raise Refused('unknown action')
        end = {'state': 'done' if len(ok) == len(todo) else 'partly', 'ok': len(ok), 'failed': [i for i in todo if i not in ok]}
        log(step='end', id=rec['id'], t=rec['t'], **end)
        return {'id': rec['id'], 'what': rec['what'], 'done': ok, 'failed': len(end['failed']), 'skipped': len(ids) - len(todo),
                'changed': changed, 'albums': albums(), 'album': rec.get('album')}


def write_text(texts):
    same = {}
    for i, t in texts.items():
        same.setdefault(t, []).append(i)
    for t, ids in same.items():
        im.describe(ids, t)


def undo(eid):
    """Put one change back. A photo that was changed again afterwards is left as it is now, and counted."""
    with WRITE:
        e = entries().get(eid)
        if not e or e['state'] == 'undone':
            raise Refused('nothing to undo there')
        op, ids, note = e['op'], e['ids'], ''
        if op in ('album_add', 'album_remove'):
            if not any(a['id'] == e['album'] for a in im.album_list()):
                raise Refused('that album no longer exists')
            now, inside = im.album_ids(e['album']), op == 'album_remove'
            if inside:
                here = im.assets(ids)
                ids = [i for i in ids if here[i] and not here[i]['isTrashed']]
            todo = [i for i in ids if (i in now) != inside]
            ok = set_members(e['album'], todo, inside) if todo else []
            if e.get('created') and not im.call('GET', '/albums/' + e['album'])['assetCount'] and not im.album_ids(e['album']):
                im.album_delete(e['album'])
                note = 'the new album was empty again, so it is gone too'
        elif op == 'trash':
            now = im.assets(ids)
            todo = [i for i in ids if now[i] and now[i]['isTrashed']]
            if todo:
                im.restore(todo)
            _, bad = im.settle(todo, lambda i, a: not a['isTrashed'])
            ok = [i for i in todo if i not in bad]
        elif op == 'date':
            now = im.assets(ids)
            todo = [i for i in ids if now[i] and clock(now[i]) == e['after'][i]]
            im.set_times({i: e['before'][i] for i in todo})
            _, bad = im.settle(todo, lambda i, a: clock(a) == e['before'][i])
            ok = [i for i in todo if i not in bad]
        else:
            now = im.assets(ids)
            todo = [i for i in ids if now[i] and text_of(now[i]) == e['after'][i]]
            write_text({i: e['before'][i] for i in todo})
            _, bad = im.settle(todo, lambda i, a: text_of(a) == e['before'][i])
            ok = [i for i in todo if i not in bad]
        left = len(e['ids']) - len(todo)
        parts = [f'{len(ok)} put back']
        if left:
            parts.append(f'{left} left alone (changed since, or gone)')
        if len(todo) > len(ok):
            parts.append(f'{len(todo) - len(ok)} did not go back')
        if note:
            parts.append(note)
        msg = '; '.join(parts)
        log(step='undone' if len(ok) == len(todo) else 'undo-failed', id=eid, t=time.strftime('%Y-%m-%d %H:%M'), undo_note=msg)
        refresh()
        return {'msg': msg, 'what': e['what']}


# ---- lists: a set of photos handed over by Claude (or saved from the page), shown with the same buttons
def check_list(d):
    """Returns a clean copy, or raises Refused with what is wrong."""
    if not isinstance(d, dict) or not str(d.get('title') or '').strip():
        raise Refused('a list needs a title')
    groups = d.get('groups') or [{'photos': d.get('photos') or []}]
    out, seen = [], set()
    for g in groups:
        ph = []
        for p in g.get('photos') or []:
            p = {'id': p} if isinstance(p, str) else p
            if not im.UUID.fullmatch(str(p.get('id'))):
                raise Refused(f'bad photo id: {p.get("id")}')
            if p['id'] in seen:
                continue
            seen.add(p['id'])
            ph.append({'id': p['id'], 'note': str(p.get('note') or '')[:500], 'tick': bool(p.get('tick'))})
        if ph:
            out.append({'name': str(g.get('name') or '')[:200], 'note': str(g.get('note') or '')[:1000], 'photos': ph})
    if not seen:
        raise Refused('the list has no photos')
    if len(seen) > MAX_CHANGE:
        raise Refused(f'at most {MAX_CHANGE} photos in a list')
    return {'title': str(d['title']).strip()[:200], 'note': str(d.get('note') or '')[:2000], 'album': str(d.get('album') or '')[:200],
            'made': time.strftime('%Y-%m-%d %H:%M'), 'hidden': False, 'groups': out}


def write_list(slug, d):
    tmp = f'{LISTS}/.{slug}.tmp'
    with open(tmp, 'w') as f:
        json.dump(d, f, indent=1)
    os.replace(tmp, f'{LISTS}/{slug}.json')


def save_list(d):
    d = check_list(d)
    s = unicodedata.normalize('NFKD', d['title']).encode('ascii', 'ignore').decode().lower()
    base = slug = re.sub(r'[^a-z0-9]+', '-', s).strip('-')[:60] or 'list'
    n = 2
    while os.path.exists(f'{LISTS}/{slug}.json'):
        slug, n = f'{base}-{n}', n + 1
    write_list(slug, d)
    return slug


def read_list(slug):
    if not SLUG.fullmatch(slug or '') or not os.path.exists(f'{LISTS}/{slug}.json'):
        raise Refused('there is no list with that name')
    return json.load(open(f'{LISTS}/{slug}.json'))


def all_lists():
    out = []
    for f in os.listdir(LISTS):
        if f.endswith('.json'):
            d = json.load(open(f'{LISTS}/{f}'))
            out.append({'slug': f[:-5], 'title': d['title'], 'made': d['made'], 'hidden': d['hidden'],
                        'n': sum(len(g['photos']) for g in d['groups'])})
    return sorted(out, key=lambda x: x['made'], reverse=True)


def open_list(slug):
    d = read_list(slug)
    refresh()
    ids = [p['id'] for g in d['groups'] for p in g['photos']]
    got = im.assets(ids)
    ph = {p['id']: p for p in pack([a for a in got.values() if a and a.get('visibility') in im.SHOWN['in']])}
    groups, photos = [], []
    for g in d['groups']:
        here = [p for p in g['photos'] if p['id'] in ph and not ph[p['id']].get('trashed')]
        groups.append({'name': g['name'], 'note': g['note'], 'ids': [p['id'] for p in here]})
        for p in here:
            photos.append({**ph[p['id']], 'why': [p['note']] if p['note'] else [], 'tick': p['tick']})
    return {'title': d['title'], 'note': d['note'], 'album': d['album'], 'hidden': d['hidden'], 'groups': groups, 'photos': photos,
            'gone': len(ids) - len(photos)}


def hide_list(slug, hidden):
    d = read_list(slug)
    d['hidden'] = bool(hidden)
    write_list(slug, d)
