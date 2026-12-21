#!/usr/bin/env python3
"""Create the approved 2024 albums in Immich (WRITES to Immich). Dry run unless --apply.
Membership of 'no album' comes from cache/albums.json (refetched this session). Skips names that already exist."""
import json, os, sys, time, urllib.request
BASE='http://workbenchunix:2283'
KEY=open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
def call(method, path, body=None):
    r=urllib.request.Request(BASE+path, method=method, headers={'x-api-key':KEY,'Content-Type':'application/json','Accept':'application/json'},
        data=json.dumps(body).encode() if body is not None else None)
    return json.load(urllib.request.urlopen(r, timeout=60))
A=json.load(open('cache/assets.json')); al=json.load(open('cache/albums.json'))
inalb=set()
for a in al: inalb|=set(a['assetIds'])
rng=lambda s,e:[a['id'] for a in A if s<=a['t'][:10]<=e and a['id'] not in inalb]
PLAN=[
 ('2024 05 Relila 16 Europe Trip VR',[a['id'] for a in A if a['t'].startswith('2024-05') and '_render' in (a.get('fn') or '').lower()]),
 ('2024 04 Transatlantic Cruise',rng('2024-04-22','2024-05-05')),
 ('2024 01 US Trip - Steph 40th',rng('2024-01-20','2024-01-23')),
 ('2024 12 US Trip',rng('2024-12-01','2024-12-06')),
 ('2024 08 Bekah Ben Wedding AUX',rng('2024-08-07','2024-08-17')),
]
apply='--apply' in sys.argv
existing={a['albumName'] for a in call('GET','/api/albums')}
log=[]
for name,ids in PLAN:
    print(f'{name}: {len(ids)} photos','EXISTS-skip' if name in existing else '')
    if apply and name not in existing:
        r=call('POST','/api/albums',{'albumName':name,'assetIds':ids}); log.append({'name':name,'id':r['id'],'n':len(ids)}); time.sleep(0.3)
if apply:
    p='cache/created_albums_%s.json'%time.strftime('%Y%m%d-%H%M%S'); json.dump(log,open(p,'w'),indent=1); print('log',p)
    for x in log:
        d=call('GET','/api/albums/'+x['id']); print('verify',d['albumName'],len(d['assets']))
