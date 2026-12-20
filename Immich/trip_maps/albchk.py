import os,sys,re,json,collections,requests
yr=sys.argv[1]; B="http://workbenchunix:2283/api"
S=requests.Session(); S.headers["x-api-key"]=open(os.path.expanduser("~/.config/immich/tools.key")).read().strip()
al=S.get(B+"/albums",timeout=60).json()
print("albums matching:",[(a["albumName"],a["assetCount"]) for a in al if "japan" in a["albumName"].lower()])
name={"2018":"2018 01 Japan Trip","2019":"2019 02 Trip to Japan"}[yr]
a=[x for x in al if x["albumName"]==name]; assert len(a)==1,len(a)
alb=S.get(B+f"/albums/{a[0]['id']}",timeout=120).json()
A={x["id"]:x for x in alb["assets"]}; print(name,"assets",len(A),"assetCount",alb.get("assetCount"))
if yr=="2018":
    src=open("nogps.py").read().split('print("total in window"')[0]; exec(src)
    page_file=os.path.expanduser("~/Downloads/japan_2018_interactive_v6.html")
else:
    src=open("offset19.py").read().split("jp=sorted(")[0]; exec(src)
    rows=[r for r in rows if "2019-02-28"<=r["t"].date().isoformat()<="2019-03-20"]
    page_file=os.path.expanduser("~/Downloads/japan_2019_interactive_v3.html")
h=open(page_file).read(); m=re.search(r'<script id="d" type="application/json">(.*?)</script>',h,re.S)
D=json.loads(m.group(1).replace("<\\/","</")); used={it[0] for g in D["groups"].values() for it in g["items"]}
print("page photos",len(used),"| window rows",len(rows))
R={r["id"]:r for r in rows}
def cat(x):
    e=x.get("exifInfo") or {}; n=(x.get("originalFileName") or "").upper()
    c=e.get("country"); g=e.get("latitude") is not None
    k="Japan GPS" if c=="Japan" else ("other-country GPS: "+str(c) if g else "no GPS")
    if k=="no GPS": k+=" "+("DSC" if n.startswith("DSC") else "IMG" if n.startswith("IMG") else "other")
    return k
print("\nALBUM members by category, and whether on my page:")
c=collections.Counter((cat(x), x["id"] in used) for x in A.values())
for (k,u),n in sorted(c.items()): print(f"  {k:28} on page={u!s:5} {n}")
ds=sorted(x["localDateTime"][:10] for x in A.values()); print("album date range",ds[0],ds[-1])
out=[x for x in A.values() if not (rows and min(r["t"] for r in rows).date().isoformat()<=x["localDateTime"][:10]<=max(r["t"] for r in rows).date().isoformat())]
print("album members dated outside my window:",len(out),collections.Counter(x["localDateTime"][:10] for x in out).most_common(8))
print("\nPAGE photos not in album:",len(used-set(A)))
print("\nWINDOW rows (all, by category) in album vs not:")
def rc(r):
    n=(r.get("name") or "").upper(); g=r["lat"] is not None
    k="Japan GPS" if r["country"]=="Japan" else ("other-country GPS: "+str(r["country"]) if g else "no GPS")
    if k=="no GPS": k+=" "+("DSC" if n.startswith("DSC") else "IMG" if n.startswith("IMG") else "other")
    return k
c=collections.Counter((rc(r), r["id"] in A) for r in rows)
for (k,i),n in sorted(c.items()): print(f"  {k:28} in album={i!s:5} {n}")
print("\nJapan-GPS window photos NOT in album, by date:",sorted(collections.Counter(r["t"].date().isoformat() for r in rows if r["country"]=="Japan" and r["id"] not in A).items()))
print("page IMG/other no-GPS not in album, by date:",sorted(collections.Counter(r["t"].date().isoformat() for r in rows if r["lat"] is None and r["id"] in used and r["id"] not in A).items()))
nu=[x for x in A.values() if x["id"] not in used]
print("album members not on page, by date:",sorted(collections.Counter(x["localDateTime"][:10] for x in nu).items()))
