#!/usr/bin/env python3
"""WRITES to Immich. Dry run unless --apply. Photos = in no album (cache/albums.json).
 - 2015-01-02..03 -> add to "2014 12 - Dennis' trip to Suriname"
 - 2015-10-15..17 -> add to "2015 10 London w Laura"
 - 2015-10-27..11-05 -> create "2015 10 27 Transatlantic Cruise"
Amsterdam Oct 18-26 left out."""
import json, os, sys, time, urllib.request
BASE='http://workbenchunix:2283'; KEY=open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
def call(m,p,b=None):
    r=urllib.request.Request(BASE+p,method=m,headers={'x-api-key':KEY,'Content-Type':'application/json','Accept':'application/json'},data=json.dumps(b).encode() if b is not None else None)
    return json.load(urllib.request.urlopen(r,timeout=60))
A=json.load(open('cache/assets.json')); al=json.load(open('cache/albums.json'))
inalb=set()
for a in al: inalb|=set(a['assetIds'])
rng=lambda s,e:[a['id'] for a in A if s<=a['t'][:10]<=e and a['id'] not in inalb]
live={x['albumName']:x['id'] for x in call('GET','/api/albums')}
apply='--apply' in sys.argv
for name,ids in [("2014 12 - Dennis' trip to Suriname",rng('2015-01-02','2015-01-03')),('2015 10 London w Laura',rng('2015-10-15','2015-10-17'))]:
    aid=live[name]; have={x['id'] for x in call('GET','/api/albums/'+aid)['assets']}; ids=[i for i in ids if i not in have]
    print('add',len(ids),'->',name,'(has',len(have),')')
    if apply: r=call('PUT','/api/albums/'+aid+'/assets',{'ids':ids}); print('  ok',sum(x.get('success',False) for x in r),'now',len(call('GET','/api/albums/'+aid)['assets']))
n='2015 10 27 Transatlantic Cruise'; ids=rng('2015-10-27','2015-11-05')
print('create',n,len(ids),'EXISTS' if n in live else '')
if apply and n not in live:
    r=call('POST','/api/albums',{'albumName':n,'assetIds':ids}); print('  verify',len(call('GET','/api/albums/'+r['id'])['assets']))
    json.dump({'name':n,'id':r['id'],'n':len(ids)},open('cache/created_albums_%s.json'%time.strftime('%Y%m%d-%H%M%S'),'w'))
