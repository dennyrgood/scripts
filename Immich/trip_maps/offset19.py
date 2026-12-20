import os,requests,collections,bisect,datetime as dt,statistics as st
B="http://workbenchunix:2283/api"
S=requests.Session(); S.headers["x-api-key"]=open(os.path.expanduser("~/.config/immich/tools.key")).read().strip()
items=[];page=1
while page:
    r=S.post(B+"/search/metadata",json={"takenAfter":"2019-02-15T00:00:00.000Z","takenBefore":"2019-04-05T00:00:00.000Z","withExif":True,"withArchived":True,"size":1000,"page":page},timeout=90); r.raise_for_status()
    a=r.json()["assets"]; items+=a["items"]; page=int(a["nextPage"]) if a.get("nextPage") else 0
P=lambda x:dt.datetime.fromisoformat(x.replace("Z","")[:19])
rows=[]
for x in items:
    e=x.get("exifInfo") or {}
    rows.append(dict(id=x["id"],t=P(x["localDateTime"]),name=x.get("originalFileName") or "",lat=e.get("latitude"),country=e.get("country"),model=e.get("model"),tz=e.get("timeZone")))
jp=sorted(r["t"] for r in rows if r["country"]=="Japan" and r["lat"] is not None)
print("japan gps",len(jp),jp[0],jp[-1])
def grp(sub,name):
    print(name,len(sub),collections.Counter((r["model"],r["tz"]) for r in sub).most_common(3))
    if not sub: return
    def gaps(o):
        out=[]
        for r in sub:
            t=r["t"]+dt.timedelta(hours=o); i=bisect.bisect(jp,t)
            out.append(min(abs((jp[j]-t).total_seconds()) for j in (i-1,i) if 0<=j<len(jp))/3600)
        return out
    tab=[]
    for o in [x/4 for x in range(-96,97)]:
        g=gaps(o); tab.append((o,round(st.median(g),2),round(sum(1 for v in g if v<=1)/len(g),2)))
    print(" at 0h:",[z for z in tab if z[0]==0]); print(" best by median gap:",sorted(tab,key=lambda z:z[1])[:5]); print(" best by frac<=1h:",sorted(tab,key=lambda z:-z[2])[:5])
inwin=lambda r:"2019-02-28"<=r["t"].date().isoformat()<="2019-03-20"
grp([r for r in rows if r["name"].startswith("DSC") and r["lat"] is None and "2019-02-20"<=r["t"].date().isoformat()<="2019-03-31"],"DSC no-GPS (wide)")
grp([r for r in rows if r["name"].startswith("IMG_") and r["lat"] is None and r["country"]!="Japan" and inwin(r)],"IMG no-GPS")
print("window counts:",collections.Counter(("japan" if r["country"]=="Japan" else "gps_other" if r["lat"] is not None else "nogps:"+("DSC" if r["name"].startswith("DSC") else "IMG" if r["name"].startswith("IMG_") else "other")) for r in rows if inwin(r)))
