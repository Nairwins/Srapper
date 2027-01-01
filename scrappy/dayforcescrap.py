"""Dayforce career sites: the search of the site, 25 jobs a page, once per language of the site."""
import threading

import requests

from . import boards, net

NAME = "DAYFORCE"
TENANTS_FILE = "data/dayforce.json"  # "tenant|board|Company"
load_tenants = boards.load_ids
SITE = "https://jobs.dayforcehcm.com"
MAX_PAGES = 400
_local = threading.local()


def _search(tenant, board, language, start):
    """The anti-forgery token goes with the cookie of this thread's session."""
    body = {"clientNamespace": tenant, "jobBoardCode": board, "cultureCode": language, "paginationStart": start}
    for fresh in (False, True):
        if fresh or not hasattr(_local, "token"):
            _local.token = net.get(f"{SITE}/api/auth/csrf").json()["csrfToken"]
        try:
            return net.post(f"{SITE}/api/geo/{tenant}/jobposting/search", json=body,
                            headers={"X-CSRF-TOKEN": _local.token}).json()
        except requests.HTTPError as e:
            if fresh or e.response.status_code == 404:
                raise


def _job(tenant_info, language, row):
    tenant, board = tenant_info["token"]
    places = [{k: v for k, v in (("country", p.get("isoCountryCode")), ("state", p.get("stateCode")),
                                 ("city", p.get("cityName"))) if v}
              for p in row.get("postingLocations") or []]
    job = boards.make_job(
        tenant_info["label"], row["jobTitle"].strip(),
        f"{SITE}/{language}/{tenant}/{board}/jobs/{row['jobPostingId']}", row.get("postingStartTimestampUTC"),
        "; ".join(p.get("city") or "" for p in places), "remote" if row.get("hasVirtualLocation") else None,
        boards.plain(row.get("jobDescription")))
    if any(places):
        job["locations"] = [p for p in places if p]
    return job


def fetch_jobs(tenant_info, offset=0):
    tenant, board = tenant_info["token"]
    try:
        context = net.get(f"{SITE}/api/geo/{tenant}/sitecontext/{tenant}/{board}/en-US").json()
        languages = sorted(context["isoCultureCodes"], key=lambda c: (c != "en-US", not c.startswith("en")))
        jobs, total = {}, 0  # a job written in several languages is kept once, in English first
        for language in languages:
            start = 0
            for _ in range(MAX_PAGES):
                data = _search(tenant, board, language, start)
                rows = data["jobPostings"]
                for row in rows:
                    if row["jobPostingId"] not in jobs and (row.get("jobTitle") or "").strip():
                        jobs[row["jobPostingId"]] = _job(tenant_info, language, row)
                start += len(rows)
                if not rows or start >= data["maxCount"]:
                    break
            total = max(total, start)
        return boards.result(list(jobs.values()), max(total, len(jobs)))
    except Exception as e:
        return boards.failed(e)
