from . import boards
from .codes.date import days_since

NAME = "RIPPLING"
TENANTS_FILE = "data/rippling.json"
load_tenants = boards.load_slugs
TIME_LIMIT = 2 * 60 * 60  # listing and descriptions together


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        rows = boards.get(f"https://api.rippling.com/platform/api/ats/v1/board/{token}/jobs").json()
        # a job is listed once per location: join them into one
        found = {}
        for j in rows:
            job = found.setdefault(j["url"], (j["name"], []))
            label = (j.get("workLocation") or {}).get("label")
            if label:
                job[1].append(label)
        jobs = [boards.make_job(token, name, url, location="; ".join(places))
                for url, (name, places) in found.items()]
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return boards.failed_strict(e)


def _description(job):
    posting = job["url"].rstrip("/").rsplit("/", 1)[1]
    url = f"https://api.rippling.com/platform/api/ats/v1/board/{job['company']}/jobs/{posting}"
    data = boards.get(url).json()
    job["date"] = days_since(data.get("createdOn"))  # the list has no date
    text = data["description"]
    return text.get("role") or "" if isinstance(text, dict) else text


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, _description, NAME)
