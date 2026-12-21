# Wider Japan map: map6 logic, photo points from album_survey cache, bbox always covers the main islands (Okinawa excluded). Run: JP_W=1800 JP_FS=1.8 JP_MINLAB=3 python japan_map_wide.py YEAR START END
import os, sys, json, math, collections, requests
from PIL import Image, ImageDraw, ImageFont
year=int(sys.argv[1]); a,b=sys.argv[2],sys.argv[3]   # window start/end dates
OUT=os.path.expanduser(f"~/Downloads/japan_{year}_map_wide_{os.environ.get('JP_VER','v1')}.png")
assert not os.path.exists(OUT), OUT
CA=os.path.join(os.path.dirname(os.path.abspath(__file__)),"..","album_survey","cache")
pts=[]; raw=[]
for x in json.load(open(CA+"/assets.json")):
    if x["country"]=="Japan" and x["lat"] is not None and a<=x["t"][:10]<=b:
        raw.append(dict(id=x["id"],lo=x["lon"],la=x["lat"],dt=x["t"][:19],type=x["type"],city=x["city"] or "?")); pts.append((x["lon"],x["lat"],x["t"][:10],x["city"] or "?"))
ALIAS={"Umeda":"Osaka","Mejiro":"Tokyo","Kita":"Tokyo","Higashi-nihombashi":"Tokyo","Kanda-awajichō":"Tokyo","Kanda-jinbōchō":"Tokyo","Sumiyoshi":"Tokyo","Machiya":"Tokyo","Kichijōji-honchō":"Tokyo","Ichigaya-honmurachō":"Tokyo","Motoyoyogichō":"Tokyo","Hirao":"Nagano","Yatsuomachi-higashikumisaka":"Toyama","Kurobe-shi":"Toyama","Honchō":"Sapporo","Nara-shi":"Nara","Semboku":"Semboku (Akita)"}
# greedy clusters ~0.2 deg
cl=[]
for lo,la,d,c in sorted(pts,key=lambda p:p[2]):
    for k in cl:
        if abs(k["lo"]-lo)<0.2 and abs(k["la"]-la)<0.2:
            k["n"]+=1; k["dates"].add(d); k["names"][c]+=1; k["d0"]=min(k["d0"],d); k["d1"]=max(k["d1"],d); break
    else: cl.append(dict(lo=lo,la=la,n=1,names=collections.Counter({c:1}),d0=d,d1=d,dates={d}))
for k in cl: k["name"]=ALIAS.get(k["names"].most_common(1)[0][0],k["names"].most_common(1)[0][0])
PAGE=os.environ.get("JP_PAGE")
if PAGE:   # take the clusters from the finished page's groups, so dots match its photo groups exactly (re-clustering from the cache orders ties differently)
    import re as _re, datetime as _dt
    _D=json.loads(_re.search(r'<script id="d" type="application/json">(.*?)</script>',open(PAGE).read(),_re.S).group(1)); _A={x["id"]:x for x in json.load(open(CA+"/assets.json"))}
    cl=[]; _pt={}
    for gk,g in _D["groups"].items():
        m=[_A[i[0]] for i in g["items"] if i[0] in _A and _A[i[0]]["lat"] is not None and _A[i[0]]["country"]=="Japan" and (len(i)==3 or not i[3])]
        if not m: continue
        k=dict(lo=sum(x["lon"] for x in m)/len(m),la=sum(x["lat"] for x in m)/len(m),n=len(m),names=collections.Counter(),dates={x["t"][:10] for x in m},key=gk,name=g["name"].replace(" (few photos)",""))
        k["d0"]=min(k["dates"]); k["d1"]=max(k["dates"]); k["names"][k["name"]]=len(m); cl.append(k)
        for x in m: _pt[(x["lon"],x["lat"])]=k
days=collections.defaultdict(collections.Counter)
def cname(lo,la):
    if PAGE: return _pt[(lo,la)]
    for k in cl:
        if abs(k["lo"]-lo)<0.2 and abs(k["la"]-la)<0.2: return k
for lo,la,d,c in pts:
    k=cname(lo,la)
    if k["n"]>=3 and ALIAS.get(c,c)!="Tomisato": days[d][id(k)]+=1
byid={id(k):k for k in cl}
seq=[]
for d in sorted(days):
    k=byid[days[d].most_common(1)[0][0]]
    nm=ALIAS.get(k["names"].most_common(1)[0][0],k["names"].most_common(1)[0][0])
    if not seq or seq[-1][0]!=nm: seq.append((nm,k,d))
print([ (n,d) for n,k,d in seq])
# drop lone outliers (<3 photos) from route/labels but keep dots
main=[k for k in cl if k["n"]>=3]
# visited prefectures from nearest-in-polygon test
gj=json.load(open("geo/japan.geojson"))
def inpoly(x,y,ring):
    c=False; j=len(ring)-1
    for i in range(len(ring)):
        xi,yi=ring[i][:2]; xj,yj=ring[j][:2]
        if (yi>y)!=(yj>y) and x<(xj-xi)*(y-yi)/(yj-yi)+xi: c=not c
        j=i
    return c
def polys(g): return g["coordinates"] if g["type"]=="MultiPolygon" else [g["coordinates"]]
visited=set()
for f in gj["features"]:
    for p in polys(f["geometry"]):
        if any(inpoly(k["lo"],k["la"],p[0]) for k in cl if k["n"]>=2): visited.add(f["properties"]["nam"]); break
lo0=min(min(k["lo"] for k in cl)-1.6,128.6); lo1=max(max(k["lo"] for k in cl)+1.6,147.0)
la0=min(min(k["la"] for k in cl)-1.2,30.8); la1=max(max(k["la"] for k in cl)+2.2,45.9)
W=int(os.environ.get('JP_W',1500)); FS=float(os.environ.get('JP_FS',1)); kx=math.cos(math.radians((la0+la1)/2)); sc=W/((lo1-lo0)*kx); H=int((la1-la0)*sc)+int(120*FS)+70
SS=2
def prj(lo,la): return ((lo-lo0)*kx*sc*SS, (la1-la)*sc*SS+int(120*FS)*SS)
im=Image.new("RGB",(W*SS,H*SS),"#dfeaf2"); d=ImageDraw.Draw(im)
for f in gj["features"]:
    v=f["properties"]["nam"] in visited
    for p in polys(f["geometry"]):
        for ri,ring in enumerate(p):
            xy=[prj(x,y) for x,y,*_ in ring]
            if max(q[0] for q in xy)<0 or min(q[0] for q in xy)>W*SS or max(q[1] for q in xy)<0 or min(q[1] for q in xy)>H*SS: continue
            d.polygon(xy,fill=("#f4e3b0" if v else "#f1efe9") if ri==0 else "#dfeaf2",outline="#b9b2a3" if not v else "#c9a85a")
F="/System/Library/Fonts/Helvetica.ttc"
fo=lambda s,i=0:ImageFont.truetype(F,int(s*SS),index=i)
# route
rt=sorted(main,key=lambda k:(k["d0"],k["d1"]))

def bez(p,q,off):
    mx,my=(p[0]+q[0])/2,(p[1]+q[1])/2; dx,dy=q[0]-p[0],q[1]-p[1]; L=math.hypot(dx,dy) or 1
    c=(mx-dy/L*off*L,my+dx/L*off*L)
    return [((1-t)**2*p[0]+2*(1-t)*t*c[0]+t*t*q[0],(1-t)**2*p[1]+2*(1-t)*t*c[1]+t*t*q[1]) for t in [i/60 for i in range(61)]]
for i in range(len(seq)-1):
    p=prj(seq[i][1]["lo"],seq[i][1]["la"]); q=prj(seq[i+1][1]["lo"],seq[i+1][1]["la"])
    path=bez(p,q,0.12); path=[path[0]]+[path[i] for i in range(1,61)]
    cum=[0]
    for u in range(1,61): cum.append(cum[-1]+math.hypot(path[u][0]-path[u-1][0],path[u][1]-path[u-1][1]))
    for u in range(60):
        if (cum[u]/(SS*1.0))%22<13: d.line([path[u],path[u+1]],fill="#a93226",width=3*SS)
    a=path[34]; b=path[38]; ang=math.atan2(b[1]-a[1],b[0]-a[0]); L=13*SS
    d.polygon([b,(b[0]-L*math.cos(ang-0.45),b[1]-L*math.sin(ang-0.45)),(b[0]-L*math.cos(ang+0.45),b[1]-L*math.sin(ang+0.45))],fill="#a93226")
for k in cl:
    x,y=prj(k["lo"],k["la"]); r=(5+math.sqrt(k["n"])*1.6)*SS
    d.ellipse([x-r,y-r,x+r,y+r],fill="#c0392b",outline="white",width=2*SS)
# labels: merge same-name main clusters, alternate sides to reduce overlap
seen=set(); side=1
agg={}
for k in [c_ for c_ in cl if c_["n"]>=int(os.environ.get('JP_MINLAB',3))]:
    g=agg.setdefault(k["name"],dict(k)); 
    if g is not k: g["d0"]=min(g["d0"],k["d0"]); g["d1"]=max(g["d1"],k["d1"]); g["n"]+=k["n"]; g["dates"]=set(g["dates"])|k["dates"]
FORCE={"Tomisato":1}
LAB={2019:{"Hiroshima":(-1,10),"Okayama":(-1,-45),"Kobe":(-1,60),"Osaka":(-1,-105),"Nara":(1,0),"Asuka":(1,34),"Kyoto":(1,-40),"Tokyo":(-1,-10),"Yamato":(1,14)},
     2018:{"Tokyo":(1,40),"Takayama":(-1,30),"Hida":(-1,-8),"Nagano":(-1,-20),"Toyama":(1,-75),"Kyoto":(1,-12),"Osaka":(-1,18)}}.get(year,{})
import datetime
def datelabel(dates):
    ds=sorted(datetime.date.fromisoformat(x) for x in dates); runs=[]
    for d_ in ds:
        if runs and (d_-runs[-1][1]).days<=1: runs[-1][1]=d_
        else: runs.append([d_,d_])
    def one(r):
        a,b=r; f=lambda z:z.strftime("%b ")+str(z.day)
        if a==b: return f(a)
        return f"{a.strftime('%b')} {a.day} - {b.day}" if a.month==b.month else f(a)+" - "+f(b)
    p=[one(r) for r in runs]; return p[0] if len(p)==1 else ", ".join(p[:-1])+" & "+p[-1]
def fd(x): t=datetime.date.fromisoformat(x); return t.strftime("%b ")+str(t.day)
for k in sorted(agg.values(),key=lambda k:-k["n"]):
    x,y=prj(k["lo"],k["la"]); r=(7+math.sqrt(k["n"])*1.6)*SS
    t=k["name"]; sub=datelabel(k["dates"]); print("LABEL",t,"|",sub,"| old:",fd(k["d0"]),"-",fd(k["d1"]))
    sd=FORCE.get(t,side); dy=0
    if t in LAB: sd,dy=LAB[t]
    elif t not in FORCE: side=-side
    w=max(d.textlength(t,font=fo(20*FS)),d.textlength(sub,font=fo(15*FS)))
    tx=x+r+4*SS if sd>0 else x-r-w-4*SS
    d.text((tx,y+(dy-16*FS)*SS),t,font=fo(20*FS),fill="#222",stroke_width=SS,stroke_fill="white")
    d.text((tx,y+(dy+6*FS)*SS),sub,font=fo(15*FS),fill="#666",stroke_width=SS,stroke_fill="white")
# title + date range
ds=sorted(p[2] for p in pts)
d.text((40*SS,28*SS),f"Japan {year}",font=fo(54*FS),fill="#222")
d.text((42*SS,(40+52*FS)*SS),f"{ds[0]} to {ds[-1]}   ·   {len(pts)} geotagged photos   ·   dot size = photo count",font=fo(20*FS),fill="#555")

im.resize((W,H),Image.LANCZOS).save(OUT); print(OUT,W,H,len(cl),len(visited))

for k in cl: k["key"]=k.get("key") or (k["name"] if k["n"]>=3 else "~%.3f,%.3f"%(k["lo"],k["la"]))
for r in raw:
    k=cname(r["lo"],r["la"]); r["key"]=k["key"]
groups={}
for k in cl:
    x,y=prj(k["lo"],k["la"])
    g=groups.setdefault(k["key"],dict(name=k["name"] if k["n"]>=3 else k["name"]+" (few photos)",dots=[]))
    g["dots"].append(dict(x=x/SS/W,y=y/SS/H,r=(5+math.sqrt(k["n"])*1.6)+5))
for g in groups.values(): g["items"]=[]
for r in raw: groups[r["key"]]["items"].append([r["id"],r["dt"],r["type"]])
json.dump(dict(year=year,w=W,h=H,start=ds[0],end=ds[-1],n=len(pts),groups=groups),open(f"data_wide_{year}.json","w"))
print("groups",len(groups),sum(len(g["items"]) for g in groups.values()))
