"""Whole chain on a few real companies of every platform: scrape -> descriptions -> chunks ->
dedupe + index -> the real HTTP API, searched by keyword like Resustar does. Runs on GitHub Actions."""
import collections
import glob
import gzip
import json
import os
import random
import subprocess
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import scrap

ONE = {"amazon", "google", "apple", "meta", "workwithindies"}
names = [n for n in scrap.SCRAPERS if n not in ONE]
names = names[int(sys.argv[1])::int(sys.argv[2])] if len(sys.argv) > 2 else names
stats = {}
for name in names:
    module = scrap.SCRAPERS[name]
    load, out = module.load_tenants, f"output/{name}"
    module.load_tenants = lambda path, load=load: random.Random(11).sample(t := load(path), min(6, len(t)))
    module.MAX_PAGES = 2
    module.TIME_LIMIT = 240
    os.makedirs(out, exist_ok=True)
    scrap.OUTPUT_DIR = out
    try:
        scrap.run_scraper(module)
    except Exception as e:
        print("CRASH", name, repr(e))
    jobs = [j for f in glob.glob(out + "/**/*.gz", recursive=True) for j in json.load(gzip.open(f))]
    stats[name] = jobs
os.makedirs("chain", exist_ok=True)
every = [j for jobs in stats.values() for j in jobs]
with gzip.open("chain/chunk_0001.json.gz", "wt") as f:
    json.dump(every, f)
subprocess.run([sys.executable, "dedupe.py", "chain"], check=True)
print("index files:", glob.glob("chain/index_*"))
server = subprocess.Popen([sys.executable, "-m", "uvicorn", "main:app", "--port", "8123", "--log-level", "warning"],
                          env={**os.environ, "JOBS_DATA_DIR": os.path.abspath("chain")})
time.sleep(6)


def api(**q):
    with urllib.request.urlopen("http://127.0.0.1:8123/jobs?" + urllib.parse.urlencode(q)) as r:
        return json.load(r)


print(f"\n{'platform':16}{'jobs':>6}{'keyw':>6}{'place':>7}{'date':>6}   found again through the API by keyword")
for name, jobs in stats.items():
    pct = lambda test: f"{sum(map(test, jobs)) * 100 // max(1, len(jobs))}%"
    found = tried = 0
    for job in random.Random(5).sample(w := [j for j in jobs if j.get("keywords")], min(8, len(w))):
        tried += 1
        answer = api(keywords=",".join(job["keywords"][:3]), company=job["company"], amount=1000)
        found += job["url"] in [j.get("url") for j in answer["jobs"]]
    print(f"{name:16}{len(jobs):6}{pct(lambda j: j.get('keywords')):>6}{pct(lambda j: any(l.get('country') for l in j.get('locations') or [])):>7}"
          f"{pct(lambda j: j.get('date') is not None):>6}   {found}/{tried}", flush=True)
for kw in ("python,sql", "nursing", "sales,customer service"):
    a = api(keywords=kw, amount=5, country="US")
    print("\nkeywords =", kw, "US ->", {k: v for k, v in a.items() if k != "jobs"})
    for j in a["jobs"]:
        print("  ", json.dumps(j, ensure_ascii=False)[:260])
server.terminate()
