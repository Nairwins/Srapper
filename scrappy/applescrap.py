import time
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache


import requests

from .codes.date import days_since
from .codes.exp import extract_experience_level
from .codes.remoty import is_remote, set_remote_type
from .codes.keywords import extract as extract_keywords
from .codes.geoloc import extract_locations

NAME = "APPLE"
TENANTS_FILE = "data/apple.json"
TIME_LIMIT = 2 * 60 * 60  # for the whole company
BASE_URL = "https://jobs.apple.com"


def load_tenants(tenants_file=None):
    return [{"key": "apple", "label": "apple"}]


def _job(title, url, posted, places, remote, text):
    job = {
        "company": "apple",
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
def _session():
    s = requests.Session()
    s.headers["User-Agent"] = "Mozilla/5.0"
    r = s.get(f"{BASE_URL}/api/v1/CSRFToken", timeout=30)
    s.headers["x-apple-csrf-token"] = r.headers["x-apple-csrf-token"]
    return s


def _detail(row):
    job_id = row["positionId"]
    try:
        d = _session().get(f"{BASE_URL}/api/v1/jobDetails/{job_id}", timeout=30).json()["res"]
    except Exception:
        return None
    places = [", ".join(dict.fromkeys(filter(None, [x.get("name"), x.get("countryName")])))
              for x in row.get("locations") or []]
    text = " ".join(d.get(k) or "" for k in ("jobSummary", "description", "responsibilities",
                                             "minimumQualifications", "preferredQualifications"))
    return _job(row["postingTitle"], f"{BASE_URL}/en-us/details/{job_id}",
                row.get("postDateInGMT"), places, " ".join(places), text)


def fetch_jobs(tenant_info, offset=0):
    for attempt in range(3):
        try:
            body = {"query": "", "filters": {}, "page": offset // 20 + 1, "locale": "en-us", "sort": "newest",
                    "format": {"longDate": "MMMM D, YYYY", "mediumDate": "MMM D, YYYY"}}
            r = _session().post(f"{BASE_URL}/api/v1/search", json=body, timeout=30)
            r.raise_for_status()
            res = r.json()["res"]
            rows = res["searchResults"]
            with ThreadPoolExecutor(5) as pool:
                jobs = [j for j in pool.map(_detail, rows) if j]
            return {"jobs": jobs, "total": res.get("totalRecords"), "error": None,
                    "done": not rows, "next_offset": offset + 20}
        except Exception as e:
            error = str(e)
            time.sleep(2 * (attempt + 1))
    return {"jobs": [], "total": None, "error": error, "done": True, "next_offset": None}
