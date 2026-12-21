#!/usr/bin/env python3
"""Add the 2015-11-14 photos in no album to '2015 Thanksgiving and Christmas w Family' (WRITES to Immich). Dry run unless --apply."""
import json, os, sys, urllib.request
BASE='http://workbenchunix:2283'; KEY=open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
def call(m,p,b=None):
    r=urllib.request.Request(BASE+p,method=m,headers={'x-api-key':KEY,'Content-Type':'application/json','Accept':'application/json'},data=json.dumps(b).encode() if b is not None else None)
    return json.load(urllib.request.urlopen(r,timeout=60))
A=json.load(open('cache/assets.json')); al=json.load(open('cache/albums.json'))
inalb=set()
for a in al: inalb|=set(a['assetIds'])
live=[x for x in call('GET','/api/albums') if x['albumName']=='2015 Thanksgiving and Christmas w Family']; assert len(live)==1
aid=live[0]['id']; have={x['id'] for x in call('GET','/api/albums/'+aid)['assets']}
ids=[a['id'] for a in A if a['t'][:10]=='2015-11-14' and a['id'] not in inalb and a['id'] not in have]
print(len(ids),'to add; album has',len(have))
if '--apply' in sys.argv:
    r=call('PUT','/api/albums/'+aid+'/assets',{'ids':ids}); print(sum(x.get('success',False) for x in r),'added; now',len(call('GET','/api/albums/'+aid)['assets']))
