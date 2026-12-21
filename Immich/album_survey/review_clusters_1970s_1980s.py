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
 ('1970s: 1970-07-07 (9), 1971-12-25 (12), 1972-09-01 (13), 1973-12-25 (21), 1974-05-17 (31), 1975-07-12 (20), 1976-09-01 (10)', lambda a:a['t'][:10] in('1970-07-07','1971-12-25','1972-09-01','1973-12-25','1974-05-17','1975-07-12','1976-09-01'), True),
 ('Late 1970s: 1979-05-28 (19), 1979-12-25 (10), 1978-09-01 (7)', lambda a:a['t'][:10] in('1979-05-28','1979-12-25','1978-09-01'), True),
 ('1980-1982: 1980-12-25 (24), 1980-07-15 (15), 1981-07-14 (7), 1982-07-05 (5)', lambda a:a['t'][:10] in('1980-12-25','1980-07-15','1981-07-14','1982-07-05'), True),
 ('1983-1985: 1983-07-15 (13), 1984-06-15 (11), 1984-06-12 (7), 1985-12-01 (8), 1985-04-15 (7)', lambda a:a['t'][:10] in('1983-07-15','1984-06-15','1984-06-12','1985-12-01','1985-12-07','1985-04-15'), True),
 ('1986-1989: 1987-12-31 (23), 1987-07-01 (11), 1988-03-01 (8), 1988-04-16 (8), 1989-06-01 (7)', lambda a:a['t'][:10] in('1987-12-31','1987-07-01','1988-03-01','1988-04-16','1989-06-01','1986-06-04'), True),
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
p=os.path.expanduser('~/Downloads/TEMP_1970s_1980s_clusters_review_%s.html'%time.strftime('%Y%m%d-%H%M%S'))
assert not os.path.exists(p)
open(p,'w').write('<!doctype html><meta charset=utf-8><title>TEMP 1970s-1980s clusters</title><style>body{font:14px sans-serif;margin:16px}.g{display:flex;flex-wrap:wrap;gap:6px}.g a{width:130px;text-decoration:none;color:#333;font-size:11px}.g img{width:130px;height:130px;object-fit:cover;display:block}h3{margin:14px 0 4px;font-size:13px}</style><h1>TEMP - 1970s-1980s clusters (read only)</h1>'+''.join(out))
print(p)
