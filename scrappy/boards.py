"""Shared helpers for the one-request-per-board scrapers."""
import html
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor

import requests

from .codes.date import days_since
from .codes.exp import extract_experience_level
from .codes.remoty import is_remote, set_remote_type
from .codes.keywords import extract as extract_keywords
from .codes.geoloc import extract_locations

HEADERS = {"User-Agent": "Mozilla/5.0"}


def load_slugs(path):
    """A JSON list of board slugs."""
    with open(path, "r", encoding="utf-8") as f:
        return [{"key": s, "label": s, "token": s} for s in json.load(f)]


def get(url, **params):
    """GET with retries for rate limits and server errors."""
    for attempt in range(3):
        try:
            r = requests.get(url, params=params or None, headers=HEADERS, timeout=30)
            if r.status_code != 429 and r.status_code < 500:
                r.raise_for_status()
                return r
        except (requests.ConnectionError, requests.Timeout):
            pass
        time.sleep(3 * (attempt + 1))
    raise RuntimeError("no answer after 3 tries")


def make_job(company, title, url, posted=None, location="", stated=None, text=""):
    job = {
        "company": company,
        "title": title,
        "url": url,
        "date": days_since(posted),
        "seniority": extract_experience_level(title),
        "remote": is_remote(location, title),
    }
    set_remote_type(job, stated, location, title)
    locations = extract_locations([location]) if location else []
    if locations:
        job["locations"] = locations
    keywords = extract_keywords(f"{title} {text}")  # the text itself is not saved
    if keywords:
        job["keywords"] = keywords
    return job


def join(*parts):
    return ", ".join(p for p in parts if p)


def result(jobs, total=None, done=True, next_offset=None):
    return {"jobs": jobs, "total": total, "error": None, "done": done, "next_offset": next_offset}


def failed(error):
    """error_type "not_found" is what the health check removes: a 404, or an answer
    that is not a job board. Blocking and network trouble are kept."""
    gone = isinstance(error, (ValueError, KeyError, TypeError, AttributeError, SyntaxError))
    if isinstance(error, requests.HTTPError):
        gone = error.response is not None and error.response.status_code == 404
    return {"jobs": [], "total": None, "error": str(error), "done": True, "next_offset": None,
            "error_type": "not_found" if gone else "other"}


# ------------------------------------------------------------
# descriptions: one request per job, after every job is listed
# ------------------------------------------------------------

LD_JSON = re.compile(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', re.S)


def page_description(url):
    """The description in a job page's JobPosting block."""
    for block in LD_JSON.findall(get(url).text):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("@type") == "JobPosting":
            return data.get("description") or ""
    raise ValueError("no description on the page")


def add_descriptions(jobs, deadline, fetch_text, name, workers=20):
    """Add keywords from fetch_text(job), newest first, until the deadline.
    Stops too when 200 jobs in a row fail (blocked, or the site changed)."""
    def age(job):
        date = job.get("date")
        return 10_000 if date is None else date

    def one(job):
        try:
            text = fetch_text(job)
        except Exception:
            return False
        keywords = extract_keywords(f"{job.get('title') or ''} {text}")  # the text itself is not saved
        if keywords:
            job["keywords"] = keywords
        return True

    ordered = sorted(jobs, key=age)
    done = read = failures = 0
    with ThreadPoolExecutor(workers) as pool:
        while done < len(ordered) and time.monotonic() < deadline and failures < 200:
            batch = ordered[done:done + workers]
            for ok in pool.map(one, batch):
                read += ok
                failures = 0 if ok else failures + 1
            done += len(batch)
            if done % 1000 == 0:
                print(f"{name} descriptions: {done:,}/{len(ordered):,}")
    print(f"{name}: read {read:,} descriptions for {len(ordered):,} jobs")


# ------------------------------------------------------------
# job pages: the JobPosting block also carries the date
# ------------------------------------------------------------

def page_posting(url):
    """A job page's JobPosting block."""
    for block in LD_JSON.findall(get(url).text):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        if isinstance(data, dict) and data.get("@type") == "JobPosting":
            return data
    raise ValueError("no job details on the page")


def posting_text(job):
    """Description of a job, and its date if the listing did not give one."""
    data = page_posting(job["url"])
    if job.get("date") is None and data.get("datePosted"):
        job["date"] = days_since(data["datePosted"])
    return html.unescape(data.get("description") or "")


def plain(fragment):
    """An HTML fragment as one line of text."""
    return " ".join(html.unescape(re.sub(r"<[^>]+>", " ", fragment or "")).split())
