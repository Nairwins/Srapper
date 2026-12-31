"""temporary probe"""
import json, time, collections, random
from . import net, boards
from .workascrap import TENANTS_FILE
NAME = "PROBE"
def load_tenants(path):
    print("probe companies in the list")
    names = json.load(open(TENANTS_FILE)); random.Random(9).shuffle(names)
    names = iter(names); s = net.session(); start = time.time(); say = lambda *a: print("Q", f"{time.time()-start:.0f}s", *a)
    def ask():
        try: return s.get("https://apply.workable.com/api/v1/widget/accounts/%s" % next(names), timeout=30)
        except Exception as e: return None
    for phase, gap in (("3/s", .33), ("1/s", 1), ("1/s", 1), ("0.5/s", 2)):
        c = collections.Counter(); t = time.time()
        while time.time() - start < 1560:
            a = time.time(); r = ask(); c[r.status_code if r is not None else "err"] += 1
            if r is not None and r.status_code == 429:
                say(phase, dict(c), f"in {time.time()-t:.0f}s, 429:", {k: v for k, v in r.headers.items() if k.lower() not in ("set-cookie", "content-security-policy", "permissions-policy", "report-to", "nel")}, r.text[:200]); break
            time.sleep(max(0, gap - (time.time() - a)))
        else: say(phase, dict(c), f"in {time.time()-t:.0f}s, still fine"); break
        t = time.time()
        while time.time() - start < 1560:
            time.sleep(20); r = ask()
            if r is not None and r.status_code != 429: say("answers again after", f"{time.time()-t:.0f}s"); break
    return []
def fetch_jobs(t, o=0): return boards.result([])
