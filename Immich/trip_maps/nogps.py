import os,requests,collections,datetime as dt
B="http://workbenchunix:2283/api"
S=requests.Session(); S.headers["x-api-key"]=open(os.path.expanduser("~/.config/immich/tools.key")).read().strip()
items=[];page=1
while page:
    r=S.post(B+"/search/metadata",json={"takenAfter":"2018-01-15T00:00:00.000Z","takenBefore":"2018-02-15T00:00:00.000Z","withExif":True,"withArchived":True,"size":1000,"page":page},timeout=90); r.raise_for_status()
    a=r.json()["assets"]; items+=a["items"]; page=int(a["nextPage"]) if a.get("nextPage") else 0
rows=[]
for x in items:
    d=x["localDateTime"][:10]
    if not("2018-01-16"<=d<="2018-02-13"): continue
    e=x.get("exifInfo") or {}
    rows.append(dict(id=x["id"],t=dt.datetime.fromisoformat(x["localDateTime"].replace("Z","")),type=x["type"],lat=e.get("latitude"),country=e.get("country"),city=e.get("city"),name=x.get("originalFileName")))
print("total in window",len(rows))
cat=collections.Counter()
for r in rows:
    r["cat"]="japan" if r["country"]=="Japan" else ("gps_other:"+str(r["country"]) if r["lat"] is not None else "no_gps")
    cat[r["cat"]]+=1
print(cat)
# nearest geotagged-Japan neighbour in time for no-GPS photos
jp=sorted([r for r in rows if r["cat"]=="japan"],key=lambda r:r["t"])
import bisect
ts=[r["t"] for r in jp]
res=collections.Counter(); per=collections.Counter(); ex=[]
for r in rows:
    if r["cat"]!="no_gps": continue
    per[r["t"].date().isoformat()]+=1
    i=bisect.bisect(ts,r["t"]); c=[jp[j] for j in (i-1,i) if 0<=j<len(jp)]
    n=min(c,key=lambda q:abs(q["t"]-r["t"])); g=abs(n["t"]-r["t"]).total_seconds()/3600
    res["within 1h" if g<=1 else "1-6h" if g<=6 else ">6h"]+=1
print("no-GPS: nearest Japan-geotagged photo in time:",dict(res))
print("no-GPS by day:",dict(sorted(per.items())))
print("no-GPS by type:",collections.Counter(r["type"] for r in rows if r["cat"]=="no_gps"))
print("no-GPS file-name prefixes:",collections.Counter((r["name"] or "")[:4] for r in rows if r["cat"]=="no_gps").most_common(6))
print("gps-other:",[(r["t"].isoformat(),r["country"],r["city"]) for r in rows if r["cat"].startswith("gps_other")][:10])
