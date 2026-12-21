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
 ('1. Paris, Oct 11 - 15 (calendar: Hotel; no album)', lambda a:'2018-10-11'<=a['t'][:10]<='2018-10-15', True),
 ('2. Cologne Jun 15 - 17 (no album) and Jun 8', lambda a:'2018-06-15'<=a['t'][:10]<='2018-06-17' or a['t'][:10]=='2018-06-08', True),
 ('3. Carnival cruise with Laura, Apr 7 - 17 (no album) plus Apr 2 and Apr 14', lambda a:'2018-04-07'<=a['t'][:10]<='2018-04-17' or a['t'][:10]=='2018-04-02', True),
 ('4. Jul 25 and Jul 28 - 29 (Shippensburg, iPhone 6 Plus)', lambda a:a['t'][:10] in('2018-07-25','2018-07-28','2018-07-29'), True),
 ('5. Mar 10 - 14 (Shippensburg) and Paris Mar 17 - 19 gaps', lambda a:'2018-03-10'<=a['t'][:10]<='2018-03-19', True),
 ('6. Japan trip gaps, Jan 14 - Feb 14 (capped 40 per day)', lambda a:'2018-01-14'<=a['t'][:10]<='2018-02-14', True),
 ('7. Other trip gaps: Budapest Jun 20-25, Poland Mar 30-Apr 3, Paris May 24-30', lambda a:'2018-06-20'<=a['t'][:10]<='2018-06-25' or '2018-03-30'<=a['t'][:10]<='2018-04-03' or '2018-05-24'<=a['t'][:10]<='2018-05-30', True),
 ('8. Nov 22 and Sep 28 (Sep 28 is a known import-date spike)', lambda a:a['t'][:10] in('2018-11-22','2018-09-28'), True),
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
p=os.path.expanduser('~/Downloads/TEMP_2018_clusters_review_%s.html'%time.strftime('%Y%m%d-%H%M%S'))
assert not os.path.exists(p)
open(p,'w').write('<!doctype html><meta charset=utf-8><title>TEMP 2018 clusters</title><style>body{font:14px sans-serif;margin:16px}.g{display:flex;flex-wrap:wrap;gap:6px}.g a{width:130px;text-decoration:none;color:#333;font-size:11px}.g img{width:130px;height:130px;object-fit:cover;display:block}h3{margin:14px 0 4px;font-size:13px}</style><h1>TEMP - 2018 clusters (read only)</h1>'+''.join(out))
print(p)
