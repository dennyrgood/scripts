import os, sys, json, io, base64, requests
from concurrent.futures import ThreadPoolExecutor
from PIL import Image
year=sys.argv[1]
D=json.load(open(f"data_{year}.json"))
import bisect, datetime as dtm
exec(open("offset19.py").read().split("jp=sorted(")[0])
OFF=-18.75; ROB=(-19.25,-18.75,-18.25); W0,W1="2019-02-28","2019-03-20"
S=requests.Session(); S.headers["x-api-key"]=open(os.path.expanduser("~/.config/immich/tools.key")).read().strip()
def P(x): return dtm.datetime.fromisoformat(x.replace("Z","")[:19])
jp=sorted((P(it[1]),k) for k,g in D["groups"].items() for it in g["items"]); ts=[x[0] for x in jp]
def corr(r):
    n=(r["name"] or "").upper(); return r["t"]+dtm.timedelta(hours=10) if n.startswith("DSC") and n.endswith(".JPG") else r["t"]
def inwin(r): return W0<=corr(r).date().isoformat()<=W1
cand=[r for r in rows if r["lat"] is None and r["country"]!="Japan" and ((r["name"] or "").startswith(("DSC","IMG_"))) and inwin(r)]
placed=0; un=[]; st_=dict(dsc_placed=0,dsc_un=0,img_placed=0,img_un=0,dsc_robust_fail=0,dsc_far=0)
def nb(t):
    i=bisect.bisect(ts,t); c=[q for q in (jp[i-1] if i>0 else None, jp[i] if i<len(jp) else None) if q]
    n=min(c,key=lambda q:abs(q[0]-t)); return n[1],abs(n[0]-t).total_seconds()/3600
for r in cand:
    dsc=(r["name"] or "").startswith("DSC")
    if dsc:
        t=corr(r); k,gap=nb(t)
        if t.date().isoformat()=="2019-03-08": k="Kyoto"
        ok=True; it=[r["id"],t.isoformat(),"IMAGE",1,round(gap,1)]
    else:
        k,gap=nb(r["t"]); ok=gap<=6; it=[r["id"],r["t"].isoformat(),"IMAGE",1,round(gap,1)]
    if ok: D["groups"][k]["items"].append(it); placed+=1; st_["dsc_placed" if dsc else "img_placed"]+=1
    else: un.append(it); st_["dsc_un" if dsc else "img_un"]+=1
print(st_)
D["groups"]["__unplaced"]=dict(name="Not placed (no GPS, not confidently matched to a place)",dots=[],items=sorted(un,key=lambda q:q[1]))
D["placed"]=placed; D["unplaced"]=0; D["groups"].pop("__unplaced"); print("candidates",len(cand),"placed",placed,"unplaced",len(un))
import collections

# --- album members the user asked to add (by stored date), placed at the nearest geotagged place in time
ADD=['2019-03-07', '2019-03-08', '2019-03-14', '2019-03-19']; ANAME='2019 02 Trip to Japan'
_al=S.get("http://workbenchunix:2283/api/albums",timeout=60).json(); _a=[x for x in _al if x["albumName"]==ANAME][0]
_A=S.get("http://workbenchunix:2283/api/albums/"+_a["id"],timeout=120).json()["assets"]
_used={i[0] for g_ in D["groups"].values() for i in g_["items"]}
_add=0; _skip=collections.Counter()
for x in _A:
    d_=x["localDateTime"][:10]
    if x["id"] in _used or d_ not in ADD: continue
    e_=x.get("exifInfo") or {}
    if e_.get("latitude") is not None and e_.get("country")!="Japan": _skip["non-Japan GPS"]+=1; continue
    nm_=(x.get("originalFileName") or "").upper(); t_=P(x["localDateTime"])
    if nm_.startswith("DSC"): t_=t_+dtm.timedelta(hours=10) if nm_.endswith('.JPG') else t_
    k_,gap_=nb(t_)
    k_=MAN.get(t_.date().isoformat(),k_) if "MAN" in globals() else k_
    D["groups"][k_]["items"].append([x["id"],t_.isoformat(),x["type"],1,round(gap_,1)]); _add+=1
placed+=_add; D["placed"]=placed; print("added from album:",_add,"skipped",dict(_skip))

png=base64.b64encode(open(os.path.expanduser(f"~/Downloads/japan_{year}_map_v6.png"),"rb").read()).decode()
S=requests.Session(); S.headers["x-api-key"]=open(os.path.expanduser("~/.config/immich/tools.key")).read().strip()
BASE="http://workbenchunix:2283"
def thumb(i):
    for _ in range(3):
        try:
            r=S.get(f"{BASE}/api/assets/{i}/thumbnail",params={"size":"thumbnail"},timeout=60); r.raise_for_status()
            im=Image.open(io.BytesIO(r.content)).convert("RGB"); im.thumbnail((240,240))
            b=io.BytesIO(); im.save(b,"JPEG",quality=72); return base64.b64encode(b.getvalue()).decode()
        except Exception as e: err=e
    print("FAILED",i,err); return ""
ids=[it[0] for g in D["groups"].values() for it in g["items"]]
with ThreadPoolExecutor(8) as ex: th=dict(zip(ids,ex.map(thumb,ids)))
print("thumbs",sum(1 for v in th.values() if v),"of",len(ids))
for g in D["groups"].values(): g["items"].sort(key=lambda it:it[1])
payload=dict(D,thumbs=th,immich=BASE)
html='''<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Japan YEAR__</title><style>
body{margin:0;font:15px -apple-system,Helvetica,Arial,sans-serif;color:#222;background:#dfeaf2}
#wrap{display:flex;gap:16px;align-items:flex-start;max-width:1400px;margin:0 auto;padding:12px}
#mapbox{position:relative;flex:0 0 auto;width:min(46vw,640px)}
#mapbox img{width:100%;display:block;border-radius:8px}
.dot{position:absolute;transform:translate(-50%,-50%);border-radius:50%;border:2px solid transparent;background:transparent;cursor:pointer;padding:0}
.dot:hover,.dot.on{border-color:#1f6feb;background:rgba(31,111,235,.18)}
#side{flex:1;min-width:0;background:#fff;border-radius:8px;padding:14px 16px;position:sticky;top:12px;max-height:calc(100vh - 48px);overflow:auto}
h1{margin:0 0 4px;font-size:20px}.sub{color:#666;margin-bottom:10px}
h2{font-size:14px;margin:14px 0 6px;color:#444}
.grid{display:flex;flex-wrap:wrap;gap:4px}
.grid a{position:relative;display:block;line-height:0}.grid img{height:110px;width:auto;border-radius:3px;display:block;background:#eee}
.grid a.v::after{content:"\\25B6";position:absolute;right:5px;bottom:5px;color:#fff;font-size:13px;line-height:1;text-shadow:0 0 3px #000}
.grid a.p img{outline:2px dashed #e67e22;outline-offset:-2px}#un{margin:0 0 8px;font:inherit;font-size:13px;padding:3px 9px;border:1px solid #bbb;background:#fff;border-radius:6px;cursor:pointer}.hint{color:#666}.note{margin-top:14px;color:#888;font-size:12px}
.wide #wrap{flex-direction:column}.wide #mapbox{width:100%}.wide #side{position:static;max-height:none;align-self:stretch;width:auto}\n@media(max-width:800px){#wrap{flex-direction:column}#mapbox{width:100%}#side{position:static;max-height:none;width:auto;align-self:stretch}}
</style></head><body><div id="wrap"><div id="mapbox"><img src="data:image/png;base64,PNG__" alt="Map of Japan YEAR__"></div>
<div id="side"><h1>Japan YEAR__</h1><div class="sub" id="sub"></div><button id="un" style="display:none"></button><div id="out" class="hint">Click a dot on the map to see that place's photos.</div>
<div class="note">Dashed orange = no GPS, placed by time. Sony camera photos have no GPS. Immich stores each JPG/RAW pair 10 h apart, so times shown are the RAW time as stored and the JPG +10 h (matches the phone GPS on Mar 9, 14 and 15). Mar 8 camera photos (Fushimi Inari gates) are put in Kyoto by their content: please check them. Thumbnails are embedded. Clicking one opens the full photo in Immich: needs Tailscale on and you signed in.</div></div></div>
<script>const D=JSON.parse(document.getElementById("d").textContent);if(D.w>D.h)document.body.classList.add("wide");
const mb=document.getElementById("mapbox"),out=document.getElementById("out"),sub=document.getElementById("sub");
const home=D.start+" to "+D.end+" \\u00b7 "+D.n+" geotagged + "+D.placed+" placed by time (dashed orange outline)";sub.textContent=home;
const un=document.getElementById("un");if(D.unplaced){un.style.display="";un.textContent="Not placed on the map ("+D.unplaced+")";un.onclick=()=>show("__unplaced");}
const dots=[];
Object.entries(D.groups).forEach(([k,g])=>g.dots.forEach(d=>{const b=document.createElement("button");b.className="dot";
 b.style.left=d.x*100+"%";b.style.top=d.y*100+"%";b.style.width=(d.r*2/D.w*100)+"%";b.style.aspectRatio="1";
 b.title=g.name+" ("+g.items.length+")";b.onclick=()=>show(k);mb.appendChild(b);dots.push([k,b]);}));
function show(k){const g=D.groups[k];dots.forEach(([kk,b])=>b.classList.toggle("on",kk==k));
 const np=g.items.filter(i=>i[3]).length;sub.textContent=g.name+" \\u00b7 "+g.items.length+" photos"+(np&&k!="__unplaced"?" ("+np+" placed by time)":"");out.className="";out.innerHTML="";
 let day="",grid;g.items.forEach(([id,dt,type,pl,gap])=>{const d=dt.slice(0,10);if(d!=day){day=d;const h=document.createElement("h2");
  h.textContent=new Date(d+"T12:00:00").toLocaleDateString("en-GB",{weekday:"short",day:"numeric",month:"short",year:"numeric"});out.appendChild(h);
  grid=document.createElement("div");grid.className="grid";out.appendChild(grid);}
  const a=document.createElement("a");a.href=D.immich+"/photos/"+id;a.target="_blank";a.rel="noopener";if(type=="VIDEO")a.className="v";if(pl)a.className="p";
  const im=document.createElement("img");im.loading="lazy";im.src="data:image/jpeg;base64,"+D.thumbs[id];im.title=dt.replace("T"," ").slice(0,16)+(pl?" \\u00b7 no GPS, placed by time (nearest geotagged photo "+gap+"h away)":"");a.appendChild(im);grid.appendChild(a);});
 document.getElementById("side").scrollTop=0;if(document.body.classList.contains("wide"))document.getElementById("side").scrollIntoView({behavior:"smooth"});}
</script></body></html>'''
html=html.replace("PNG__",png).replace("YEAR__",year)
html=html.replace("</script></body>",'</script><script id="d" type="application/json">'+json.dumps(payload).replace("</","<\\/")+"</script></body>")
# data script must precede use: move JSON block before the code
i=html.index('<script>const D='); j=html.index('<script id="d"'); k=html.index("</script>",j)+9
html=html[:i]+html[j:k]+html[i:j]+html[k:]
out=os.path.expanduser(f"~/Downloads/japan_{year}_interactive_v4.html")
open(out,"w").write(html); print(out,round(len(html)/1e6,1),"MB")
