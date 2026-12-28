#!/usr/bin/env python3
"""Hand a list of photos to Image Maint; prints the link to open. Reads JSON from a file or, with "-", from stdin:

  {"title": "Maybe art, not in the album", "note": "why these", "album": "0 - Misc Art",
   "groups": [{"name": "Best matches", "note": "...", "photos": [{"id": "<asset id>", "note": "mural", "tick": true}]}]}

Only title and photo ids are needed ("photos": ["<id>", ...] works too). album fills in the album box. tick = ticked at
the start. Nothing changes in Immich until the user presses a button on the page.
From another machine:  ssh dennishmathes@fleetdev repos/scripts/Immich/image_maint/maint_list.py - < list.json"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import maint

if len(sys.argv) != 2 or sys.argv[1] in ('-h', '--help'):
    sys.exit(__doc__)
try:
    slug = maint.save_list(json.load(sys.stdin if sys.argv[1] == '-' else open(sys.argv[1])))
except (maint.Refused, ValueError) as e:
    sys.exit(f'Not saved: {e}')
print(f'http://fd.ldmathes.cc:5047/#list={slug}')
