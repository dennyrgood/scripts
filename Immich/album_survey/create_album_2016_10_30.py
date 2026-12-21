#!/usr/bin/env python3
"""Create '2016 10 30 Amsterdam' (WRITES to Immich): 2016-10-30 photos in no album, except the three taken at 11:56. Dry run unless --apply."""
import json, os, sys, time, urllib.request
BASE='http://workbenchunix:2283'; KEY=open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
def call(m,p,b=None):
    r=urllib.request.Request(BASE+p,method=m,headers={'x-api-key':KEY,'Content-Type':'application/json','Accept':'application/json'},data=json.dumps(b).encode() if b is not None else None)
    return json.load(urllib.request.urlopen(r,timeout=60))
A=json.load(open('cache/assets.json')); al=json.load(open('cache/albums.json'))
inalb=set()
for a in al: inalb|=set(a['assetIds'])
n='2016 10 30 Amsterdam'
ids=[a['id'] for a in A if a['t'][:10]=='2016-10-30' and a['id'] not in inalb and a['t'][11:16]!='11:56']
ex=n in {a['albumName'] for a in call('GET','/api/albums')}
print(n,len(ids),'EXISTS' if ex else '')
if '--apply' in sys.argv and not ex:
    r=call('POST','/api/albums',{'albumName':n,'assetIds':ids}); print('verify',len(call('GET','/api/albums/'+r['id'])['assets']))
    json.dump({'name':n,'id':r['id'],'n':len(ids)},open('cache/created_albums_%s.json'%time.strftime('%Y%m%d-%H%M%S'),'w'))
