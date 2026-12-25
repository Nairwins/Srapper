import json
import time
from datetime import datetime

import requests

from .codes.date import days_since
from .codes.exp import extract_experience_level
from .codes.remoty import is_remote, set_remote_type
from .codes.keywords import extract as extract_keywords
from .codes.geoloc import extract_locations

NAME = "AMAZON"
TENANTS_FILE = "data/amazon.json"
TIME_LIMIT = 2 * 60 * 60  # for the whole company
SEARCH_URL = "https://www.amazon.jobs/en/search.json"
HEADERS = {"User-Agent": "Mozilla/5.0"}


def load_tenants(tenants_file=None):
    # one search stops at 10000 jobs, so each category is scraped on its own
    try:
        r = requests.get(SEARCH_URL, params={"result_limit": 1, "facets[]": "category"},
                         headers=HEADERS, timeout=30)
        r.raise_for_status()
        names = [name for group in r.json()["facets"].values() for item in group for name in item]
    except Exception as e:
        print(f"Amazon categories failed: {e}")
        return []
    return [{"key": name, "label": "amazon", "site": name} for name in names]


def _job(title, url, posted, places, remote, text):
    job = {
        "company": "amazon",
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
            params = {"offset": offset, "result_limit": 100, "sort": "recent",
                      "category[]": tenant_info["site"]}
            r = requests.get(SEARCH_URL, params=params, headers=HEADERS, timeout=30)
            r.raise_for_status()
            data = r.json()
            rows = data.get("jobs") or []
            jobs = []
            for j in rows:
                posted = j.get("posted_date")
                if posted:
                    posted = datetime.strptime(" ".join(posted.split()), "%B %d, %Y").date().isoformat()
                places = [json.loads(x) for x in j.get("locations") or []]
                remote = "remote" if places and all(x.get("type") == "VIRTUAL" for x in places) else ""
                # cut the legal text that is on every job
                text = " ".join((j.get(k) or "").split("Amazon is an equal opportunity")[0] for k in
                                ("description", "basic_qualifications", "preferred_qualifications"))
                job = _job(j["title"], "https://www.amazon.jobs" + j["job_path"], posted, [], remote, text)
                found = [{k: v for k, v in (("country", x.get("countryIso2a")), ("city", x.get("city"))) if v}
                         for x in places]
                found = [x for i, x in enumerate(found) if x and x not in found[:i]]
                if found:
                    job["locations"] = found
                jobs.append(job)
            next_offset = offset + 100  # Amazon refuses offsets from 10000
            return {"jobs": jobs, "total": data.get("hits"), "error": None,
                    "done": len(rows) < 100 or next_offset >= 10000, "next_offset": next_offset}
        except Exception as e:
            error = str(e)
            time.sleep(2 * (attempt + 1))
    return {"jobs": [], "total": None, "error": error, "done": True, "next_offset": None}
