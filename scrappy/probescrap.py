"""temporary probe"""
import json, os, re, random, time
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
    from . import paylocityscrap
    t = [x for x in paylocityscrap.load_tenants(paylocityscrap.TENANTS_FILE) if x["label"].startswith("Schulenburg Regency")][0]
    s, r = status("https://recruiting.paylocity.com/Recruiting/Jobs/All/" + t["key"])
    print("PAY", s, r.url if r else "", re.sub(r"\s+", " ", re.sub(r"<(script|style).*?</\1>|<[^>]+>", " ", r.text, flags=re.S))[:400] if r else "")
    seen = collections.Counter()
    for i in range(700):  # how does it say no?
        try: r = net.session().get("https://recruiting.paylocity.com/robots.txt")
        except Exception as e: print("PAY429", e); break
        seen[r.status_code] += 1
        if r.status_code == 429: print("PAY429 after", i, dict(r.headers)); break
        time.sleep(0.12)
    for e in ("buckner", "netfriends", "sunridgemanagement", "productiveplayhouse", "brightwell"):
        out = []
        for u in ("apply", "apply/jobs"):
            s, r = status(f"https://{e}.applytojob.com/{u}")
            out.append((s, len(set(re.findall(r"/apply/(?:jobs/details/)?([A-Za-z0-9]{10})\b", r.text))) if r else -1))
        print("JAZZ", e, out)
    return []
def fetch_jobs(t, o=0): return boards.result([])
