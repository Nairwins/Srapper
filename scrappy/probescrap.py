"""temporary probe"""
import json, os, re, random
from concurrent.futures import ThreadPoolExecutor
from . import net, boards
NAME = "PROBE"
def status(url, **k):
    try:
        r = net.get(url, **k); return r.status_code, r
    except Exception as e:
        c = getattr(getattr(e, "response", None), "status_code", None)
        return c or str(e)[:60], None
def pick(p, n): return random.Random(5).sample([e for e in json.load(open(f"data/{p}.json")) if "|" not in e and "." not in e], n)
def pool(f, xs, w=16):
    with ThreadPoolExecutor(w) as p: return list(p.map(f, xs))
def load_tenants(path):
    print("probe companies in the list")
    hosts = ["api.ashbyhq.com","jobs.ashbyhq.com","boards-api.greenhouse.io","api.lever.co","api.eu.lever.co","apply.workable.com","api.rippling.com","ats.rippling.com","join.com","jobs.jobvite.com","hrmos.co","recruiting.paylocity.com",
     "polestar.teamtailor.com","bunq.recruitee.com","thirdchannel-inc.breezy.hr","trilongroup.pinpointhq.com","buckner.applytojob.com","upike.bamboohr.com","effzeh.jobs.personio.de","effzeh.jobs.personio.com"]
    for h in hosts:
        s, r = status(f"https://{h}/robots.txt")
        t = " / ".join(l.strip() for l in (r.text if r else "").splitlines() if l.strip() and not l.startswith("#"))
        print("ROBOTS", h, s, t[:560])
    def pers(t):
        out = []
        for d in ("de", "com"):
            s, r = status(f"https://{t}.jobs.personio.{d}/xml?language=en")
            out.append((s, len(re.findall("<position>", r.text)) if r else -1, r.url.split("/")[2][-14:] if r else ""))
        return t, out
    rows = pool(pers, pick("personio", 60) + ["360x-ag","6-minuten-verlag-gmbh","effzeh","bioNtech","biontech"])
    diff = [r for r in rows if r[1][0][:2] != r[1][1][:2]]
    print("PERSONIO de!=com", len(diff), "of", len(rows), diff[:12]); print(rows[-5:])
    def count(url):
        s, r = status(url)
        try: d = r.json()
        except Exception: return s
        return len(d if isinstance(d, list) else d.get("jobs", []))
    for p, u in (("lever", "https://api.lever.co/v0/postings/%s?mode=json&limit=5"), ("ashby", "https://api.ashbyhq.com/posting-api/job-board/%s"), ("greenhouse","https://boards-api.greenhouse.io/v1/boards/%s/jobs"), ("workable", "https://apply.workable.com/api/v1/widget/accounts/%s")):
        ups = [e for e in json.load(open(f"data/{p}.json")) if e != e.lower() and "|" not in e][:60] or [e.title() for e in pick(p, 20)]
        r = pool(lambda e: (e, count(u % e), count(u % e.lower())), ups)
        print("CASE", p, len(r), "differ", [x for x in r if x[1] != x[2]][:14], "same", [x for x in r if x[1] == x[2]][:4])
    lev = [e for e in json.load(open("data/lever.json")) if "|" not in e]
    s = dict(zip(lev, pool(lambda e: count(f"https://api.lever.co/v0/postings/{e}?mode=json&limit=1"), lev)))
    dead = [e for e in lev if s[e] == 404]
    eu = {e: count(f"https://api.eu.lever.co/v0/postings/{e}?mode=json&limit=1") for e in dead}
    print("LEVER us 404:", len(dead), "other", {str(v): sum(1 for x in s.values() if x == v) for v in set(s.values())})
    print("LEVER on eu:", json.dumps([e for e in dead if eu[e] != 404]))
    # greenhouse eu
    for h in ("boards-api.eu.greenhouse.io/v1/boards/parloa/jobs", "boards-api.greenhouse.io/v1/boards/parloa/jobs"):
        print("GH", h, count("https://" + h))
    return []
def fetch_jobs(t, o=0): return boards.result([])
