import time
import html
import json
import re
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache


import requests

from .codes.date import days_since
from .codes.exp import extract_experience_level
from .codes.remoty import is_remote, set_remote_type
from .codes.keywords import extract as extract_keywords
from .codes.geoloc import extract_locations

NAME = "META"
TENANTS_FILE = "data/meta.json"
SITEMAP = "https://www.metacareers.com/jobsearch/sitemap.xml"


def load_tenants(tenants_file=None):
    return [{"key": "meta", "label": "meta"}]


def _job(title, url, posted, places, remote, text):
    job = {
        "company": "meta",
        "title": title,
        "url": url,
        "date": days_since(posted),
        "seniority": extract_experience_level(title),
        "remote": is_remote(remote, title),
    }
    set_remote_type(job, None, remote, title)
    locations = extract_locations(places)
    if locations:
        job["locations"] = locations
    keywords = extract_keywords(text)  # the text itself is not saved
    if keywords:
        job["keywords"] = keywords
    return job


@lru_cache(maxsize=1)
def _urls():
    r = requests.get(SITEMAP, headers={"Accept": "application/xml"}, timeout=30)
    r.raise_for_status()
    return [html.unescape(u) for u in re.findall(r"<loc>(.*?)</loc>", r.text)]


def _detail(url):
    try:
        page = requests.get(url, headers={"Accept": "text/html"}, timeout=30).text
        for block in re.findall(r'<script type="application/ld\+json"[^>]*>(.*?)</script>', page, re.S):
            d = json.loads(block)
            if d.get("@type") != "JobPosting":
                continue
            places = d.get("jobLocation") or []
            places = places if isinstance(places, list) else [places]
            places = [p.get("name", "") for p in places]
            remote = "remote" if places and all("remote" in p.lower() for p in places) else ""
            text = " ".join(d.get(k) or "" for k in ("description", "responsibilities", "qualifications"))
            return _job(d["title"], url, d.get("datePosted"), places, remote, text)
    except Exception:
        return None


def fetch_jobs(tenant_info, offset=0):
    for attempt in range(3):
        try:
            urls = _urls()
            with ThreadPoolExecutor(5) as pool:
                jobs = [j for j in pool.map(_detail, urls[offset:offset + 50]) if j]
            return {"jobs": jobs, "total": len(urls), "error": None,
                    "done": offset + 50 >= len(urls), "next_offset": offset + 50}
        except Exception as e:
            error = str(e)
            time.sleep(2 * (attempt + 1))
    return {"jobs": [], "total": None, "error": error, "done": True, "next_offset": None}
