"""Live check of raw answers from job boards (runs on GitHub Actions)."""
import json, random, sys, time, collections
from concurrent.futures import ThreadPoolExecutor
import requests
random.seed(1)
UA={"User-Agent":"Mozilla/5.0","Accept":"application/json"}
def one(f):
    t=time.time()
    try:
        r=f(); return r.status_code, r.headers.get("retry-after"), r.text[:160].replace("\n"," "), round(time.time()-t,2)
    except Exception as e: return type(e).__name__,None,str(e)[:160],round(time.time()-t,2)
def run(name,calls,workers,delay=0):
    t=time.time(); out=[]
    with ThreadPoolExecutor(workers) as p:
        fs=[]
        for c in calls:
            fs.append(p.submit(one,c)); time.sleep(delay)
        out=[f.result() for f in fs]
    print(f"\n## {name}: {len(out)} calls, {workers} workers, {time.time()-t:.0f}s ->",dict(collections.Counter(o[0] for o in out)),flush=True)
    seen=set()
    for i,o in enumerate(out):
        if o[0]!=200 and o[0] not in seen: seen.add(o[0]); print("  first",o[0],"at call",i,"retry-after",o[1],"|",o[2],flush=True)
    return out
wd=json.load(open("data/workday.json")); random.shuffle(wd)
def wcall(e,body):
    t,w,s=e.split("|"); return lambda: requests.post(f"https://{t}.{w}.myworkdayjobs.com/wday/cxs/{t}/{s}/jobs",json=body,headers=UA,timeout=30)
B={"limit":20,"offset":0,"searchText":""}; C={**B,"appliedFacets":{}}
which=sys.argv[1]
if which=="workday":
    print(collections.Counter(e.split("|")[1] for e in wd).most_common(12))
    run("slow, facets",[wcall(e,C) for e in wd[:60]],1,0)
    run("slow, no facets",[wcall(e,B) for e in wd[:60]],1,0)
    run("4 workers",[wcall(e,C) for e in wd[60:260]],4,0)
    run("20 workers",[wcall(e,C) for e in wd[260:760]],20,0)
    run("after burst slow",[wcall(e,C) for e in wd[:30]],1,1)
if which=="workable":
    ws=json.load(open("data/workable.json")); random.shuffle(ws)
    f=lambda s:(lambda: requests.get(f"https://apply.workable.com/api/v1/widget/accounts/{s}",headers=UA,timeout=30))
    run("1/s",[f(s) for s in ws[:60]],2,1); run("2/s",[f(s) for s in ws[60:180]],4,.5); run("5/s",[f(s) for s in ws[180:400]],10,.2)
    time.sleep(60); run("after rest 1/s",[f(s) for s in ws[:20]],2,1)
if which=="personio":
    ws=json.load(open("data/personio.json")); random.shuffle(ws)
    f=lambda s,d:(lambda: requests.get(f"https://{s}.jobs.personio.{d}/xml",headers=UA,timeout=30))
    run("de 1/s",[f(s,"de") for s in ws[:60]],2,1); run("com 1/s",[f(s,"com") for s in ws[:60]],2,1); run("de 10w",[f(s,"de") for s in ws[60:360]],10,0)
if which=="eightfold":
    for d,h in [("microsoft.com","apply.careers.microsoft.com"),("microsoft.com","microsoft.eightfold.ai"),("netflix.com","explore.jobs.netflix.net"),("citi.com","citi.eightfold.ai"),("morganstanley.com","morganstanley.eightfold.ai"),("qualcomm.com","careers.qualcomm.com"),("starbucks.com","starbucks.eightfold.ai"),("aarp.org","aarp.eightfold.ai")]:
        for path in ("/api/pcsx/search?domain=%s&query=&location=&start=0"%d,"/api/apply/v2/jobs?domain=%s&start=0&num=10"%d):
            print(h,path[:22],one(lambda: requests.get(f"https://{h}{path}",headers=UA,timeout=30)),flush=True)
