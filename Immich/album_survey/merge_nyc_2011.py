#!/usr/bin/env python3
"""WRITES to Immich. Dry run unless --apply. Add every photo in '2011 04 03 NYC w Deb' to '2011 04 NYC Trip w Deb'. Deletes nothing."""
import json, os, sys, urllib.request
BASE='http://workbenchunix:2283'; KEY=open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
def call(m,p,b=None):
    r=urllib.request.Request(BASE+p,method=m,headers={'x-api-key':KEY,'Content-Type':'application/json','Accept':'application/json'},data=json.dumps(b).encode() if b is not None else None)
    return json.load(urllib.request.urlopen(r,timeout=60))
live={x['albumName']:x['id'] for x in call('GET','/api/albums')}
src=live['2011 04 03 NYC w Deb']; dst=live['2011 04 NYC Trip w Deb']
s={x['id'] for x in call('GET','/api/albums/'+src)['assets']}; d={x['id'] for x in call('GET','/api/albums/'+dst)['assets']}
ids=sorted(s-d); print('source',len(s),'target',len(d),'to add',len(ids))
if '--apply' in sys.argv:
    r=call('PUT','/api/albums/'+dst+'/assets',{'ids':ids}); print(sum(x.get('success',False) for x in r),'added; target now',len(call('GET','/api/albums/'+dst)['assets']))
