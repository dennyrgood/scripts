#!/usr/bin/env python3
"""Image Maint: search the Immich library, tick photos on a contact sheet, and act on them. See README.md.

Port 5047, on 127.0.0.1 and this Mac's Tailscale address only. Log in with the Immich account that owns the API key.
Run by the LaunchAgent com.dennis.image-maint on FleetDev; http://fd.ldmathes.cc:5047"""
import hashlib, ipaddress, json, os, re, secrets, socket, subprocess, sys, threading, time, traceback
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit
import immich_api as im
import maint

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get('MAINT_PORT', '5047'))
NAMES = {'fd.ldmathes.cc', 'fd', 'fleetdev', 'localhost', '127.0.0.1', socket.gethostname().lower()}
SESS, DAYS = maint.DATA + '/sessions.json', 90
SL, LOGIN = threading.Lock(), threading.Lock()


def sessions():
    try:
        return {k: v for k, v in json.load(open(SESS)).items() if v > time.time()}
    except (OSError, ValueError):
        return {}


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def save_sessions(s):
    with open(os.open(SESS + '.tmp', os.O_CREAT | os.O_TRUNC | os.O_WRONLY, 0o600), 'w') as f:
        json.dump(s, f)
    os.replace(SESS + '.tmp', SESS)


class H(BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype='application/json', cache=False, cookie=None):
        if not isinstance(body, bytes):
            body = (body if isinstance(body, str) else json.dumps(body)).encode()
        self.send_response(code)
        for k, v in (('Content-Type', ctype), ('Content-Length', str(len(body))), ('Referrer-Policy', 'no-referrer'),
                     ('X-Content-Type-Options', 'nosniff'), ('X-Frame-Options', 'DENY'),
                     ('Cache-Control', 'private, max-age=86400' if cache else 'no-store')):
            self.send_header(k, v)
        if cookie:
            self.send_header('Set-Cookie', cookie)
        self.end_headers()
        self.wfile.write(body)

    def token(self):
        c = SimpleCookie(self.headers.get('Cookie') or '').get('maint')
        return c.value if c else ''

    def host_ok(self):       # refuses other names, so a web page cannot get in through DNS rebinding
        host = (self.headers.get('Host') or '').rsplit(':', 1)[0].lower()
        return host in NAMES or host == self.server.server_address[0]

    def handle_any(self, body):
        if not self.host_ok():
            return self.send(403, {'error': 'wrong host name'})
        u = urlsplit(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        try:
            if body is not None and self.headers.get('X-Maint') != '1':
                return self.send(403, {'error': 'forbidden'})
            if u.path == '/' and body is None:
                return self.send(200, open(HERE + '/maint.html', 'rb').read(), 'text/html; charset=utf-8')
            if u.path == '/login' and body is not None:
                return self.login(body)
            if digest(self.token()) not in sessions():
                return self.send(401, {'error': 'log in first'})
            r = self.get(u.path, q) if body is None else self.post(u.path, body)
            if r is not None:
                self.send(200, r)
        except maint.Refused as e:
            self.send(400, {'error': str(e)})
        except im.ImmichError as e:
            self.send(502, {'error': str(e)})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            traceback.print_exc()
            self.send(500, {'error': f'{type(e).__name__}: {e}'})

    def login(self, b):
        with LOGIN:             # one try at a time, a wrong one takes a second
            if not im.login(str(b.get('email') or ''), str(b.get('password') or '')):
                time.sleep(1)
                return self.send(401, {'error': 'Not accepted. Use the Immich account that owns the library.'})
        t = secrets.token_urlsafe(32)
        with SL:
            save_sessions({**sessions(), digest(t): time.time() + DAYS * 86400})
        self.send(200, {'ok': 1}, cookie=f'maint={t}; Path=/; HttpOnly; SameSite=Strict; Max-Age={DAYS * 86400}')

    def get(self, path, q):
        m = re.fullmatch(r'/thumb/([0-9a-f-]{36})', path)
        if m:
            d, t = im.thumb(m[1], 'preview' if q.get('s') == 'p' else 'thumbnail')
            return self.send(200, d, t or 'image/jpeg', cache=True)
        if path == '/start':
            maint.refresh()
            kinds = {'country': 'country', 'state': 'state', 'city': 'city', 'model': 'camera-model'}
            return {'albums': maint.albums(), 'people': sorted(p['name'] for p in maint.everyone().values()), 'immich': im.BASE, 'lists': maint.all_lists(),
                    'suggest': dict(zip(kinds, im.pool(im.suggestions, kinds.values())))}
        if path == '/list':
            return maint.open_list(q.get('name'))
        if path == '/history':
            return maint.history()
        self.send(404, {'error': 'not found'})

    def post(self, path, b):
        if path == '/search':
            return maint.search(b)
        if path == '/act':
            return maint.act(b)
        if path == '/undo':
            return maint.undo(b.get('id'))
        if path == '/reload':
            maint.refresh(force=True)
            return {'albums': maint.albums()}
        if path == '/savelist':
            return {'slug': maint.save_list(b), 'lists': maint.all_lists()}
        if path == '/hidelist':
            maint.hide_list(b.get('name'), b.get('hidden'))
            return {'lists': maint.all_lists()}
        if path == '/logout':
            with SL:
                s = sessions()
                s.pop(digest(self.token()), None)
                save_sessions(s)
            return {'ok': 1}
        self.send(404, {'error': 'not found'})

    def do_GET(self):
        self.handle_any(None)

    def do_POST(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > 8_000_000:
            self.close_connection = True
            return self.send(413, {'error': 'too big'})
        try:
            b = json.loads(self.rfile.read(n) or b'{}')
            assert isinstance(b, dict)
        except (ValueError, AssertionError):
            return self.send(400, {'error': 'bad request'})
        self.handle_any(b)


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
    for a in addrs:
        srv = ThreadingHTTPServer((a, PORT), H)
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f'listening on http://{a}:{PORT}/', flush=True)
    threading.Event().wait()


if __name__ == '__main__':
    main()
