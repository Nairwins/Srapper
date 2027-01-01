"""Saves most description requests: a job with the same link, or the same company and title,
as in the last update takes its keywords from there, and equal jobs of today share one request.

The last update is read from PREVIOUS (the workflow moves output/ there before scraping).
"""
import glob
import gzip
import hashlib
import json
import os
import subprocess
import time

from .codes.keywords import extract as extract_keywords

PREVIOUS = os.environ.get("PREVIOUS_OUTPUT", "previous")
REREAD_DAYS = 14  # each job is read again once in this many days, in case its text changed
TODAY = int(time.time() // 86400)


def _title(job):
    return job["company"], " ".join(job["title"].lower().split())


def _complete(job):
    """The listing gave date and place, so the description page is only needed for keywords."""
    return job.get("date") is not None and bool(job.get("locations"))


def _was_read(old):
    """Keywords that the title alone does not give came from the description."""
    return not set(old.get("keywords") or []) <= set(extract_keywords(old.get("title") or "") or [])


def _age_of_previous():
    """Days since the last update (dedupe.py writes its day; before that, the commit's)."""
    try:
        with open(os.path.join(PREVIOUS, "updated.txt"), encoding="utf-8") as f:
            return max(0, TODAY - int(f.read()))
    except (OSError, ValueError):
        pass
    try:
        seconds = subprocess.run(["git", "log", "-1", "--format=%ct"], capture_output=True, text=True).stdout
        return max(0, TODAY - int(seconds) // 86400)
    except (OSError, ValueError):
        return 1


def _last_update(urls, titles):
    """The jobs of the last update that were read, among these links and (company, title) pairs."""
    by_url, by_title = {}, {}
    for path in sorted(glob.glob(os.path.join(PREVIOUS, "chunk_*.json.gz"))):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for old in json.load(f):
                if not old.get("keywords") or not old.get("title") or not old.get("company"):
                    continue
                title = _title(old)
                if (old.get("url") in urls or title in titles and title not in by_title) and _was_read(old):
                    by_title.setdefault(title, old["keywords"])
                    if old.get("url") in urls:
                        by_url[old["url"]] = old
    return by_url, by_title


def known(jobs, name):
    """Fill what the last update knows. -> (jobs still to read, {job's id: jobs equal to it})"""
    usable = [j for j in jobs if j.get("title") and j.get("company") and j.get("url")]
    rest = [j for j in jobs if not (j.get("title") and j.get("company") and j.get("url"))]
    by_url, by_title = _last_update({j["url"] for j in usable}, {_title(j) for j in usable})
    days = _age_of_previous()

    to_read, leaders, copies, reused = rest, {}, {}, 0
    for job in usable:
        old, title = by_url.get(job["url"]), _title(job)
        keywords = old["keywords"] if old else by_title.get(title)
        if keywords:
            job["keywords"] = list(keywords)
        if old:
            if job.get("date") is None and old.get("date") is not None:
                job["date"] = old["date"] + days if isinstance(old["date"], int) else old["date"]
            if not job.get("locations") and old.get("locations"):
                job["locations"] = old["locations"]
        done = bool(old) or bool(keywords) and _complete(job)
        turn = int(hashlib.md5("|".join(title).encode()).hexdigest(), 16) % REREAD_DAYS
        if done and turn != TODAY % REREAD_DAYS:
            reused += 1
        elif _complete(job) and title in leaders:
            copies.setdefault(id(leaders[title]), []).append(job)
        else:
            if _complete(job):
                leaders[title] = job
            to_read.append(job)
    shared = sum(map(len, copies.values()))
    print(f"{name}: {reused:,} jobs known from the last update, {shared:,} share a description, {len(to_read):,} to read")
    return to_read, copies


def share(to_read, copies):
    """Give the keywords of each job that was read to the jobs equal to it."""
    for job in to_read:
        for other in copies.get(id(job), ()):
            if job.get("keywords"):
                other["keywords"] = list(job["keywords"])
