#!/usr/bin/env python3
"""Local album builder for pre-2000 photos that are in no album.

Serves a page on http://127.0.0.1:8765 (this Mac only). The API key stays in this process.
Reads Immich freely (thumbnails, smart search). WRITES only when you press
"Create album" on a group in the page and confirm: it creates the album (or adds to an
existing album with exactly that name) and logs it to cache/created_albums_pre2000_<ts>.json.
Stop it with Ctrl-C (or kill the process id it prints).
"""
import json, os, sys, time, re, threading, urllib.request, urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
os.chdir(HERE)
BASE = 'http://workbenchunix:2283'
KEY = open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
PORT = 8765
LOCK = threading.Lock()
os.makedirs('cache/thumbs', exist_ok=True)
GROUPS_FILE = 'cache/pre2000_groups.json'


def call(method, path, body=None, raw=False):
    req = urllib.request.Request(BASE + path, method=method,
                                 data=None if body is None else json.dumps(body).encode(),
                                 headers={'x-api-key': KEY, 'Content-Type': 'application/json', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = r.read()
        return d if raw else (json.loads(d) if d else None)


meta = json.load(open('cache/pre2000_meta.json'))
albums_cache = json.load(open('cache/albums.json'))
inalb = set()
for a in albums_cache:
    inalb |= set(a['assetIds'])
memb = {k: [] for k in meta}   # asset id -> names of albums it is in
for a in albums_cache:
    for i in a['assetIds']:
        if i in memb:
            memb[i].append(a['name'])
if os.path.exists(GROUPS_FILE):  # photos already put in Immich albums from this page (cache/albums.json is older)
    for g in json.load(open(GROUPS_FILE)):
        if g.get('done'):
            for i in g['ids']:
                if i in memb and g['name'].strip() not in memb[i]:
                    memb[i].append(g['name'].strip())
print(f'{len(meta)} pre-2000 assets, {sum(1 for k in meta if not memb[k])} in no album')


def build_data():
    days = {}
    for k in meta:
        days.setdefault(meta[k]['t'][:10], []).append(k)
    out = []
    for d in sorted(days):
        ids = sorted(days[d], key=lambda i: (meta[i]['fn'], i))
        out.append({'d': d, 'ids': ids})
    photos = {k: [meta[k]['fn'], meta[k]['desc'] or '', memb[k]] for k in meta}
    names = sorted(a['name'] for a in albums_cache)
    groups = json.load(open(GROUPS_FILE)) if os.path.exists(GROUPS_FILE) else []
    return {'days': out, 'photos': photos, 'albums': names, 'groups': groups}


def search(q):
    hits = []
    for page in range(1, 6):
        r = call('POST', '/api/search/smart', {'query': q, 'takenBefore': '2000-01-01T00:00:00.000Z', 'size': 100, 'page': page})
        items = r['assets']['items']
        hits += [i['id'] for i in items if i['id'] in meta]
        if not r['assets'].get('nextPage'):
            break
        time.sleep(0.1)
    return hits


def create(name, ids, existing_only=False):
    ids = [i for i in dict.fromkeys(ids)]
    bad = [i for i in ids if i not in meta]
    if bad:
        raise ValueError(f'{len(bad)} photos are not known pre-2000 photos; refresh the page')
    name = name.strip()
    existing = [a for a in call('GET', '/api/albums') if a['albumName'] == name]
    if existing_only:
        if len(existing) != 1:
            raise ValueError(f'expected exactly 1 existing album named "{name}", found {len(existing)}')
    elif not re.match(r'^\d{4} \d{2}( \d{2})? ', name):
        raise ValueError('album name must start with YYYY MM or YYYY MM DD')
    if existing:
        aid = existing[0]['id']
        call('PUT', f'/api/albums/{aid}/assets', {'ids': ids})
        mode = 'added to existing'
    else:
        aid = call('POST', '/api/albums', {'albumName': name, 'assetIds': ids})['id']
        mode = 'created'
    back = call('GET', f'/api/albums/{aid}')
    have = {a['id'] for a in back['assets']}
    missing = [i for i in ids if i not in have]
    for i in ids:
        if i in have:
            if name not in memb[i]:
                memb[i].append(name)
    log = {'time': time.strftime('%Y-%m-%d %H:%M:%S'), 'mode': mode, 'albumName': name, 'albumId': aid,
           'requested': len(ids), 'missing_after_readback': len(missing), 'assetIds': ids}
    json.dump(log, open(f'cache/created_albums_pre2000_{time.strftime("%Y%m%d-%H%M%S")}.json', 'w'))
    return {'mode': mode, 'albumId': aid, 'albumCount': len(back['assets']), 'missing': len(missing)}


def thumb(i, size):
    if i not in meta:
        return None
    p = f'cache/thumbs/{i}.img' if size == 'thumbnail' else f'cache/thumbs/{i}.prev'
    if not os.path.exists(p):
        d = call('GET', f'/api/assets/{i}/thumbnail?size={size}', raw=True)
        open(p, 'wb').write(d)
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
        self.send_header('Cache-Control', 'no-store' if ctype != 'image/webp' else 'max-age=86400')
        self.end_headers()
        self.wfile.write(body)

    def host_ok(self):
        return self.headers.get('Host', '') in (f'127.0.0.1:{PORT}', f'localhost:{PORT}')

    def do_GET(self):
        if not self.host_ok():
            return self.send(403, {'error': 'bad host'})
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path == '/':
                return self.send(200, PAGE, 'text/html; charset=utf-8')
            if u.path == '/data':
                with LOCK:
                    return self.send(200, build_data())
            if u.path.startswith('/thumb/'):
                d = thumb(u.path[7:], 'preview' if q.get('s') == ['p'] else 'thumbnail')
                return self.send(404, 'no', 'text/plain') if d is None else self.send(200, d, 'image/webp')
            if u.path == '/search':
                return self.send(200, {'ids': search(q['q'][0])})
        except Exception as e:
            return self.send(500, {'error': str(e)})
        self.send(404, {'error': 'not found'})

    def do_POST(self):
        if not self.host_ok() or self.headers.get('X-Builder') != '1':
            return self.send(403, {'error': 'forbidden'})
        n = int(self.headers.get('Content-Length', 0))
        body = json.loads(self.rfile.read(n) or b'{}')
        try:
            if self.path == '/groups':
                json.dump(body, open(GROUPS_FILE, 'w'))
                return self.send(200, {'ok': True})
            if self.path == '/create':
                with LOCK:
                    return self.send(200, create(body['name'], body['ids'], bool(body.get('existing'))))
        except urllib.error.HTTPError as e:
            return self.send(500, {'error': f'Immich HTTP {e.code}'})
        except Exception as e:
            return self.send(400, {'error': str(e)})
        self.send(404, {'error': 'not found'})


PAGE = r'''<!DOCTYPE html><html><head><meta charset="utf-8"><title>Pre-2000 album builder</title>
<style>
body{font:14px -apple-system,sans-serif;margin:0;background:#1b1b1f;color:#e6e6e6}
#top{position:sticky;top:0;z-index:5;background:#2a2a30;padding:8px 12px;display:flex;gap:10px;align-items:center;flex-wrap:wrap;border-bottom:1px solid #444}
#main{display:flex}#days{flex:1;padding:8px 12px;min-width:0}#side{width:340px;position:sticky;top:48px;align-self:flex-start;max-height:calc(100vh - 48px);overflow:auto;background:#24242a;padding:10px;border-left:1px solid #444}
input,select,button{font:inherit;padding:4px 8px;background:#3a3a42;color:#eee;border:1px solid #555;border-radius:4px}button{cursor:pointer}button:hover{background:#4a4a55}
.day{border-bottom:1px solid #333;padding:6px 0}.dh{cursor:pointer;display:flex;gap:10px;align-items:baseline}.dh b{font-size:15px}.dim{color:#999}.warn{color:#e8b04a}
.grid{display:flex;flex-wrap:wrap;gap:4px;margin:6px 0}
.ph{position:relative;width:120px;height:120px;background:#000;cursor:pointer;border:3px solid transparent;box-sizing:border-box}.ph img{width:100%;height:100%;object-fit:cover;display:block}
.ph.sel{border-color:#4aa3ff}.ph.hit{outline:2px solid #ffd54a}.ph .b{position:absolute;left:0;bottom:0;right:0;font-size:10px;padding:1px 3px;background:#000a;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.ph .g{position:absolute;top:0;left:0;font-size:11px;padding:1px 4px;color:#000;font-weight:bold}.ph.ing{opacity:.45}
.grp{border:1px solid #555;border-radius:6px;padding:6px;margin:8px 0;background:#2d2d35}.grp.done{opacity:.6}.grp input[type=text]{width:100%;box-sizing:border-box}
.chip{display:inline-block;padding:0 6px;border-radius:8px;color:#000;font-weight:bold;margin-right:4px}
#lb{position:fixed;inset:0;background:#000d;display:none;align-items:center;justify-content:center;z-index:20}#lb img{max-width:92vw;max-height:92vh}
.sm{font-size:12px}
.ph .al{position:absolute;left:0;right:0;bottom:15px;font-size:10px;padding:1px 3px;background:#1d7a4dcc;color:#fff;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.plus{position:absolute;top:2px;right:2px;width:24px;height:24px;border-radius:12px;background:#4aa3ffee;color:#000;font-weight:bold;font-size:18px;text-align:center;line-height:23px;cursor:pointer}.plus:hover{background:#fff}
</style></head><body>
<div id="top">
 <b>Pre-2000 album builder</b>
 <input id="q" placeholder="find with image search, e.g. camping" size="26"><button id="sq">Highlight matches</button><label class="sm"><input type="checkbox" id="onlyhits"> only matches</label><label class="sm"><input type="checkbox" id="incl"> also show photos already in albums</label><span id="qs" class="sm dim"></span>
 <select id="view"><option value="all">view: all thumbnails</option><option value="day">view: by day (click to expand)</option></select>
 <select id="sort"><option value="d">sort: date</option><option value="n">sort: most photos</option></select>
 <input id="filt" placeholder="filter days e.g. 1997-05" size="14">
 <span id="stat" class="sm dim"></span>
</div>
<div id="main"><div id="days"></div>
<div id="side"><div><b>Selected:</b> <span id="nsel">0</span> <button id="clr">clear</button></div>
 <div style="margin:6px 0"><input id="afilt" placeholder="find an existing album to add to..." style="width:100%;box-sizing:border-box;margin-bottom:4px"><select id="tgt" style="width:100%"></select></div>
 <button id="mk" style="width:100%">Put selection in group</button>
 <p class="sm dim">Click photo = select. Shift-click = range in that day. Double-click = enlarge. Yellow outline = image-search match. A photo can be in one group only.</p>
 <div id="groups"></div></div></div>
<div id="lb"><img id="lbi"></div>
<script>
const COL=['#7fd1ff','#ffb27f','#9fe28a','#e79bf0','#ffe27f','#8fa8ff','#ff9b9b','#7fe8c8'];
let D,groups=[],sel=new Set(),hits=new Set(),open_=new Set(),last=null,cur=null;
const $=s=>document.querySelector(s);
const api=(p,b)=>fetch(p,b?{method:'POST',headers:{'X-Builder':'1','Content-Type':'application/json'},body:JSON.stringify(b)}:{}).then(r=>r.json());
const gof={};  // id -> group index
function rebuildGof(){for(const k in gof)delete gof[k];groups.forEach((g,i)=>g.ids.forEach(id=>gof[id]=i))}
function save(){api('/groups',groups)}
async function init(){D=await api('/data');groups=D.groups;rebuildGof();render();renderGroups()}
function dayName(d){return d}
function render(){
 const f=$('#filt').value.trim();let days=D.days.map(x=>({d:x.d,ids:x.ids.filter(vis)})).filter(x=>x.ids.length&&(!f||x.d.startsWith(f)));
 if($('#sort').value=='n')days=[...days].sort((a,b)=>b.ids.length-a.ids.length);
 const oh=$('#onlyhits').checked;
 $('#stat').textContent=days.length+' days, '+days.reduce((s,x)=>s+x.ids.length,0)+' photos in no album';
 $('#days').innerHTML=days.map(x=>{
  const nh=x.ids.filter(i=>hits.has(i)).length,ing=x.ids.filter(i=>i in gof).length;
  const first=x.d.endsWith('-01')?' <span class="warn">1st of month: date probably unknown</span>':'';
  const o=open_.has(x.d)||$('#view').value=='all';
  let body='';
  if(o){const ids=oh&&hits.size?x.ids.filter(i=>hits.has(i)):x.ids;
   body='<div class="grid">'+ids.map(i=>ph(i)).join('')+'</div><button onclick="selDay(\''+x.d+'\')">select all'+(hits.size?'':'')+'</button> '+(hits.size?'<button onclick="selHits(\''+x.d+'\')">select matches</button> ':'')+'<button onclick="open_.delete(\''+x.d+'\');render()">collapse</button>'}
  return '<div class="day"><div class="dh" onclick="tog(\''+x.d+'\')"><b>'+x.d+'</b><span>'+x.ids.length+' photos</span>'+(nh?'<span style="color:#ffd54a">'+nh+' match</span>':'')+(ing?'<span class="dim">'+ing+' grouped</span>':'')+first+'</div>'+body+'</div>'}).join('');
}
function ph(i){const g=gof[i],c=g!==undefined?COL[g%COL.length]:'';
 return '<div class="ph'+(sel.has(i)?' sel':'')+(hits.has(i)?' hit':'')+(g!==undefined?' ing':'')+'" title="'+(D.photos[i][2].length?'Already in: '+esc(D.photos[i][2].join(' | ')):'In no album')+'" data-i="'+i+'" onclick="clk(event,\''+i+'\')" ondblclick="zoom(\''+i+'\')"><img loading="lazy" src="/thumb/'+i+'">'+(g!==undefined?'<span class="g" style="background:'+c+'">'+(g+1)+'</span>':'')+(g===undefined?'<span class="plus" title="add this photo to the group chosen at right" onclick="plus(event,\''+i+'\')">+</span>':'')+(D.photos[i][2].length?'<span class="al">in '+(D.photos[i][2].length>1?D.photos[i][2].length+' albums: ':'')+esc(D.photos[i][2][0])+'</span>':'')+'<span class="b">'+esc(D.photos[i][1]||D.photos[i][0])+'</span></div>'}
function esc(s){return s.replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
function tog(d){open_.has(d)?open_.delete(d):open_.add(d);render()}
function vis(i){return $('#incl').checked||D.photos[i][2].length==0}
function dayOf(i){return D.days.find(x=>x.ids.includes(i))}
function clk(e,i){
 if(i in gof)return;const day=dayOf(i);if(!day)return;
 if(e.shiftKey&&last&&last.d==day.d){const a=day.ids.indexOf(last.i),b=day.ids.indexOf(i);for(let k=Math.min(a,b);k<=Math.max(a,b);k++)sel.add(day.ids[k])}
 else{sel.has(i)?sel.delete(i):sel.add(i)}
 last={d:day.d,i};upd()}
function upd(){$('#nsel').textContent=sel.size;document.querySelectorAll('.ph').forEach(el=>el.classList.toggle('sel',sel.has(el.dataset.i)))}
function selDay(d){dayIds(d).forEach(i=>{if(!(i in gof))sel.add(i)});upd()}
function selHits(d){dayIds(d).forEach(i=>{if(hits.has(i)&&!(i in gof))sel.add(i)});upd()}
function dayIds(d){return D.days.find(x=>x.d==d).ids.filter(vis)}
$('#clr').onclick=()=>{sel.clear();upd()};
function zoom(i){$('#lbi').src='/thumb/'+i+'?s=p';$('#lb').style.display='flex'}
$('#lb').onclick=()=>$('#lb').style.display='none';
document.onkeydown=e=>{if(e.key=='Escape')$('#lb').style.display='none'};
$('#sq').onclick=async()=>{const q=$('#q').value.trim();if(!q)return;$('#qs').textContent='searching...';
 const r=await api('/search?q='+encodeURIComponent(q));if(r.error){$('#qs').textContent=r.error;return}
 hits=new Set(r.ids);$('#qs').textContent=hits.size+' matches in no-album photos (weak signal)';render()};
$('#q').onkeydown=e=>{if(e.key=='Enter')$('#sq').click()};
$('#incl').onchange=render;$('#view').onchange=render;$('#onlyhits').onchange=render;$('#sort').onchange=render;$('#filt').oninput=render;
function suggest(ids){const ds=ids.map(i=>dayOf(i).d).sort();return ds[0].slice(0,4)+' '+ds[0].slice(5,7)+(ds[0]==ds[ds.length-1]?' '+ds[0].slice(8,10):'')+' '}
function renderTgt(){const prev=$('#tgt').value,f=($('#afilt').value||'').toLowerCase();
 let h='<option value="new">+ new group</option>'+groups.map((g,i)=>'<option value="'+i+'">add to group '+(i+1)+(g.name?': '+esc(g.name):'')+(g.done?' [album created]':'')+'</option>').join('');
 const al=D.albums.filter(n=>!f||n.toLowerCase().includes(f));
 h+='<optgroup label="existing Immich albums ('+al.length+')">'+al.map(n=>'<option value="a:'+esc(n)+'">'+esc(n)+'</option>').join('')+'</optgroup>';
 $('#tgt').innerHTML=h;if([...$('#tgt').options].some(x=>x.value==prev))$('#tgt').value=prev}
$('#afilt').oninput=renderTgt;
async function addToAlbum(name,ids){
 if(!ids.length){alert('nothing to add');return}
 if(!confirm('ADD '+ids.length+' photo'+(ids.length>1?'s':'')+' to the EXISTING Immich album "'+name+'"?'))return;
 const r=await api('/create',{name,ids,existing:true});if(r.error){alert('Not done: '+r.error);return}
 let g=groups.find(x=>x.done&&x.name===name);if(!g){g={label:'',name,hint:'',ids:[],done:''};groups.push(g)}
 g.ids.push(...ids);g.done=r.mode+' ('+r.albumCount+' in album'+(r.missing?', '+r.missing+' MISSING':'')+')';
 ids.forEach(id=>{if(!D.photos[id][2].includes(name))D.photos[id][2].push(name)});
 ids.forEach(id=>sel.delete(id));rebuildGof();save();render();renderGroups();$('#nsel').textContent=sel.size}
async function plus(e,i){e.stopPropagation();if(i in gof)return;
 const t=$('#tgt').value;let gi;
 if(t.startsWith('a:')){addToAlbum(t.slice(2),[i]);return}
 if(t=='new'){groups.push({label:'Group '+(groups.length+1),name:'',hint:suggest([i])+'title',ids:[i],done:false});gi=groups.length-1}
 else{gi=+t;const g=groups[gi];
  if(g.done){if(!confirm('ADD this 1 photo to the existing Immich album "'+g.name.trim()+'"?'))return;
   const r=await api('/create',{name:g.name,ids:[i]});if(r.error){alert('Not done: '+r.error);return}
   g.done=r.mode+' ('+r.albumCount+' in album'+(r.missing?', '+r.missing+' MISSING':'')+')';
   if(!D.photos[i][2].includes(g.name.trim()))D.photos[i][2].push(g.name.trim())}
  g.ids.push(i)}
 gof[i]=gi;sel.delete(i);save();const el=document.querySelector('.ph[data-i="'+i+'"]');if(el)el.outerHTML=ph(i);renderGroups();$('#tgt').value=String(gi);upd()}
$('#mk').onclick=()=>{
 const t0=$('#tgt').value;if(t0.startsWith('a:')){addToAlbum(t0.slice(2),[...sel].filter(i=>!(i in gof)));return}
 const ids=[...sel].filter(i=>!(i in gof));if(!ids.length){alert('nothing selected (or already grouped)');return}
 const t=$('#tgt').value;
 if(t=='new'){groups.push({label:'Group '+(groups.length+1),name:'',hint:suggest(ids)+'title',ids,done:false});}else{groups[+t].ids.push(...ids)}
 rebuildGof();sel.clear();save();render();renderGroups();upd()};
function renderGroups(){renderTgt();
 $('#groups').innerHTML=groups.map((g,i)=>'<div class="grp'+(g.done?' done':'')+'"><span class="chip" style="background:'+COL[i%COL.length]+'">'+(i+1)+'</span><b>'+g.ids.length+' photos</b>'+(g.done?' <span class="dim">'+esc(g.done)+'</span>':'')
  +'<input type="text" value="'+esc(g.name)+'" placeholder="album name - assign later, e.g. '+esc(g.hint||'')+'" onchange="groups['+i+'].name=this.value;save();renderGroups()" '+(g.done?'disabled':'')+'>'
  +'<div class="sm dim">'+(D.albums.includes(g.name.trim())?'<span class="warn">an album with this exact name exists: photos will be ADDED to it</span>':(g.name?'':'no album name yet: this is just a saved list of photos'))+'</div>'
  +(g.done?'':(g.name.trim()?'<button onclick="mk('+i+')">Create album in Immich</button>':'')+' <button onclick="rel('+i+')">release photos</button> <button onclick="selG('+i+')">select these</button>')+'</div>').join('')}
function rel(i){if(!confirm('Release these '+groups[i].ids.length+' photos from group '+(i+1)+'? (Nothing in Immich changes.)'))return;groups.splice(i,1);rebuildGof();save();render();renderGroups()}
function selG(i){groups[i].ids.forEach(x=>sel.add(x));upd()}
async function mk(i){const g=groups[i],ex=D.albums.includes(g.name.trim());
 if(!confirm((ex?'ADD ':'CREATE album and add ')+g.ids.length+' photos '+(ex?'to the existing album "':'as "')+g.name.trim()+'" in Immich?'))return;
 const r=await api('/create',{name:g.name,ids:g.ids});
 if(r.error){alert('Not done: '+r.error);return}
 g.done=r.mode+' ('+r.albumCount+' in album'+(r.missing?', '+r.missing+' MISSING':'')+')';if(!D.albums.includes(g.name.trim()))D.albums.push(g.name.trim());
 g.ids.forEach(id=>{if(!D.photos[id][2].includes(g.name.trim()))D.photos[id][2].push(g.name.trim());delete gof[id]});
 g.ids=[...g.ids];save();rebuildGof();render();renderGroups()}
init();
</script></body></html>'''

if __name__ == '__main__':
    srv = ThreadingHTTPServer(('127.0.0.1', PORT), H)
    print(f'serving http://127.0.0.1:{PORT}  (pid {os.getpid()}); Ctrl-C to stop', flush=True)
    if '--open' in sys.argv:
        os.system(f'open http://127.0.0.1:{PORT}')
    srv.serve_forever()
