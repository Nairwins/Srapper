"""Standalone check of the new job boards. Needs only Python 3.
Run it from the repo folder:   python beta_test.py
Add --all to also guess from the big unclassified list (much slower).
It writes beta_results/ (report, raw samples, working slugs) and beta_results.zip."""
import json
import re
import shutil
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

OUT = Path("beta_results")
PER_PLATFORM = 40  # Paylocity boards to try
URLS = {
    "smartrecruiters": "https://api.smartrecruiters.com/v1/companies/{}/postings?limit=10",
    "teamtailor": "https://{}.teamtailor.com/jobs.rss",
    "rippling": "https://api.rippling.com/platform/api/ats/v1/board/{}/jobs",
    "breezy": "https://{}.breezy.hr/json",
    "pinpoint": "https://{}.pinpointhq.com/postings.json",
    "paylocity": "https://recruiting.paylocity.com/Recruiting/Jobs/All/{}",
}


def rows_of(name, body):
    """The job list in a response, raising if the shape is not the expected one."""
    if name == "teamtailor":
        return re.findall(r"<item>.*?</item>", body, re.S)
    if name == "paylocity":
        start = re.search(r"window\.pageData\s*=\s*", body)
        return json.JSONDecoder().raw_decode(body, start.end())[0]["Jobs"]
    data = json.loads(body)
    if name == "smartrecruiters":
        return data["content"]
    if name == "pinpoint":
        return data["data"]
    if not isinstance(data, list):
        raise ValueError("not a list")
    return data


def check(name, slug):
    try:
        req = urllib.request.Request(URLS[name].format(slug), headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as r:
            body = r.read().decode("utf-8", "replace")
        rows = rows_of(name, body)
        return name, slug, len(rows), body if rows else "", ""
    except Exception as e:
        return name, slug, 0, "", f"{type(e).__name__}: {e}"[:120]


def candidates():
    """Guess slugs from the company names already in the repo."""
    names = set()
    for path in Path("atses").glob("*.json"):
        if path.stem == "unclassified" and "--all" not in sys.argv:
            continue
        names.update(x for x in json.loads(path.read_text(encoding="utf-8")) if isinstance(x, str))
    slugs = set()
    for n in names:
        words = re.findall(r"[a-z0-9]+", n.lower())
        if words:
            slugs.update({"".join(words), "-".join(words)})
    return sorted(slugs)


def main():
    if not Path("atses").is_dir():
        raise SystemExit("Run this from the Srapper repo folder.")
    OUT.mkdir(exist_ok=True)
    text = Path("data/paylocity.yml").read_text(encoding="utf-8")
    guids = re.findall(r"board: ([0-9a-fA-F-]{36})", text)
    slugs = candidates()
    # one listed company first, as a quick look at whether each platform answers at all
    jobs = [("paylocity", g) for g in guids[::max(1, len(guids) // PER_PLATFORM)][:PER_PLATFORM]]
    jobs += [(name, s) for s in slugs for name in URLS if name != "paylocity"]
    print(f"{len(jobs):,} requests, this takes a while...")

    found, errors, total = {}, {}, {}
    with ThreadPoolExecutor(8) as pool:
        for i, (name, slug, count, body, error) in enumerate(pool.map(lambda j: check(*j), jobs), 1):
            if count:
                found.setdefault(name, []).append(slug)
                total[name] = total.get(name, 0) + count
                if len(found[name]) <= 3:
                    (OUT / f"sample_{name}_{len(found[name])}.txt").write_text(body[:200_000], encoding="utf-8")
            elif error:
                kind = error.split(" (")[0]
                errors.setdefault(name, {}).setdefault(kind, 0)
                errors[name][kind] += 1
            if i % 500 == 0:
                print(f"{i:,}/{len(jobs):,}")

    lines = []
    for name in URLS:
        top = sorted(errors.get(name, {}).items(), key=lambda x: -x[1])[:4]
        lines.append(f"{name}: {len(found.get(name, []))} boards with jobs, {total.get(name, 0)} jobs seen")
        lines += [f"    {count} x {kind}" for kind, count in top]
        if name != "paylocity" and found.get(name):
            (OUT / f"{name}.json").write_text(json.dumps(found[name], indent=1), encoding="utf-8")
    report = "\n".join(lines)
    print(report)
    (OUT / "report.txt").write_text(report, encoding="utf-8")
    shutil.make_archive("beta_results", "zip", OUT)
    print("\nDone. Send me beta_results.zip")


if __name__ == "__main__":
    main()
