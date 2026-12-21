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
 ('1. Trip to Europe, Oct 24 - Nov 6 (calendar; no album)', lambda a:'2013-10-24'<=a['t'][:10]<='2013-11-06', True),
 ('2. Montreal, Aug 2 - 4 (gaps in the Montreal album)', lambda a:'2013-08-02'<=a['t'][:10]<='2013-08-04', True),
 ('3. Florida: Feb 22 - Mar 4 and Nov 15 - 18', lambda a:'2013-02-22'<=a['t'][:10]<='2013-03-04' or '2013-11-15'<=a['t'][:10]<='2013-11-18', True),
 ('4. Bursts: Dec 16, Feb 16, Apr 24, Jul 20', lambda a:a['t'][:10] in('2013-12-16','2013-02-16','2013-04-24','2013-07-20'), True),
 ('5. Sep 27 - Oct 6 (Laura on cruise; Texas)', lambda a:'2013-09-27'<=a['t'][:10]<='2013-10-06', True),
 ('6. Other Oct 28 - Nov 28 days outside the trip window', lambda a:'2013-10-28'<=a['t'][:10]<='2013-10-31' or '2013-11-20'<=a['t'][:10]<='2013-11-28', True),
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
p=os.path.expanduser('~/Downloads/TEMP_2013_clusters_review_%s.html'%time.strftime('%Y%m%d-%H%M%S'))
assert not os.path.exists(p)
open(p,'w').write('<!doctype html><meta charset=utf-8><title>TEMP 2013 clusters</title><style>body{font:14px sans-serif;margin:16px}.g{display:flex;flex-wrap:wrap;gap:6px}.g a{width:130px;text-decoration:none;color:#333;font-size:11px}.g img{width:130px;height:130px;object-fit:cover;display:block}h3{margin:14px 0 4px;font-size:13px}</style><h1>TEMP - 2013 clusters (read only)</h1>'+''.join(out))
print(p)
