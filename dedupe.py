"""Removes repeated jobs from output/chunk_*.json.gz.

A job is a repeat when another has the same link, or the same company, title and
locations (letter case and extra spaces aside). The newest copy is kept. Jobs
with no location are only compared by link: they may be in different places.
Jobs without any keyword get those of their title; without one there either they are left out.
Then writes the API's search index (jobindex.py) next to the chunks.

    python dedupe.py [output_dir]
"""
import glob
import gzip
import json
import os
import re
import sys
import time
from functools import lru_cache

from jobindex import build, write_chunk
from scrappy.codes.keywords import extract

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


def _record(job):
    """(age, link, key): all that is needed to find repeats; hashed, so millions of jobs fit in memory"""
    url, key = job.get("url"), _key(job)
    return _age(job), hash(url) if url else None, hash(key) if key else None


_title_keywords = lru_cache(maxsize=500_000)(lambda title: tuple(extract(title)))


def _has_keywords(job):
    """False for a job without keywords in its description and title."""
    if not job.get("keywords"):
        job["keywords"] = list(_title_keywords(job.get("title") or ""))
    return bool(job["keywords"])


def _unique(records):
    """The indexes to keep, newest copy first."""
    kept, urls, keys = set(), {None}, {None}
    for index in sorted((i for i, r in enumerate(records) if r), key=lambda i: records[i][0]):
        _, url, key = records[index]
        if (url is not None and url in urls) or (key is not None and key in keys):
            continue
        urls.add(url)
        keys.add(key)
        kept.add(index)
    return kept


def dedupe(jobs):
    """The jobs without repeats, in their original order."""
    kept = _unique([_record(job) for job in jobs])
    return [job for index, job in enumerate(jobs) if index in kept]


def _read(path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        return json.load(f)


def main(output_dir="output"):
    paths = sorted(glob.glob(os.path.join(output_dir, "chunk_*.json.gz")))
    records = []
    for path in paths:
        records.extend(_record(job) if _has_keywords(job) else None for job in _read(path))
    if not records:
        print("No jobs to check.")
        return

    kept = _unique(records)
    total, bare = len(records), records.count(None)
    del records

    new, pending, index = {}, [], 0  # new: {path: where its blocks start}

    def write(jobs):
        path = os.path.join(output_dir, f"chunk_{len(new) + 1:04d}.json.gz")
        new[path] = write_chunk(path + ".new", jobs)  # its name may belong to a chunk not read yet

    for path in paths:
        for job in _read(path):
            if index in kept and _has_keywords(job):
                pending.append(job)
            index += 1
        while len(pending) >= CHUNK_JOB_CAP:
            write(pending[:CHUNK_JOB_CAP])
            del pending[:CHUNK_JOB_CAP]
    if pending:
        write(pending)
    for path in paths:
        os.remove(path)
    for path in new:
        os.replace(path + ".new", path)
    print(f"{total:,} jobs -> {len(kept):,} ({total - len(kept) - bare:,} repeats and {bare:,} without keywords removed)")

    build(output_dir, new)
    with open(os.path.join(output_dir, "updated.txt"), "w", encoding="utf-8") as f:
        f.write(str(int(time.time() // 86400)))  # the "date" of a job counts back from this day
    size = sum(map(os.path.getsize, glob.glob(os.path.join(output_dir, "*"))))
    print(f"Search index written; {output_dir}/ is {size / 1e6:,.0f} MB")


if __name__ == "__main__":
    main(*sys.argv[1:])
