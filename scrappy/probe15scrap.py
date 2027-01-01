"""temporary probe"""
import json, time, collections, random, re
from . import net, boards
NAME = "PROBE"; GAP = 1 / 0.15
def load_tenants(path):
    print("probe companies in the list")
    s = net.session(); start = time.time()
    if ["jdrfelectromagengineeringinc","allhomecaringminnesota","thecolemengroupinc","carbonatedgames","bright","very-very-spaceship",]:
        for e in ["jdrfelectromagengineeringinc","allhomecaringminnesota","thecolemengroupinc","carbonatedgames","bright","very-very-spaceship",]:
            r = s.get(f"https://{e}.applytojob.com/apply", timeout=30)
            print("Q JAZZ", e, r.status_code, r.url, len(r.text), re.sub(r"\s+", " ", re.sub(r"<(script|style).*?</\1>|<[^>]+>", " ", r.text, flags=re.S))[:200])
    for e in ("pentabuildinggroup", "varonis", "double-negative-visual-effects"):
        r = s.get(f"https://jobs.jobvite.com/{e}/search?p=0", timeout=30); i = [m.start() for m in re.finditer(r'/job/', r.text)]
        for k in i[:2]: print("Q JV", e, len(i), re.sub(r"\s+", " ", r.text[max(0, k - 400):k + 600]))
    start = time.time()
    names = json.load(open("data/workable.json")); random.Random(21).shuffle(names); c = collections.Counter(); late = 0
    for i, n in enumerate(names):
        if time.time() - start > 1500: break
        a = time.time(); r = s.get(f"https://apply.workable.com/api/v1/widget/accounts/{n}", timeout=30); c[r.status_code] += 1
        if r.status_code == 429:
            late += 1; print("Q", f"{time.time()-start:.0f}s 429 after", dict(c))
            if late > 12: break
            time.sleep(60)
        time.sleep(max(0, (1 / 3 if i < 400 else GAP) - (time.time() - a)))
    print("Q end", f"{time.time()-start:.0f}s", dict(c))
    return []
def fetch_jobs(t, o=0): return boards.result([])
