import json
import re

from . import boards, named

NAME = "GUPY"
TENANTS_FILE = "data/gupy.json"  # "subdomain|Company"
TIME_LIMIT = 4 * 60 * 60
load_tenants = boards.load_named
DATA = re.compile(r'<script[^>]*id="__NEXT_DATA__"[^>]*>(.*?)</script>', re.S)


def _props(url):
    found = DATA.search(boards.get(url).text)
    if not found:
        raise RuntimeError("no data on the page")
    return json.loads(found.group(1))["props"]["pageProps"]


def fetch_jobs(tenant_info, offset=0):
    site = f"https://{tenant_info['token']}.gupy.io"
    try:
        jobs = {}
        for j in _props(site + "/")["jobs"]:  # the whole board
            place = j.get("workplace") or {}
            address = place.get("address") or {}
            job = boards.make_job(tenant_info["label"], j.get("title") or j["name"], f"{site}/jobs/{j['id']}",
                                  j.get("publishedAt"), "", place.get("workplaceType"))
            country = address.get("country") or ("Brasil" if address.get("state") else None)
            named.set_places(job, [(address.get("city"), address.get("state"), country)])
            jobs[job["url"]] = job
        return boards.result(list(jobs.values()), len(jobs))
    except Exception as e:
        return named.failed(e, offset)


def _description(job):
    data = _props(job["url"])["job"]
    if job.get("date") is None:
        job["date"] = boards.days_since(data.get("publishedAt"))
    return " ".join(boards.plain(data.get(k)) for k in
                    ("description", "responsibilities", "prerequisites", "relevantExperiences"))


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, _description, NAME)
