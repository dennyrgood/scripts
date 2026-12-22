#!/usr/bin/env python3
"""Read-only. Find event-like days (birthdays, picnics, holiday parties...) among pre-2000 photos in no album,
using Immich smart (CLIP) search plus the photo descriptions (people names). Builds a new TEMP html in ~/Downloads."""
import json, os, sys, time, base64, html, collections, urllib.request
BASE='http://workbenchunix:2283'; KEY=open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
def call(m,p,b=None):
    r=urllib.request.Request(BASE+p,method=m,headers={'x-api-key':KEY,'Content-Type':'application/json','Accept':'application/json'},data=json.dumps(b).encode() if b is not None else None)
    return json.load(urllib.request.urlopen(r,timeout=120))
al=json.load(open('cache/albums.json')); inalb=set()
for a in al: inalb|=set(a['assetIds'])
meta=json.load(open('cache/pre2000_meta.json'))
un={k for k in meta if k not in inalb}
THEMES={'birthday':'birthday cake with candles','birthday party':'children at a birthday party','christmas':'christmas tree with presents','christmas dinner':'family christmas dinner table','thanksgiving':'thanksgiving dinner turkey',
 'easter':'easter basket easter eggs','halloween':'halloween costumes','picnic':'family picnic outdoors','cookout':'backyard barbecue cookout','party':'holiday party with guests','wedding':'wedding bride and groom','graduation':'graduation cap and gown',
 'pool':'swimming pool party','fireworks':'fireworks','camping':'camping tent campfire','reunion':'large family group portrait'}
hits=collections.defaultdict(lambda:collections.defaultdict(set))   # date -> theme -> ids
for th,q in THEMES.items():
    for page in (1,2,3):
        r=call('POST','/api/search/smart',{'query':q,'takenBefore':'2000-01-01T00:00:00.000Z','size':100,'page':page})
        for a in r['assets']['items']:
            if a['id'] in un: hits[meta[a['id']]['t'][:10]][th].add(a['id'])
        time.sleep(0.2)
    print(th,flush=True)
byday=collections.defaultdict(list)
for k in un: byday[meta[k]['t'][:10]].append(k)
rows=[]
for d,ths in hits.items():
    ids=set().union(*ths.values()); unknown_day=d.endswith('-01')
    score=len(ids)+3*len(ths)
    if len(ids)>=4 or (len(ids)>=3 and len(ths)>=2): rows.append((score,d,ths,ids,unknown_day))
rows.sort(reverse=True); rows=rows[:70]
os.makedirs('cache/thumbs',exist_ok=True)
def thumb(i):
    p=f'cache/thumbs/{i}.img'
    if not os.path.exists(p):
        r=urllib.request.Request(f'{BASE}/api/assets/{i}/thumbnail?size=thumbnail',headers={'x-api-key':KEY})
        open(p,'wb').write(urllib.request.urlopen(r,timeout=60).read()); time.sleep(0.1)
    return base64.b64encode(open(p,'rb').read()).decode()
out=[]
for score,d,ths,ids,unk in rows:
    names=collections.Counter(meta[k]['desc'] for k in byday[d] if meta[k]['desc']).most_common(4)
    out.append(f'<h3>{d}{" (1st of month: date probably unknown)" if unk else ""} - {len(byday[d])} in no album that day, {len(ids)} look like: {html.escape(", ".join(f"{t} ({len(v)})" for t,v in sorted(ths.items(),key=lambda x:-len(x[1]))))}<br><small>names on that day: {html.escape("; ".join(f"{n} ({c})" for n,c in names) or "none")}</small></h3><div class=g>')
    for i in sorted(ids,key=lambda i:meta[i]['t'])[:16]:
        out.append(f'<a href="{BASE}/photos/{i}" target=_blank><img src="data:image/jpeg;base64,{thumb(i)}"><span>{html.escape(meta[i]["desc"][:28])}</span></a>')
    out.append('</div>')
p=os.path.expanduser('~/Downloads/TEMP_pre2000_events_review_%s.html'%time.strftime('%Y%m%d-%H%M%S')); assert not os.path.exists(p)
open(p,'w').write('<!doctype html><meta charset=utf-8><title>TEMP pre-2000 events</title><style>body{font:14px sans-serif;margin:16px}.g{display:flex;flex-wrap:wrap;gap:6px}.g a{width:130px;text-decoration:none;color:#333;font-size:11px}.g img{width:130px;height:130px;object-fit:cover;display:block}h3{margin:16px 0 4px;font-size:13px}</style><h1>TEMP - pre-2000 event-like days (read only)</h1><p>Days where photos in no album match birthday / holiday / picnic / party searches, ranked by matches.</p>'+''.join(out))
print(len(rows),'days'); print(p)
if '--open' in sys.argv: os.system('open "%s"'%p)
