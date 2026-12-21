#!/usr/bin/env python3
"""Read-only: build a TEMP html of the 2025 clusters (thumbnails fetched sequentially, cached)."""
import json, os, sys, time, base64, html, collections, urllib.request
BASE='http://workbenchunix:2283'
KEY=open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
A=json.load(open('cache/assets.json')); al=json.load(open('cache/albums.json'))
nm=lambda a:a.get('albumName') or a.get('name')
mem=collections.defaultdict(list)
for a in al:
    for i in a['assetIds']: mem[i].append(nm(a))
os.makedirs('cache/thumbs',exist_ok=True)
def thumb(i):
    p=f'cache/thumbs/{i}.img'
    if not os.path.exists(p):
        r=urllib.request.Request(f'{BASE}/api/assets/{i}/thumbnail?size=thumbnail',headers={'x-api-key':KEY})
        open(p,'wb').write(urllib.request.urlopen(r,timeout=60).read()); time.sleep(0.1)
    return base64.b64encode(open(p,'rb').read()).decode()
CL=[
 ('1. Paris, Oct 10 - 13 (no album)', lambda a:'2019-10-10'<=a['t'][:10]<='2019-10-13', True),
 ('2. London, Jul 10 - 15 (albums: 2019 07 Art - UK)', lambda a:'2019-07-10'<=a['t'][:10]<='2019-07-15', True),
 ('3. Berlin Apr 17 - 22 and Jun 13 - 16 (no album)', lambda a:'2019-04-17'<=a['t'][:10]<='2019-04-22' or '2019-06-13'<=a['t'][:10]<='2019-06-16', True),
 ('4. Feb 5 - 13 (Chambersburg / Folcroft / Amsterdam; no album)', lambda a:'2019-02-05'<=a['t'][:10]<='2019-02-13', True),
 ('5. Japan trip gaps, Feb 20 - Mar 22', lambda a:'2019-02-20'<=a['t'][:10]<='2019-03-22', True),
 ('6. Cruise gaps: Mar 29 - Apr 13 (Miami-Rome) and Nov 7 - 25 (Barcelona-Tampa)', lambda a:'2019-03-29'<=a['t'][:10]<='2019-04-13' or '2019-11-07'<=a['t'][:10]<='2019-11-25', True),
 ('7. Other bursts: Mar 14, Apr 29, Dec 30, Oct 31', lambda a:a['t'][:10] in('2019-03-14','2019-04-29','2019-12-30','2019-10-31'), True),
]
out=[]
for title,f,only in CL:
    xs=sorted([a for a in A if f(a) and not mem.get(a['id'])],key=lambda a:a['t'])
    ctx=collections.defaultdict(collections.Counter)
    for a in A:
        if f(a) and mem.get(a['id']):
            for n in mem[a['id']]: ctx[a['t'][:10]][n]+=1
    out.append(f'<h2>{html.escape(title)} - {len(xs)} photos in no album</h2>')
    days=collections.defaultdict(list)
    for a in xs: days[a['t'][:10]].append(a)
    for d in sorted(set(days)|set(ctx)):
        g=days.get(d,[]); cams=collections.Counter(a.get('model') or '?' for a in g)
        gps=sum(a['lat'] is not None for a in g)
        cx='; '.join(f'{n} ({c})' for n,c in ctx[d].items()) or 'none'
        out.append(f'<h3>{d} - {len(g)} in no album, {gps} with GPS | cameras: {html.escape(", ".join(f"{k} ({v})" for k,v in cams.items()))}<br><small>already in albums that day: {html.escape(cx)}</small></h3><div class=g>')
        for a in g[:40]:
            cap=f"{a['t'][11:16]} {html.escape(a.get('city') or 'no GPS')}"
            out.append(f'<a href="{BASE}/photos/{a["id"]}" target=_blank><img src="data:image/jpeg;base64,{thumb(a["id"])}"><span>{cap}</span></a>')
        out.append(('<span>+%d more not shown</span>'%(len(g)-40) if len(g)>40 else '')+'</div>')
    print(title,len(xs),flush=True)
p=os.path.expanduser('~/Downloads/TEMP_2019_clusters_review_%s.html'%time.strftime('%Y%m%d-%H%M%S'))
assert not os.path.exists(p)
open(p,'w').write('<!doctype html><meta charset=utf-8><title>TEMP 2019 clusters</title><style>body{font:14px sans-serif;margin:16px}.g{display:flex;flex-wrap:wrap;gap:6px}.g a{width:130px;text-decoration:none;color:#333;font-size:11px}.g img{width:130px;height:130px;object-fit:cover;display:block}h3{margin:14px 0 4px;font-size:13px}</style><h1>TEMP - 2019 clusters (read only)</h1>'+''.join(out))
print(p)
