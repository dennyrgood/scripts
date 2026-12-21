#!/usr/bin/env python3
"""WRITES to Immich. Dry run unless --apply. Rename '2014 04 29 Transatlantic Cruise' -> '2014 04 29 Transatlantic Cruise and Europe'
and add the 2014-05-13..05-29 photos that are in no album."""
import json, os, sys, collections, urllib.request
BASE='http://workbenchunix:2283'; KEY=open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
def call(m,p,b=None):
    r=urllib.request.Request(BASE+p,method=m,headers={'x-api-key':KEY,'Content-Type':'application/json','Accept':'application/json'},data=json.dumps(b).encode() if b is not None else None)
    return json.load(urllib.request.urlopen(r,timeout=60))
A=json.load(open('cache/assets.json')); al=json.load(open('cache/albums.json'))
inalb=set()
for a in al: inalb|=set(a['assetIds'])
old='2014 04 29 Transatlantic Cruise'; new=old+' and Europe'
live={x['albumName']:x['id'] for x in call('GET','/api/albums')}
assert old in live and new not in live
aid=live[old]; have={x['id'] for x in call('GET','/api/albums/'+aid)['assets']}
xs=[a for a in A if '2014-05-13'<=a['t'][:10]<='2014-05-29' and a['id'] not in inalb and a['id'] not in have]
print(len(xs),'to add; album has',len(have)); print(sorted(collections.Counter(a['t'][:10] for a in xs).items()))
if '--apply' in sys.argv:
    call('PATCH','/api/albums/'+aid,{'albumName':new})
    r=call('PUT','/api/albums/'+aid+'/assets',{'ids':[a['id'] for a in xs]}); print(sum(x.get('success',False) for x in r),'added')
    d=call('GET','/api/albums/'+aid); print(d['albumName'],len(d['assets']))
