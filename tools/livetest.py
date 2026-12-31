"""Try scrapers against the real sites, on GitHub Actions (push a lab/* branch).

tools/livetest.json: {"eightfoldscrap": 40, "breezyscrap": ["acme", "other"]}
  number = that many random companies of the module's own list; list = these list entries.
python tools/livetest.py <module>
"""
import collections
import importlib
import json
import os
import random
import re
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from scrappy import net
from scrappy.codes.geoiso import iso_locations

name = sys.argv[1]
want = json.load(open("tools/livetest.json"))[name]
module = importlib.import_module(f"scrappy.{name}")
if isinstance(want, list):
    with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as f:
        json.dump(want, f)
    tenants = module.load_tenants(f.name)
else:
    tenants = module.load_tenants(module.TENANTS_FILE)
    print(len(tenants), "companies in the list")
    tenants = random.Random(int(os.environ.get("SEED", "7"))).sample(tenants, min(want, len(tenants)))
PAGES = int(os.environ.get("PAGES", "4"))


def run(tenant):
    jobs, offset, total = [], 0, None
    try:
        for page in range(PAGES):
            r = module.fetch_jobs(tenant, offset)
            if r.get("error"):
                return tenant, jobs, total, f"{r.get('error_type')}: {r['error']}"
            jobs += r["jobs"]
            total = r.get("total") or total
            if r["done"]:
                return tenant, jobs, total, None
            offset = r["next_offset"]
        return tenant, jobs, total, "more pages"
    except Exception as e:
        import traceback
        return tenant, jobs, total, "CRASH " + "".join(traceback.format_exception(e))[-700:]


start = time.time()
with ThreadPoolExecutor(getattr(module, "WORKERS", 20)) as pool:
    results = list(pool.map(run, tenants))
took = time.time() - start
every, why = [], collections.Counter()
for tenant, jobs, total, note in results:
    every += jobs
    state = "ok" if jobs else "empty" if note is None else note[:110]
    why[re.sub(r"https?://\S+|\d{4,}", "*", state)] += 1
    repeated = len(jobs) - len({j["url"] for j in jobs})
    print(f"{tenant['label'][:40]:40} {len(jobs):6} jobs, total {total}, {note or 'done'}"
          + (f", {repeated} REPEATED urls" if repeated else ""))
print("\nRESULT", name, f"{took:.0f}s for {len(tenants)} companies,", dict(why.most_common()))
if hasattr(module, "add_descriptions") and every:
    some = random.Random(1).sample(every, min(60, len(every)))
    before = sum(bool(j.get("keywords")) for j in some)
    t = time.time()
    module.add_descriptions(some, time.monotonic() + 120)
    print(f"descriptions: keywords on {before} -> {sum(bool(j.get('keywords')) for j in some)} of {len(some)}, {time.time() - t:.0f}s")
for job in every:
    iso_locations(job)
print(f"{len(every)} jobs. Filled: " + ", ".join(
    f"{k} {sum(j.get(k) is not None and j.get(k) != [] for j in every) * 100 // max(1, len(every))}%"
    for k in ("company", "title", "url", "date", "seniority", "locations", "remote_type", "keywords")))
print("with a country:", sum(any(l.get("country") for l in j.get("locations") or []) for j in every))
for job in random.Random(3).sample(every, min(8, len(every))):
    print(json.dumps({**job, "keywords": (job.get("keywords") or [])[:4]}, ensure_ascii=False)[:600])
net.report()
