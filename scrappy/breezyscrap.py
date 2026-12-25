import re

from . import boards

NAME = "BREEZY"
TENANTS_FILE = "data/breezy.json"
load_tenants = boards.load_slugs
DESCRIPTION = re.compile(r'<div class="description">(.*?)<div class="apply-container">', re.S)
TIME_LIMIT = 2 * 60 * 60  # listing and descriptions together


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        jobs = []
        for j in boards.get(f"https://{token}.breezy.hr/json").json():
            place = j.get("location") or {}
            job = boards.make_job(
                token, j["name"], j["url"], j.get("published_date"), place.get("name") or "",
                "remote" if place.get("is_remote") else None)
            country = (place.get("country") or {}).get("id")  # a two letter code
            if country:
                entry = {"country": country}
                if place.get("city"):
                    entry["city"] = place["city"]
                job["locations"] = [entry]
            jobs.append(job)
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return boards.failed(e)


def _description(job):
    page = boards.get(job["url"]).text
    return DESCRIPTION.search(page).group(1)


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, _description, NAME)
