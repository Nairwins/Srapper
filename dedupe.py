"""Removes repeated jobs from output/chunk_*.json.gz.

A job is a repeat when another has the same link, or the same company, title and
locations (letter case and extra spaces aside). The newest copy is kept. Jobs
with no location are only compared by link: they may be in different places.

    python dedupe.py [output_dir]
"""
import glob
import gzip
import json
import os
import re
import sys

CHUNK_JOB_CAP = 50_000


def _text(value):
    return " ".join(str(value or "").split()).casefold()


def _age(job):
    """Days since posted; "30+" counts as 30, unknown as oldest."""
    found = re.match(r"\d+", str(job.get("date")))
    return int(found.group()) if found else float("inf")


def _key(job):
    company, title = _text(job.get("company")), _text(job.get("title"))
    places = sorted({(_text(p.get("country")), _text(p.get("city"))) for p in job.get("locations") or []})
    if company and title and places:
        return company, title, tuple(places)
    return None


def dedupe(jobs):
    """The jobs without repeats, in their original order."""
    kept, urls, keys = set(), set(), set()
    for index in sorted(range(len(jobs)), key=lambda i: _age(jobs[i])):
        url, key = jobs[index].get("url"), _key(jobs[index])
        if (url and url in urls) or (key and key in keys):
            continue
        urls.add(url)
        keys.add(key)
        kept.add(index)
    return [job for index, job in enumerate(jobs) if index in kept]


def main(output_dir="output"):
    paths = sorted(glob.glob(os.path.join(output_dir, "chunk_*.json.gz")))
    jobs = []
    for path in paths:
        with gzip.open(path, "rt", encoding="utf-8") as f:
            jobs.extend(json.load(f))
    if not jobs:
        print("No jobs to check.")
        return

    unique = dedupe(jobs)
    for path in paths:
        os.remove(path)
    for number, start in enumerate(range(0, len(unique), CHUNK_JOB_CAP), 1):
        path = os.path.join(output_dir, f"chunk_{number:04d}.json.gz")
        with gzip.open(path, "wt", encoding="utf-8") as f:
            json.dump(unique[start:start + CHUNK_JOB_CAP], f, ensure_ascii=False, separators=(",", ":"))
    print(f"{len(jobs):,} jobs -> {len(unique):,} ({len(jobs) - len(unique):,} repeats removed)")


if __name__ == "__main__":
    main(*sys.argv[1:])
