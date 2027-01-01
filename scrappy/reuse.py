"""Saves most description requests: a job with the same link as in the last update takes its
keywords from there. So does one with the same company and title, but only when both were posted
within SAME_DAYS of each other (or both are "30+"): otherwise it may be another role with other
requirements. Equal jobs of today share one request by the same rule.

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
SAME_DAYS = 2
TODAY = int(time.time() // 86400)


def _title(job):
    return job["company"], " ".join(job["title"].lower().split())


def _posted(job, today):
    """Day number a job was posted, "30+", or None when unknown."""
    date = job.get("date")
    return today - date if isinstance(date, int) else date


def _same_time(a, b):
    if isinstance(a, int) and isinstance(b, int):
        return abs(a - b) <= SAME_DAYS
    return a is not None and a == b  # both "30+"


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


def _last_update(urls, titles, day):
    """The jobs of the last update that were read: {link: job}, {(company, title): [(posted, keywords)]}"""
    by_url, by_title = {}, {}
    for path in sorted(glob.glob(os.path.join(PREVIOUS, "chunk_*.json.gz"))):
        with gzip.open(path, "rt", encoding="utf-8") as f:
            for old in json.load(f):
                if not old.get("keywords") or not old.get("title") or not old.get("company"):
                    continue
                title = _title(old)
                if (old.get("url") in urls or title in titles) and _was_read(old):
                    by_title.setdefault(title, []).append((_posted(old, day), old["keywords"]))
                    if old.get("url") in urls:
                        by_url[old["url"]] = old
    return by_url, by_title


def known(jobs, name):
    """Fill what the last update knows. -> (jobs still to read, {job's id: jobs equal to it})"""
    usable = [j for j in jobs if j.get("title") and j.get("company") and j.get("url")]
    rest = [j for j in jobs if not (j.get("title") and j.get("company") and j.get("url"))]
    days = _age_of_previous()
    by_url, by_title = _last_update({j["url"] for j in usable}, {_title(j) for j in usable}, TODAY - days)

    to_read, leaders, copies, reused = rest, {}, {}, 0
    for job in usable:
        old, title, posted = by_url.get(job["url"]), _title(job), _posted(job, TODAY)
        keywords = old["keywords"] if old else next(
            (words for day, words in by_title.get(title, ()) if _same_time(day, posted)), None)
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
            continue
        leader = _complete(job) and next(
            (first for day, first in leaders.get(title, ()) if _same_time(day, posted)), None)
        if leader:
            copies.setdefault(id(leader), []).append(job)
        else:
            if _complete(job):
                leaders.setdefault(title, []).append((posted, job))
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
