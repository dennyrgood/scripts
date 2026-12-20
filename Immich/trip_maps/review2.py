import os,sys,re,json,io,base64,collections,requests,datetime as dt
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
B="http://workbenchunix:2283"
S=requests.Session(); S.headers["x-api-key"]=open(os.path.expanduser("~/.config/immich/tools.key")).read().strip()
al=S.get(B+"/api/albums",timeout=60).json()
def run(yr):
    name={"2018":"2018 01 Japan Trip","2019":"2019 02 Trip to Japan"}[yr]; W0,W1={"2018":("2018-01-16","2018-02-13"),"2019":("2019-02-28","2019-03-20")}[yr]
    a=[x for x in al if x["albumName"]==name][0]; alb=S.get(B+f"/api/albums/{a['id']}",timeout=120).json(); A={x["id"]:x for x in alb["assets"]}
    g={}
    exec(open("nogps.py" if yr=="2018" else "offset19.py").read().split('print("total in window"' if yr=="2018" else "jp=sorted(")[0],g)
    rows=[r for r in g["rows"] if W0<=r["t"].date().isoformat()<=W1]
    h=open(os.path.expanduser(f"~/Downloads/japan_{yr}_interactive_{'v6' if yr=='2018' else 'v3'}.html")).read()
    D=json.loads(re.search(r'<script id="d" type="application/json">(.*?)</script>',h,re.S).group(1).replace("<\\/","</"))
    used={it[0] for gg in D["groups"].values() for it in gg["items"]}
    def it(i,t,nm,city,ctry,tag=""): return [i,t[:16],nm or "",(city or "")+(", " if city and ctry else "")+(ctry or "")]
    g1=[it(r["id"],r["t"].isoformat(),r["name"],r["city"] if "city" in r else None,r["country"]) for r in rows if r["country"]=="Japan" and r["id"] not in A]
    def ai(x): e=x.get("exifInfo") or {}; return it(x["id"],x["localDateTime"],x.get("originalFileName"),e.get("city"),e.get("country"))
    nu=[x for x in A.values() if x["id"] not in used]
    g2=[ai(x) for x in nu if W0<=x["localDateTime"][:10]<=W1]; g3=[ai(x) for x in nu if not W0<=x["localDateTime"][:10]<=W1]
    out=[sorted(q,key=lambda z:z[1]) for q in (g1,g2,g3)]
    return dict(name=name,win=W0+" to "+W1,groups=[
      dict(t="Japan GPS, not in album",d="Photos with Japan GPS inside the trip dates that you did NOT put in the album.",items=out[0]),
      dict(t="In album, not on my page",d="In your album, inside my window, but left off the map page (no confident place).",items=out[1]),
      dict(t="Album days outside my window",d="In your album but dated outside the dates I used.",items=out[2])])
Y={y:run(y) for y in ("2018","2019")}
ids=[i[0] for y in Y.values() for g in y["groups"] for i in g["items"]]
def thumb(i):
    for _ in range(3):
        try:
            r=S.get(f"{B}/api/assets/{i}/thumbnail",params={"size":"thumbnail"},timeout=60); r.raise_for_status()
            im=Image.open(io.BytesIO(r.content)).convert("RGB"); im.thumbnail((200,200)); b=io.BytesIO(); im.save(b,"JPEG",quality=68); return base64.b64encode(b.getvalue()).decode()
        except Exception as e: pass
    return ""
with ThreadPoolExecutor(8) as ex: th=dict(zip(ids,ex.map(thumb,ids)))
print({y:[len(g["items"]) for g in v["groups"]] for y,v in Y.items()},"thumbs",sum(1 for v in th.values() if v),"of",len(ids))
html='''<!DOCTYPE html><html><head><meta charset="utf-8"><title>Album review (temp)</title><style>
body{margin:0;font:14px -apple-system,Helvetica,sans-serif;background:#f3f4f6;color:#222}#top{position:sticky;top:0;background:#fff;padding:10px 14px;border-bottom:1px solid #ccc;z-index:5}
button{font:inherit;padding:5px 12px;margin:0 6px 4px 0;border:1px solid #aaa;background:#fff;border-radius:6px;cursor:pointer}button.on{background:#1f6feb;color:#fff;border-color:#1f6feb}
#m{padding:10px 14px}h2{font-size:14px;margin:16px 0 6px}.g{display:flex;flex-wrap:wrap;gap:4px}.g a{display:block;line-height:0}.g img{height:120px;border-radius:3px;background:#ddd}.d{color:#666;margin:4px 0}
</style></head><body><div id="top"><div id="ys"></div><div id="ts"></div></div><div id="m"></div><script>
const Y=__DATA__,T=__TH__,IM="__B__";let y="2018",t=0;
function draw(){const ys=document.getElementById("ys"),ts=document.getElementById("ts"),m=document.getElementById("m");ys.innerHTML="";ts.innerHTML="";m.innerHTML="";
 Object.keys(Y).forEach(k=>{const b=document.createElement("button");b.textContent=k+" \\u00b7 "+Y[k].name;b.className=k==y?"on":"";b.onclick=()=>{y=k;t=0;draw()};ys.appendChild(b)});
 Y[y].groups.forEach((g,i)=>{const b=document.createElement("button");b.textContent=g.t+" ("+g.items.length+")";b.className=i==t?"on":"";b.onclick=()=>{t=i;draw()};ts.appendChild(b)});
 const g=Y[y].groups[t];const p=document.createElement("div");p.className="d";p.textContent=g.d+" Window used: "+Y[y].win+". Times are as stored in Immich (camera DSC times are not clock-corrected).";m.appendChild(p);
 let day="",grid;g.items.forEach(([id,dt,nm,pl])=>{const d=dt.slice(0,10);if(d!=day){day=d;const h=document.createElement("h2");h.textContent=new Date(d+"T12:00:00").toLocaleDateString("en-GB",{weekday:"short",day:"numeric",month:"short",year:"numeric"});m.appendChild(h);grid=document.createElement("div");grid.className="g";m.appendChild(grid)}
  const a=document.createElement("a");a.href=IM+"/photos/"+id;a.target="_blank";const im=document.createElement("img");im.loading="lazy";im.src="data:image/jpeg;base64,"+T[id];im.title=dt.replace("T"," ")+" \\u00b7 "+nm+(pl?" \\u00b7 "+pl:"");a.appendChild(im);grid.appendChild(a)});}
draw();</script></body></html>'''
html=html.replace("__DATA__",json.dumps(Y)).replace("__TH__",json.dumps(th)).replace("__B__",B)
o=os.path.expanduser("~/Downloads/japan_album_review_TEMP.html"); open(o,"w").write(html); print(o,round(len(html)/1e6,1),"MB")
