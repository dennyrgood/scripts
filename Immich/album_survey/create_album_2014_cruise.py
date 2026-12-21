#!/usr/bin/env python3
"""Create '2014 04 29 Transatlantic Cruise' (WRITES to Immich): 2014-04-29..05-12 photos in no album. Dry run unless --apply."""
import json, os, sys, time, urllib.request
BASE='http://workbenchunix:2283'; KEY=open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
def call(m,p,b=None):
    r=urllib.request.Request(BASE+p,method=m,headers={'x-api-key':KEY,'Content-Type':'application/json','Accept':'application/json'},data=json.dumps(b).encode() if b is not None else None)
    return json.load(urllib.request.urlopen(r,timeout=60))
A=json.load(open('cache/assets.json')); al=json.load(open('cache/albums.json'))
inalb=set()
for a in al: inalb|=set(a['assetIds'])
n='2014 04 29 Transatlantic Cruise'
ids=[a['id'] for a in A if '2014-04-29'<=a['t'][:10]<='2014-05-12' and a['id'] not in inalb]
ex=n in {a['albumName'] for a in call('GET','/api/albums')}
print(n,len(ids),'EXISTS' if ex else '')
if '--apply' in sys.argv and not ex:
    r=call('POST','/api/albums',{'albumName':n,'assetIds':ids}); print('verify',len(call('GET','/api/albums/'+r['id'])['assets']))
    json.dump({'name':n,'id':r['id'],'n':len(ids)},open('cache/created_albums_%s.json'%time.strftime('%Y%m%d-%H%M%S'),'w'))
