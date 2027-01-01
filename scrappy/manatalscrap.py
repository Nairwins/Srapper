import time

import requests

from . import boards, named, net

NAME = "MANATAL"
TENANTS_FILE = "data/manatal.json"  # "slug|Company"
WORKERS = 1
net.RATE["careers-page.com"] = 1  # answers 403 for a while when asked faster
MAX_PAGES = 40  # 800 jobs: at one request a second a few agencies would eat the whole run
load_tenants = boards.load_named


def _get(url, **params):
    """Its 403 is a rate limit: wait until it is over, a few times at most."""
    for pause in (60, 120, 240, 0):
        try:
            return boards.get(url, **params)
        except requests.HTTPError as e:
            if e.response.status_code != 403 or not pause:
                raise
            time.sleep(pause)


def fetch_jobs(tenant_info, offset=0):
    token, page = tenant_info["token"], offset or 1
    try:
        data = _get(f"https://www.careers-page.com/api/v1.0/c/{token}/jobs/", page_size=20, page=page).json()
        jobs = []
        for j in data["results"]:
            job = boards.make_job(tenant_info["label"], j["position_name"].strip(),
                                  f"https://www.careers-page.com/{token}/job/{j['hash']}",
                                  text=boards.plain(j.get("description")))
            if any(j.get(k) for k in ("city", "state", "country")):
                named.set_places(job, [(j.get("city"), j.get("state"), j.get("country"))])
            else:
                named.set_places(job, [(j.get("location_display"), None, None)])
            jobs.append(job)
        done = not data.get("next") or page >= MAX_PAGES
        return boards.result(jobs, data.get("count"), done, None if done else page + 1)
    except Exception as e:
        return named.failed(e, offset)
