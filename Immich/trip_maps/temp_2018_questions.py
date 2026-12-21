"""Read-only temp page: the photos behind the 3 questions for the two 2018 cruises. Usage: temp_2018_questions.py THUMBDIR OUT.html"""
import json,os,sys,html,base64
from datetime import datetime,timedelta
TD,OUT=sys.argv[1],sys.argv[2]
assert not os.path.exists(OUT),"exists"
CA=os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","album_survey","cache")
S={s["id"]:s for s in json.load(open(f"{CA}/assets.json"))}
al={a["name"]:a for a in json.load(open(f"{CA}/albums.json"))}
c1=[S[i] for i in al["2018 04 Trans cruise from US to Amsterdam (Copenhagen)"]["assetIds"] if i in S]
c2=[S[i] for i in al["2018 12 Trans cruise Barcelona to Florida"]["assetIds"] if i in S]
def th(a):
    p=f"{TD}/{a['id']}.img"
    if not os.path.exists(p): return "<div class=n>(thumb missing)</div>"
    return f"<img src='data:image/jpeg;base64,{base64.b64encode(open(p,'rb').read()).decode()}'>"
def card(a,extra=""):
    return (f"<div class=c><a href='http://workbenchunix:2283/photos/{a['id']}' target=_blank>{th(a)}</a>"
      f"<div>{html.escape(a['t'][:19].replace('T',' '))}<br>{html.escape(a['fn'] or '')}<br>{html.escape(a['model'] or 'no model')}<br>"
      f"GPS {a['lat']},{a['lon']} {html.escape(str(a['city']))}{extra}</div></div>")
def near(a,pool):
    t=datetime.fromisoformat(a['t'][:19]);g=[x for x in pool if x['lat'] is not None and x is not a]
    b=min(g,key=lambda x:abs((datetime.fromisoformat(x['t'][:19])-t).total_seconds()),default=None)
    return b
o=["<meta charset=utf-8><title>2018 cruises: questions</title><style>body{font:14px Helvetica;margin:16px}.c{display:inline-block;width:250px;vertical-align:top;margin:6px;font-size:12px}.c img{width:240px}h2{margin-top:28px}</style>",
"<h1>2018 cruises: the photos behind the questions</h1><p>Read-only. Click a thumbnail to open it in Immich.</p>"]
o.append("<h2>Q1. Stray New York GPS - drop these two?</h2><p>Each is a lone photo with GPS near home (Vestal/Apalachin NY) in the middle of a cruise.</p>")
for a in c1+c2:
    if a['city'] in('Vestal','Apalachin'):
        b=near(a,c1+c2); o.append(card(a))
o.append("<h2>Q2. Five Apr 20-24 photos, all at 26.25 N, 79.18 W (off Fort Lauderdale) - stale fix, place at sea?</h2><p>Compare dates: ship left Fort Lauderdale Apr 20 and reached Ponta Delgada Apr 27.</p>")
for a in sorted(c1,key=lambda x:x['t']):
    if a['lat'] is not None and not a['country'] and a['t'][:10]<'2018-04-26': o.append(card(a))
o.append("<h2>Q3. Sony DSC-HX80 (20 photos): keep stored time, or +12 h?</h2><p>Each shows the stored time, the nearest geotagged photo by stored time, and by stored +12 h.</p>")
for a in sorted(c1,key=lambda x:x['t']):
    if a['model']=='DSC-HX80':
        t=datetime.fromisoformat(a['t'][:19]);g=[x for x in c1 if x['lat'] is not None]
        def nn(tt):
            b=min(g,key=lambda x:abs((datetime.fromisoformat(x['t'][:19])-tt).total_seconds()))
            h=abs((datetime.fromisoformat(b['t'][:19])-tt).total_seconds())/3600
            return f"{b['city'] or 'GPS no city'} ({b['t'][5:16].replace('T',' ')}, {h:.1f} h)"
        o.append(card(a,f"<br><b>stored:</b> {html.escape(nn(t))}<br><b>+12 h:</b> {html.escape(nn(t+timedelta(hours=12)))}"))
open(OUT,"w").write("".join(o))
