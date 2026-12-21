#!/usr/bin/env python3
"""Create three approved 2022 albums in Immich (WRITES). Dry run unless --apply. Photos = in no album (cache/albums.json)."""
import json, os, sys, time, urllib.request
BASE='http://workbenchunix:2283'; KEY=open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
def call(m,p,b=None):
    r=urllib.request.Request(BASE+p,method=m,headers={'x-api-key':KEY,'Content-Type':'application/json','Accept':'application/json'},data=json.dumps(b).encode() if b is not None else None)
    return json.load(urllib.request.urlopen(r,timeout=60))
A=json.load(open('cache/assets.json')); al=json.load(open('cache/albums.json'))
inalb=set()
for a in al: inalb|=set(a['assetIds'])
day=lambda d,skip=lambda a:False:[a['id'] for a in A if a['t'][:10]==d and a['id'] not in inalb and not skip(a)]
PLAN=[('2022 07 09 Graeme and Pierres wedding',day('2022-07-09',lambda a:a['t'][11:16]=='18:17')),
      ('2022 04 03 Visit w Helen',day('2022-04-03')),
      ('2022 09 09 Berlin',day('2022-09-09'))]
existing={a['albumName'] for a in call('GET','/api/albums')}; log=[]
for n,ids in PLAN:
    print(n,len(ids),'EXISTS-skip' if n in existing else '')
    if '--apply' in sys.argv and n not in existing:
        r=call('POST','/api/albums',{'albumName':n,'assetIds':ids}); log.append({'name':n,'id':r['id'],'n':len(ids)}); print(' verify',len(call('GET','/api/albums/'+r['id'])['assets'])); time.sleep(0.3)
if log: json.dump(log,open('cache/created_albums_%s.json'%time.strftime('%Y%m%d-%H%M%S'),'w'),indent=1)
