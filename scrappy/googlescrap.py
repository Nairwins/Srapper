import time
import json
import re

import requests

from .codes.date import days_since
from .codes.exp import extract_experience_level
from .codes.remoty import is_remote, set_remote_type
from .codes.keywords import extract as extract_keywords
from .codes.geoloc import extract_locations

NAME = "GOOGLE"
TENANTS_FILE = "data/google.json"
TIME_LIMIT = 2 * 60 * 60  # for the whole company
BASE_URL = "https://www.google.com/about/careers/applications/jobs/results"
HEADERS = {"User-Agent": "Mozilla/5.0"}


def load_tenants(tenants_file=None):
    return [{"key": "google", "label": "google"}]


def _job(title, url, posted, places, remote, text):
    job = {
        "company": "google",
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


def fetch_jobs(tenant_info, offset=0):
    for attempt in range(3):
        try:
            r = requests.get(BASE_URL, params={"page": offset // 20 + 1}, headers=HEADERS, timeout=30)
            r.raise_for_status()
            raw = re.search(r"AF_initDataCallback\(\{key: 'ds:1'.*?data:(.*?), sideChannel", r.text, re.S)
            rows = json.loads(raw.group(1))[0] or []
            jobs = []
            for j in rows:
                places = [x[0] for x in j[9] or []]
                text = " ".join(j[i][1] or "" for i in (10, 3, 4) if j[i])
                jobs.append(_job(j[1], f"{BASE_URL}/{j[0]}", None, places, " ".join(places), text))
            return {"jobs": jobs, "total": None, "error": None,
                    "done": not rows, "next_offset": offset + 20}
        except Exception as e:
            error = str(e)
            time.sleep(2 * (attempt + 1))
    return {"jobs": [], "total": None, "error": error, "done": True, "next_offset": None}
