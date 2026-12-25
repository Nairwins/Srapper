"""Shared helpers for the one-request-per-board scrapers."""
import json
import time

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
    return {"jobs": [], "total": None, "error": str(error), "done": True, "next_offset": None}
