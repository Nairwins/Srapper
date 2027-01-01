"""Merge open company lists into data/. Rerunnable: running it twice changes nothing.

python tools/import_lists.py EXT_DIR DATA_DIR OUTPUT_DIR
  EXT_DIR     folder with clones named owner__repo (see THIRD_PARTY_NOTICES.md); a missing one is skipped
  OUTPUT_DIR  chunk_*.json.gz of the last run: companies that already produced jobs are always kept

Entries are compared without case, the first spelling wins: our own list, then a list
that saw jobs on the board. "slug|eu" is a board in Lever's EU region; an entry
with a dot is a career site on the company's own domain (Teamtailor, Recruitee). Teamtailor and
HRMOS slugs that say nothing carry the name: "careers.acme.com|Acme", "1218800560317673472|Acme".
Breezy and SmartRecruiters get no new companies: their robots.txt closes them to us.
"""
import collections
import csv
import glob
import gzip
import json
import os
import re
import sys
from urllib.parse import unquote, urlparse

PLAIN = ["ashby", "greenhouse", "lever", "bamboohr", "personio", "recruitee", "workable", "teamtailor",
         "rippling", "breezy", "pinpoint", "join", "jazzhr", "jobvite", "hrmos"]
GUESSED = {"teamtailor", "rippling", "breezy", "pinpoint", "smartrecruiters"}  # unconfirmed entries are dropped
CLOSED = {"smartrecruiters", "breezy"}  # robots.txt disallows everything: add nothing
SUBDOMAIN = {"bamboohr", "personio", "recruitee", "teamtailor", "breezy", "pinpoint", "jazzhr"}  # no case
OWN_DOMAIN = {"teamtailor", "recruitee"}
LINKS = {  # Teamtailor and Pinpoint jobs can be on the company's own domain
    "teamtailor": re.compile(r"/jobs/\d+-[^/]+$"), "pinpoint": re.compile(r"/postings/[0-9a-f-]{36}"),
    "rippling": re.compile(r"//ats\.rippling\.com/"), "breezy": re.compile(r"\.breezy\.hr/"),
    "smartrecruiters": re.compile(r"//jobs\.smartrecruiters\.com/")}
FILES = {"join_com": "join"}
# words that only a vendor's trial or a developer's board has
DEMO = re.compile(r"(^|[-_.])(demo\d*|sandbox\d*|staging|dummy|testaccount|testcompany|testorg|qatest|testtest)([-_.]|$)"
                  r"|^test(ing)?[-_]?\d*$|[-_]test\d*$|^test[-_]|(demo|sandbox)(account|company|board|org)|^(example|acme)$", re.I)


def norm(platform, entry):
    """What makes two entries the same board."""
    slug = entry.partition("|")[0] if platform in ("teamtailor", "hrmos") else entry
    return unquote(slug).strip().lower()


def entry_of(platform, slug, url=""):
    """Our entry for one row of a list, or None."""
    slug = slug.strip()
    where = urlparse(url if "://" in url else slug if "://" in slug else "")
    host = (where.hostname or "").lower()
    if platform in OWN_DOMAIN and host and not host.endswith((".teamtailor.com", ".recruitee.com")):
        return host
    if "://" in slug:
        slug = where.path.strip("/").split("/")[0] if platform == "lever" else host.split(".")[0]
    if platform in SUBDOMAIN:
        slug = slug.split(".jobs.personio.")[0].lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9_-]*", slug):
            return None
    if platform == "lever" and host == "jobs.eu.lever.co":
        slug += "|eu"
    if not slug or re.search(r"[/?#\s]", slug):
        return None
    return slug


def workday_entry(tenant, wd, site):
    if tenant and re.fullmatch(r"wd\d+", wd) and site and not re.search(r"[|/\s]", site):
        return f"{tenant.lower()}|{wd}|{site}"


def outside(ext):
    """{platform: [(entry, company name)]}, the lists that count open jobs first."""
    found = collections.defaultdict(list)

    def add(platform, slug, url="", name=""):
        platform = FILES.get(platform, platform)
        if platform == "workday":
            host, _, path = url.partition("://")[2].partition("/")
            parts = [p for p in path.split("/") if p and not re.fullmatch(r"[a-z]{2}-[A-Z]{2}", p)]
            entry = workday_entry(host.split(".")[0], (host.split(".") + [""])[1], parts[0] if parts else "")
        else:
            entry = entry_of(platform, slug, url)
            name = " ".join(name.replace("|", " ").split())
            if entry and name and (platform == "teamtailor" and "." in entry or platform == "hrmos" and entry.isdigit()):
                entry += f"|{name}"
        if entry:
            found[platform].append((entry, name))

    for path in sorted(glob.glob(f"{ext}/ankit67776__JustJob/companies/*.tsv")):
        platform = os.path.basename(path)[:-4]
        for line in open(path, encoding="utf-8"):
            if line.startswith("#") or not line.strip():
                continue
            slug, name = (line.rstrip("\n").split("\t") + [""])[:2]
            if platform == "workday":
                entry = workday_entry(*(slug.split("/") + ["", ""])[:3])
                if entry:
                    found["workday"].append((entry, name))
            else:
                add(platform, slug, name=name)
    for path in glob.glob(f"{ext}/storesignalhq__ats-job-boards/boards.csv"):
        for row in csv.DictReader(open(path, encoding="utf-8")):
            add(row["ats"], row["slug"], row["board_url"] if row["ats"] == "lever" else "", row["company_name"])
    for platform in PLAIN + ["join_com", "paylocity", "workday", "smartrecruiters"]:
        path = f"{ext}/kalil0321__ats-scrapers/ats-companies/{platform}.csv"
        for row in csv.DictReader(open(path, encoding="utf-8")) if os.path.exists(path) else ():
            add(platform, row["slug"], row["url"], row["name"])
    for path in sorted(glob.glob(f"{ext}/ahmed5145__job-scanner/boards/*.ndjson"), reverse=True):
        for line in open(path, encoding="utf-8"):
            row = json.loads(line)
            if row["ats"] == "workday":
                entry = workday_entry(row["wd_tenant"], row["wd_host"].split(".")[-1], row["wd_site"])
                if entry:
                    found["workday"].append((entry, row["company"]))
            else:
                add(row["ats"], row["slug"], name=row["company"])
    return found


def producers(output):
    """{guessed platform: lower case company labels of its jobs in the last run}."""
    seen = collections.defaultdict(set)
    for path in glob.glob(f"{output}/chunk_*.json.gz"):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for job in json.load(f):
                for platform, link in LINKS.items():
                    if link.search(job.get("url") or ""):
                        seen[platform].add((job.get("company") or "").lower())
    return seen


def write(path, entries):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(sorted(entries, key=lambda e: (e.lower(), e)), f, indent=2, ensure_ascii=False)
        f.write("\n")


def workable_first(ext, path, entries, size=1000):
    """The boards that had the most open jobs when the lists were made, most first."""
    jobs = {}
    for name, sep in (("ankit67776__JustJob/companies/workable.tsv", "\t"), ("storesignalhq__ats-job-boards/boards.csv", ",")):
        if not os.path.exists(f"{ext}/{name}"):
            continue
        for row in csv.reader(open(f"{ext}/{name}", encoding="utf-8"), delimiter=sep):
            slug, count = (row[0], row[2]) if sep == "\t" else (row[1], row[3])
            if count.isdigit() and slug in entries and (sep == "\t" or row[0] == "workable"):
                jobs[slug] = max(jobs.get(slug, 0), int(count))
    if jobs:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(sorted(jobs, key=lambda s: (-jobs[s], s))[:size], f, indent=2)
            f.write("\n")
        ranked = sorted(jobs.values(), reverse=True)
        print(f"workable: the first 480 boards had {sum(ranked[:480]):,} of {sum(ranked):,} open jobs")


def paylocity(path, rows):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    known = {g.lower() for g in re.findall(r"board: ([0-9a-fA-F-]{36})", text)}
    before, added = len(known), []
    for guid, name in rows:
        if re.fullmatch(r"[0-9a-fA-F-]{36}", guid) and guid.lower() not in known and not DEMO.search(name.strip()):
            known.add(guid.lower())
            name = " ".join(name.replace('"', "'").split()) or guid
            added.append(f"- company: {json.dumps(name, ensure_ascii=False)}\n  board: {guid.lower()}\n")
    with open(path, "w", encoding="utf-8") as f:
        f.write(text.rstrip("\n") + "\n" + "".join(added))
    print(f"paylocity: {before:,} + {len(added):,} new = {len(known):,}")


def main(ext, data, output):
    found, alive = outside(ext), producers(output)
    for platform in PLAIN + ["workday", "smartrecruiters"]:
        path = f"{data}/{platform}.json"
        with open(path, encoding="utf-8") as f:
            ours = json.load(f)
        confirmed = {norm(platform, e) for e, _ in found[platform]}
        if platform == "workday":  # some lists lower the case of site names: use the spelling with capitals
            cased = {norm(platform, e): e for e, _ in reversed(found[platform]) if e != e.lower()}
            ours = [cased.get(norm(platform, e), e) for e in ours]
            found[platform] = [(cased.get(norm(platform, e), e), name) for e, name in found[platform]]
        kept, dropped, demo = {}, 0, []
        for entry in ours:
            key = norm(platform, entry)
            if platform in GUESSED and key not in confirmed and key not in alive[platform]:
                dropped += 1
            elif DEMO.search(key.split("|")[0]) and key not in alive[platform]:
                demo.append(entry)
            else:
                kept.setdefault(key, entry)
        old = len(kept)
        for entry, _ in found[platform] if platform not in CLOSED else ():
            key = norm(platform, entry)
            if platform == "lever" and f"{key}|eu" in kept:
                continue  # the lists without a region mean this one
            if DEMO.search(key.split("|")[0]):
                demo.append(entry)
            else:
                kept.setdefault(key, entry)
        write(path, kept.values())
        if platform == "workable":
            workable_first(ext, f"{data}/workable_first.json", set(kept.values()))
        print(f"{platform}: {len(ours):,} - {dropped:,} unconfirmed + {len(kept) - old:,} new = {len(kept):,}, "
              f"{len(set(demo))} demo boards dropped")
        if os.environ.get("SHOW_DEMO"):
            print("   ", sorted(set(demo)))
    paylocity(f"{data}/paylocity.yml", found["paylocity"])


if __name__ == "__main__":
    main(*sys.argv[1:4])
