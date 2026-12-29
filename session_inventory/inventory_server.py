#!/usr/bin/env python3
"""Session Inventory: find any past Claude session of the fleet and reopen it. See README.md.

Port 5048, on 127.0.0.1 and this Mac's Tailscale address only, no login. Reads ~/claude-sessions, which find-sessions fills.
Run by the LaunchAgent com.dennis.session-inventory on FleetDev; http://fd.ldmathes.cc:5048"""
import gzip, ipaddress, json, os, re, shlex, socket, subprocess, sys, threading, time, traceback, zipfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
OUT = os.environ.get('CLAUDE_SESSIONS_DIR', os.path.expanduser('~/claude-sessions'))
PORT = int(os.environ.get('INVENTORY_PORT', '5048'))
NIGHTLY = '04:20'
NAMES = {'fd.ldmathes.cc', 'fd', 'fleetdev', 'localhost', '127.0.0.1', socket.gethostname().lower()}
ALIAS = {'FleetDev': 'fd', 'denniss-2nd-macbook-air': 'mb2', 'mathes-mac-mini': 'mmm', 'macminigc': 'mgc', 'workbenchunix': 'wbu',
         'chatworkhorseunix': 'cwhu', 'chatworkhorse': 'cwh', 'imagebeast': 'ib', 'travelbeast': 'tb', 'amsterdamdesktop': 'amsdt',
         'remotews': 'rws', 'surface3-gc': 's3g', 'fleetnas': 'nas', 'spuiraspberry': 'pi400', 'WEB': 'web'}
STOP = set('a an and the of to in on for with we i me my our you it is was were be by at as or from that this where when what which who '
           'how find session sessions about did do does'.split())
# Which machines a session is about, from what was written. mb, tb, ib, nas and pi are also ordinary words or units, so these
# count only in lower case and not after a number.
ABOUT = {a: re.compile(rf'(?<![\w-])(?:(?i:{names}){extra})(?![\w-])') for a, names, extra in (
    ('fd', 'fleetdev', r'|(?<![\d ] )fd'), ('mb', 'denniss?-macbook-air|dennissmacbookair', r'|(?<!\d )mb'),
    ('mb2', 'denniss-2nd-macbook-air|denniss2ndmacbookair|mb2', ''), ('mmm', 'mathes-mac-mini|mathesmacmini|mmm', ''),
    ('mgc', 'macminigc|mgc', ''), ('wbu', 'workbenchunix|wbu', ''), ('cwhu', 'chatworkhorseunix|cwhu', ''),
    ('cwh', 'chatworkhorse|cwh', ''), ('ib', 'imagebeast', r'|(?<!\d )ib'), ('tb', 'travelbeast', r'|(?<!\d )tb'),
    ('amsdt', 'amsterdamdesktop|amsdt', ''), ('rws', 'remotews|remote ws|rws', ''), ('s3g', 'surface3-gc|surface3gc|s3g', ''),
    ('nas', 'fleetnas', r'|(?<!\d )nas'), ('pi400', 'spuiraspberry|pi400', ''), ('9046unix', '9046unix|9046', ''))}
ZIP = re.compile(r'(conversations|design_chats|projects|memories|frames|light_metadata|reflections|claude_code_cloud)-000(?: ?\(\d+\))?\.zip')
LOCK = threading.Lock()


class Refused(Exception):
    pass


# ---- the inventory, reloaded whenever INDEX.jsonl changes ----

class Store:
    stamp, recs, by_id, texts = None, [], {}, {}


def activities(r):
    """The model sometimes writes 2026-12-6, or a day outside the session: put those right."""
    lo, hi, out = (r.get('first_ts') or '')[:10], (r.get('last_ts') or '')[:10], []
    for a in r.get('activities') or []:
        m = re.fullmatch(r'(\d{4})-(\d\d?)-(\d\d?)', a.get('date') or '')
        d = f'{m[1]}-{int(m[2]):02}-{int(m[3]):02}' if m else hi
        out.append({'date': min(max(d, lo), hi), 'what': a['what'][:1].upper() + a['what'][1:]})
    return out


def about(r, title):
    """Machines named in the title, summary, keywords or activities, or in at least three typed prompts."""
    said = '\n'.join([title, r.get('summary') or ''] + (r.get('keywords') or []) + [a['what'] for a in r.get('activities') or []])
    typed = [p.split('\n', 1)[1] for p in re.split(r'(?m)^## ', text(r)[0])[1:] if re.match(r'(?:[\d-]+ [\d:]+ )?user\n', p)]
    return [a for a, x in ABOUT.items() if x.search(said) or sum(1 for p in typed if x.search(p)) >= 3]


def days_used(r):
    """On how many days something was typed (local time); web chats carry no dates per message."""
    stamps = set(re.findall(r'(?m)^## (\d{4}-\d\d-\d\d \d\d):\d\d user$', text(r)[0]))
    return len({datetime.strptime(s, '%Y-%m-%d %H').replace(tzinfo=timezone.utc).astimezone().date() for s in stamps})


def load():
    path = OUT + '/INDEX.jsonl'
    with LOCK:
        stamp = os.stat(path).st_mtime_ns
        if stamp != Store.stamp:
            recs = []
            for line in open(path):
                r = json.loads(line)
                if r.get('summary') == '(empty session)' or r.get('summary') == '(empty chat)':
                    continue
                web = r['machine'] == 'WEB'
                summary = re.sub(r'\*\*Conversation [Oo]verview\*\*\s*', '', r.get('summary') or '')
                r['kind'] = 'web' if web else 'gone' if r.get('transcript_gone') else 'cli'
                title = r.get('custom_title') or r.get('ai_title') or (r.get('first_prompt') or '')[:90] or '(untitled)'
                recs.append({'id': r['id'], 'm': ALIAS.get(r['machine'], r['machine']), 'host': r['machine'], 'cwd': None if web else r.get('cwd'),
                             'first': r.get('first_ts') or '', 'last': r.get('last_ts') or '', 'n': r.get('user_turns'),
                             'title': title, 'about': about(r, title), 'days': days_used(r),
                             'named': bool(r.get('custom_title')), 'summary': summary or r.get('first_prompt') or '',
                             'kw': r.get('keywords') or [], 'acts': activities(r), 'also': [ALIAS.get(m, m) for m in r.get('also_on') or []],
                             'kind': r['kind'],
                             'web_gone': bool(r.get('web_gone')), 'status': r.get('status')})
            Store.recs = sorted(recs, key=lambda r: r['last'], reverse=True)
            Store.by_id = {r['id']: r for r in recs}
            Store.stamp = stamp
        return Store.recs


def text_path(r):
    return f"{OUT}/machines/WEB/text/{r['id']}.txt" if r['kind'] == 'web' else f"{OUT}/text/{r['id']}.txt"


def text(r):
    """What was said in a session; (as written, lower case)."""
    p = text_path(r)
    try:
        st = os.stat(p).st_mtime_ns
    except OSError:
        return '', ''
    old = Store.texts.get(r['id'])
    if not old or old[0] != st:
        t = open(p, errors='replace').read()
        old = Store.texts[r['id']] = (st, t, t.lower() if len(t.lower()) == len(t) else re.sub('[A-Z]', lambda m: m[0].lower(), t))
    return old[1], old[2]


# ---- search ----

def stem(w):
    for suf in ('ing', 'ed', 'es', 's'):
        if len(w) > len(suf) + 3 and w.endswith(suf):
            return w[:-len(suf)]
    return w


def terms(q):
    """[(text to look for, exact?)]: "quoted phrases" stay whole, other words match on their stem."""
    out = [(p.lower().strip(), True) for p in re.findall(r'"([^"]+)"', q) if p.strip()]
    words = [w.strip('.,;:!?()\'"').lower() for w in re.sub(r'"[^"]*"?', ' ', q).split()]
    words = [w for w in words if w]
    out += [(stem(w), False) for w in ([w for w in words if w not in STOP] or words)]
    return list(dict.fromkeys(out))


def search(q):
    ts = terms(q)
    rx = [re.compile((r'(?<![a-z0-9])' if t[:1].isalnum() else '') + re.escape(t)) for t, _ in ts]
    found = []
    for r in load():
        fields = ((8, r['title']), (6, ' \n'.join(a['what'] for a in r['acts'])), (4, ' \n'.join(r['kw'])), (3, r['summary']),
                  (3, r['m'] + ' ' + r['host']), (1, r['cwd'] or ''), (9, r['id']))
        fields = [(w, s.lower()) for w, s in fields]
        orig, low = text(r)
        score, hit, only_text = 0, [], []
        for (t, _), x in zip(ts, rx):
            s = sum(w for w, f in fields if t in f and x.search(f))
            m = x.search(low) if t in low else None
            if m:
                s += 1
                if s == 1:
                    only_text.append(m)
            if s:
                score += s
                hit.append(t)
        if hit:
            snips = [' '.join(re.sub(r'(?m)^## .*$', ' / ', orig[max(0, m.start() - 90):m.end() + 110]).split()) for m in only_text[:2]]
            found.append((len(hit), score, r['last'], r['id'], snips))
    best = max((f[0] for f in found), default=0)
    found = sorted((f for f in found if f[0] == best), reverse=True)
    return {'terms': [t for t, _ in ts], 'all': best == len(ts), 'hits': [{'id': f[3], 's': f[4]} for f in found]}




# ---- reopening ----

def reopen_line(r, here):
    """The command that reopens a session: on this Mac, or from any other machine by way of this Mac."""
    return f"{'' if here else 'ssh -t fleetdev repos/scripts/'}resume-session {r['id'][:8]}"


def script(name, body):
    os.makedirs(OUT + '/open', exist_ok=True)
    p = f'{OUT}/open/{name}.command'
    with open(p, 'w') as f:
        f.write('#!/bin/bash\nexport PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"\n' + body + '\n')
    os.chmod(p, 0o700)
    return p


def picked(ids):
    load()
    if not isinstance(ids, list) or not ids or len(ids) > 40:
        raise Refused('tick between 1 and 40 sessions')
    rs = [Store.by_id.get(i) for i in ids]
    if None in rs:
        raise Refused('unknown session; reload the page')
    return rs


def open_sessions(ids, here):
    if not here:
        raise Refused('this only works in a browser on FleetDev; copy the command instead')
    rs = [r for r in picked(ids) if r['kind'] == 'cli']
    if not rs:
        raise Refused('none of these can be reopened in a terminal')
    if len(rs) > 6:
        raise Refused('that would open %d terminal windows; tick at most 6' % len(rs))
    for r in rs:
        subprocess.run(['/usr/bin/open', script(r['id'][:8], f"exec {shlex.quote(REPO + '/resume-session')} {r['id']}")], check=True, timeout=20)
    return {'opened': len(rs)}


def ask(ids, question, here):
    """A new Claude session in ~/claude-sessions that looks into the ticked sessions."""
    rs = picked(ids)
    question = str(question or '').strip()[:2000] or 'Tell me in a few lines each what was done, how it ended and what was left open.'
    prompt = 'About these past sessions (use sessions-grep <id> to look inside them):\n' + \
        '\n'.join(f"- {r['id'][:8]} [{r['m']}] {r['title']}" for r in rs) + '\n\n' + question
    name = time.strftime('ask-%Y%m%d-%H%M%S')
    p = script(name, f'export PATH={shlex.quote(REPO)}:"$PATH"\ncd {shlex.quote(OUT)} && exec claude {shlex.quote(prompt)}')
    if here:
        subprocess.run(['/usr/bin/open', p], check=True, timeout=20)
    return {'command': f'ssh -t fleetdev claude-sessions/open/{name}.command', 'opened': here}


# ---- refresh and web exports ----

class Job:
    proc, started = None, 0


def refresh():
    with LOCK:
        if Job.proc and Job.proc.poll() is None:
            return
        log = open(OUT + '/refresh.log', 'w')
        Job.proc = subprocess.Popen([REPO + '/find-sessions', '--no-launch'], stdin=subprocess.DEVNULL, stdout=log, stderr=log)
        Job.started = time.time()


def status():
    st = json.load(open(OUT + '/STATUS.json'))
    try:
        tail = [x for x in open(OUT + '/refresh.log', errors='replace').read()[-2000:].splitlines() if x.strip()][-1:]
    except OSError:
        tail = []
    running = bool(Job.proc and Job.proc.poll() is None)
    ms = [{'m': ALIAS.get(m, m), 'host': m, 'n': i['records'], 'ok': (i.get('sync') or {}).get('reachable', True),
           'last': (i.get('sync') or {}).get('last_success')} for m, i in st['machines'].items() if m != 'WEB' and not m.startswith('-')]
    web = max((r['last'] for r in load() if r['kind'] == 'web'), default='')
    zips = [os.path.getmtime(f'{OUT}/machines/WEB/{z}') for z in os.listdir(OUT + '/machines/WEB') if re.fullmatch(r'conversations-000.*\.zip', z)]
    return {'at': st['generated_at'], 'machines': ms, 'web': web, 'exported': max(zips, default=0), 'running': running, 'secs': int(time.time() - Job.started) if running else 0,
            'line': tail[0][:160] if tail and running else '', 'failed': bool(Job.proc and Job.proc.poll()), 'stamp': str(Store.stamp)}


def nightly():
    while True:
        time.sleep(45)
        if time.strftime('%H:%M') == NIGHTLY and time.time() - Job.started > 3600:
            refresh()


def save_zip(name, when, stream, n):
    m = ZIP.fullmatch(name)
    if not m:
        raise Refused(f'{name}: not a file from a claude.ai export (expected conversations-000.zip and the like)')
    d = OUT + '/machines/WEB/'
    i = 1
    while os.path.exists(f'{d}{m[1]}-000 ({i}).zip'):
        i += 1
    dest, part = f'{d}{m[1]}-000 ({i}).zip', f'{d}.upload-{threading.get_ident()}'
    with open(part, 'wb') as f:
        while n > 0:
            b = stream.read(min(n, 1 << 20))
            if not b:
                raise Refused('the upload broke off')
            f.write(b)
            n -= len(b)
    if not zipfile.is_zipfile(part):
        raise Refused(f'{name}: not a zip file')
    os.utime(part, (when, when))
    os.rename(part, dest)
    return {'saved': os.path.basename(dest)}


# ---- web server ----

class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype='application/json'):
        if not isinstance(body, bytes):
            body = (body if isinstance(body, str) else json.dumps(body)).encode()
        zipped = len(body) > 2000 and 'gzip' in (self.headers.get('Accept-Encoding') or '')
        if zipped:
            body = gzip.compress(body, 5)
        self.send_response(code)
        for k, v in (('Content-Type', ctype), ('Content-Length', str(len(body))), ('Referrer-Policy', 'no-referrer'), ('Cache-Control', 'no-store'),
                     ('X-Content-Type-Options', 'nosniff'), ('X-Frame-Options', 'DENY')) + ((('Content-Encoding', 'gzip'),) if zipped else ()):
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def here(self):          # is the browser on this Mac?
        return self.client_address[0] in ('127.0.0.1', self.server.server_address[0])

    def handle_any(self, post):
        n = int(self.headers.get('Content-Length') or 0)
        host = (self.headers.get('Host') or '').rsplit(':', 1)[0].lower()
        try:
            if host not in NAMES and host != self.server.server_address[0]:     # stops DNS rebinding
                self.close_connection = True
                return self.send(403, {'error': 'wrong host name'})
            u = urlsplit(self.path)
            q = {k: v[0] for k, v in parse_qs(u.query).items()}
            if not post:
                return self.get(u.path, q)
            if self.headers.get('X-Inventory') != '1' or n > 2_000_000_000:     # stops other web pages from posting here
                self.close_connection = True
                return self.send(403, {'error': 'forbidden'})
            if u.path == '/upload':
                return self.send(200, save_zip(q.get('name', ''), float(q.get('when') or time.time()), self.rfile, n))
            b = json.loads(self.rfile.read(min(n, 1_000_000)) or b'{}')
            if u.path == '/open':
                return self.send(200, open_sessions(b.get('ids'), self.here()))
            if u.path == '/ask':
                return self.send(200, ask(b.get('ids'), b.get('question'), self.here()))
            if u.path == '/refresh':
                refresh()
                return self.send(200, status())
            self.send(404, {'error': 'not found'})
        except Refused as e:
            self.close_connection = True
            self.send(400, {'error': str(e)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            self.close_connection = True
            self.send(500, {'error': f'{type(e).__name__}: {e}'})

    def get(self, path, q):
        if path == '/':
            return self.send(200, open(HERE + '/inventory.html', 'rb').read(), 'text/html; charset=utf-8')
        if path == '/data':
            return self.send(200, {'here': self.here(), 'recs': load(), 'status': status()})
        if path == '/status':
            return self.send(200, status())
        if path == '/search':
            return self.send(200, search(q.get('q', '')[:300]))
        if path == '/text':
            load()
            r = Store.by_id.get(q.get('id'))
            return self.send(200, text(r)[0] if r else '', 'text/plain; charset=utf-8')
        self.send(404, {'error': 'not found'})

    def do_GET(self):
        self.handle_any(False)

    def do_POST(self):
        self.handle_any(True)


def tailscale_ip():
    # Read the interfaces: the Tailscale app's command line fails when started by launchd.
    out = subprocess.run(['/sbin/ifconfig'], capture_output=True, text=True, timeout=10).stdout
    for a in re.findall(r'inet (\d+\.\d+\.\d+\.\d+)', out):
        if ipaddress.ip_address(a) in ipaddress.ip_network('100.64.0.0/10'):
            return a


def main():
    addrs = ['127.0.0.1']
    if '--local' not in sys.argv:
        while not (ip := tailscale_ip()):       # at login Tailscale may not be up yet
            time.sleep(10)
        addrs.append(ip)
        threading.Thread(target=nightly, daemon=True).start()
    for a in addrs:
        srv = ThreadingHTTPServer((a, PORT), H)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f'listening on http://{a}:{PORT}/', flush=True)
    search('warm up')       # read every text once, so the first search is quick
    threading.Event().wait()


if __name__ == '__main__':
    main()
