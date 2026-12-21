#!/usr/bin/env python3
"""Create '2023 05 Stree Museum' (WRITES to Immich): the 96 photos in no album on 2023-05-30..31. Dry run unless --apply."""
import json, os, sys, time, urllib.request
BASE='http://workbenchunix:2283'; KEY=open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
def call(m,p,b=None):
    r=urllib.request.Request(BASE+p,method=m,headers={'x-api-key':KEY,'Content-Type':'application/json','Accept':'application/json'},data=json.dumps(b).encode() if b is not None else None)
    return json.load(urllib.request.urlopen(r,timeout=60))
A=json.load(open('cache/assets.json')); al=json.load(open('cache/albums.json'))
inalb=set()
for a in al: inalb|=set(a['assetIds'])
name='2023 05 Stree Museum'
ids=[a['id'] for a in A if '2023-05-30'<=a['t'][:10]<='2023-05-31' and a['id'] not in inalb]
print(name,len(ids),'EXISTS' if name in {a['albumName'] for a in call('GET','/api/albums')} else '')
if '--apply' in sys.argv and name not in {a['albumName'] for a in call('GET','/api/albums')}:
    r=call('POST','/api/albums',{'albumName':name,'assetIds':ids}); print('created',r['id'],len(call('GET','/api/albums/'+r['id'])['assets']))
    json.dump({'name':name,'id':r['id'],'n':len(ids)},open('cache/created_albums_%s.json'%time.strftime('%Y%m%d-%H%M%S'),'w'))
