#!/usr/bin/env python3
"""DELETES the album '2011 04 03 NYC w Deb' in Immich (container only; photos stay) - only if every photo is also in '2011 04 NYC Trip w Deb'. Dry run unless --apply."""
import json, os, sys, urllib.request
BASE='http://workbenchunix:2283'; KEY=open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
def call(m,p,b=None):
    r=urllib.request.Request(BASE+p,method=m,headers={'x-api-key':KEY,'Content-Type':'application/json','Accept':'application/json'},data=json.dumps(b).encode() if b is not None else None)
    raw=urllib.request.urlopen(r,timeout=60).read(); return json.loads(raw) if raw else None
live={x['albumName']:x['id'] for x in call('GET','/api/albums')}
src=live['2011 04 03 NYC w Deb']; dst=live['2011 04 NYC Trip w Deb']
s={x['id'] for x in call('GET','/api/albums/'+src)['assets']}; d={x['id'] for x in call('GET','/api/albums/'+dst)['assets']}
print('source',len(s),'missing from target',len(s-d))
assert not (s-d)
if '--apply' in sys.argv:
    call('DELETE','/api/albums/'+src); print('deleted; still exists:','2011 04 03 NYC w Deb' in {x['albumName'] for x in call('GET','/api/albums')}); print('target',len(call('GET','/api/albums/'+dst)['assets']))
