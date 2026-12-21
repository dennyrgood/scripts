#!/usr/bin/env python3
"""Create the six approved 2026 albums in Immich (WRITES to Immich). Dry run unless --apply.
Skips any name that already exists. Logs created ids to a new file in cache/."""
import json, os, sys, time, urllib.request
BASE='http://workbenchunix:2283'
KEY=open(os.path.expanduser('~/.config/immich/tools.key')).read().strip()
def call(method, path, body=None):
    r=urllib.request.Request(BASE+path, method=method, headers={'x-api-key':KEY,'Content-Type':'application/json','Accept':'application/json'},
        data=json.dumps(body).encode() if body is not None else None)
    return json.load(urllib.request.urlopen(r, timeout=60))
PLAN=[
 ('2026 10 - Virgin Cruise, Shippensburg, Dollywood','2026-10-11','2026-11-11',[]),
 ('2026 04 - MSC Cruise Canaries, Madeira, Morocco','2026-04-10','2026-04-18',[]),
 ('2026 07 - Rhode Island','2026-07-07','2026-07-13',[]),
 ('2026 09 - US Trip','2026-09-09','2026-09-14',[]),
 ('2026 05 - Paris','2026-05-05','2026-05-06',[]),
 ('2026 11 - Paris','2026-11-27','2026-11-29',[]),
]
apply='--apply' in sys.argv
A=json.load(open('cache/assets.json'))
existing={a['albumName'] for a in call('GET','/api/albums')}
inalb=set()
for a in call('GET','/api/albums'):
    if a.get('assetCount'):
        inalb|={x['id'] for x in call('GET','/api/albums/'+a['id'])['assets']} if a['albumName'][:4]=='2026' else set()
log=[]
for name,s,e,_ in PLAN:
    ids=[a['id'] for a in A if s<=a['t'][:10]<=e and a['id'] not in inalb]
    print(f'{name}: {len(ids)} photos {s}..{e}', 'EXISTS-skip' if name in existing else '')
    if apply and name not in existing:
        r=call('POST','/api/albums',{'albumName':name,'assetIds':ids})
        log.append({'name':name,'id':r['id'],'n':len(ids)}); time.sleep(0.3)
if apply:
    p='cache/created_albums_%s.json'%time.strftime('%Y%m%d-%H%M%S'); json.dump(log,open(p,'w'),indent=1); print('log',p)
