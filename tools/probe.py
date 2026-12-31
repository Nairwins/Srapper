"""Live check of raw answers from job boards (runs on GitHub Actions)."""
import json, random, sys, time, collections
from concurrent.futures import ThreadPoolExecutor
import requests
random.seed(2)
UA={"User-Agent":"Srapper/1.0 (+https://github.com/Nairwins/Srapper)","Accept":"application/json"}
wd=json.load(open("data/workday.json")); random.shuffle(wd)
by=collections.defaultdict(list)
for e in wd: by[e.split("|")[1]].append(e)
s=requests.Session()
def cluster(c):
    out=[]
    for e in by[c][:20]:
        t,w,site=e.split("|")
        try:
            r=s.post(f"https://{t}.{w}.myworkdayjobs.com/wday/cxs/{t}/{site}/jobs",json={"limit":20,"offset":0,"searchText":"","appliedFacets":{}},headers=UA,timeout=30)
            out.append((r.status_code,r.headers.get("server"),r.headers.get("cf-mitigated"),r.headers.get("retry-after"),len(r.text)))
        except Exception as x: out.append((type(x).__name__,))
        time.sleep(5)
    return c,out
with ThreadPoolExecutor(20) as p:
    for c,o in p.map(cluster,by): print(c,collections.Counter(o).most_common(4),flush=True)
for h in ("api.smartrecruiters.com","jobs.smartrecruiters.com","careers.smartrecruiters.com","nvidia.wd5.myworkdayjobs.com","citi.eightfold.ai","apply.careers.microsoft.com","jpmc.fa.oraclecloud.com"):
    r=requests.get(f"https://{h}/robots.txt",headers=UA,timeout=30); print("\n##",h,r.status_code,r.text[:700])
