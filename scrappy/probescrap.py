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
    import collections
    for p, h in (("breezy","%s.breezy.hr"),("teamtailor","%s.teamtailor.com"),("recruitee","%s.recruitee.com"),("pinpoint","%s.pinpointhq.com"),("jazzhr","%s.applytojob.com"),("bamboohr","%s.bamboohr.com"),("personio","%s.jobs.personio.de")):
        def rob(e):
            s, r = status(f"https://{h % e}/robots.txt")
            return s if not r else " / ".join(l.strip() for l in r.text.splitlines() if l.strip() and not l.startswith(("#", "Sitemap")) and "/postings/" not in l)[-330:]
        c = collections.Counter(map(str, pool(rob, pick(p, 25), 5)))
        print("ROBOTS", p, c.most_common(4))
    for m, u in (("jobvite","https://jobs.jobvite.com/%s/jobs"),("jazzhr","https://%s.applytojob.com/apply"),("hrmos","https://hrmos.co/pages/%s/jobs")):
        for e in {"jobvite":["apexon","hulu","sitecore","isg"],"jazzhr":["holafly","taller","ofd","libertypure","infopactinc"],"hrmos":["cybernet","commerce-media","shizenenergy"]}[m]:
            s, r = status(u % e)
            t = re.sub(r"\s+", " ", re.sub(r"<(script|style).*?</\1>|<[^>]+>", " ", r.text, flags=re.S)) if r else ""
            print("RAW", m, e, s, r.url if r else "", len(r.text) if r else 0, t[:260])
    for e in ("sumitomo-electric","jetlinx","maverikcareers","barcodesinc","src-inc"):
        for u in ("jobs", "search?p=0", "search?p=1"):
            s, r = status(f"https://jobs.jobvite.com/{e}/{u}")
            ids = re.findall(r"/job/([A-Za-z0-9]+)", r.text) if r else []
            print("JOBVITE", e, u, s, len(ids), len(set(ids)), re.findall(r"jv-pagination-text[^>]*>([^<]*)", r.text) if r else "", re.findall(r'jv-job-list-location">(.*?)</td>', r.text, re.S)[:2] if r else "")
    s, r = status("https://jobs.jobvite.com/sumitomo-electric/search?p=0"); i = r.text.find("jv-job-list-name"); print("JVHTML", re.sub(r"\s+", " ", r.text[i-300:i+900]))
    for e in ("rlb","pacificseafood","trilongroup"):
        s, r = status(f"https://{e}.pinpointhq.com/postings.json"); d = r.json()["data"]
        print("PIN", e, len(d), json.dumps([x["location"] for x in d[:40:8]]), {k: str(v)[:60] for k, v in d[0].items()})
        s, r = status(f"https://{e}.pinpointhq.com/en/jobs.xml"); i = r.text.find("<item"); print("PINRSS", s, r.text.count("<item"), re.sub(r"\s+", " ", re.sub(r"<description>.*?</description>", "", r.text[i:i+6000], flags=re.S))[:500])
    Q = """query PublicJobsList($input: PublicJobsQueryInput!) { publicJobs(input: $input) { items { idParam title createdAt workplaceType city { cityName countryName } } pageInfo { pageCount rowCount } } }"""
    for e in ("lietmeyer", "taxit-kundede101", "bonify"):
        s, r = status(f"https://join.com/companies/{e}")
        try:
            d = json.loads(re.search(r'id="island-page-data"[^>]*>(.*?)</script>', r.text, re.S).group(1))["pageData"]
            c = d["company"]; print("JOIN", e, c.get("id"), c.get("domain"), d["jobs"]["pagination"], json.dumps(d["jobs"]["items"][:1])[:900])
            r = net.post("https://join.com/candidate-api/graphql", json={"query": Q, "variables": {"input": {"companyId": int(c["id"]), "paginationPage": {"page": 1, "pageSize": 100}, "sort": [{"name": "title", "direction": "ASC"}, {"name": "id", "direction": "ASC"}]}}}, headers={"content-language": "en-us"})
            print("JOINQL", r.status_code, r.text[:700])
        except Exception as x: print("JOIN", e, s, repr(x)[:300])
    for e in ("wspcentraleurope", "tutoringjobs", "transperfect"):
        seen = set()
        for o in (0, 100, 200):
            s, r = status(f"https://{e}.teamtailor.com/jobs.rss?per_page=100&offset={o}")
            l = re.findall(r"<item>.*?<link>(.*?)</link>", r.text, re.S) if r else []; print("TT", e, o, s, len(l), len(set(l) - seen)); seen |= set(l)
    dead = [('AIFund', 'aifund'), ('AviveSolutions', 'avivesolutions'), ('CesiumAstro', 'cesiumastro'), ('Civitta', 'civitta'), ('Clearer', 'clearer'), ('Ketch', 'ketch'), ('MBRDNA', 'mbrdna'), ('MachinaLabs', 'machinalabs'), ('ModernIntelligence', 'modernintelligence'), ('The-Battery-Network', 'the-battery-network')]
    def count(url):
        s, r = status(url)
        try: d = r.json()
        except Exception: return s
        return len(d if isinstance(d, list) else d.get("jobs", []))
    lev = json.load(open("data/lever.json")); alt = [(e, a) for e, a in dead if a not in lev]
    print("LEVALT", json.dumps([(e, a) for e, a in alt if count(f"https://api.lever.co/v0/postings/{e}?mode=json&limit=1") == 404 and count(f"https://api.lever.co/v0/postings/{a}?mode=json&limit=1") != 404]), len(alt))
    return []
def fetch_jobs(t, o=0): return boards.result([])
