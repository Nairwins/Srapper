import time

from . import boards

NAME = "POLYMER"
TENANTS_FILE = "data/polymer.json"
TIME_LIMIT = 2 * 60 * 60
load_tenants = boards.load_slugs


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    page = offset or 1
    try:
        data = boards.get(f"https://api.polymer.co/v1/hire/organizations/{token}/jobs", page=page).json()
        jobs = []
        for item in data["items"]:
            remote = (item.get("remoteness_pretty") or "").lower()
            stated = "hybrid" if "hybrid" in remote else "remote" if remote.startswith(("remote only", "fully")) else None
            jobs.append(boards.make_job(
                item.get("organization_name") or token, (item.get("title") or "").strip(),
                item["job_post_url"], item.get("published_at"),
                boards.join(item.get("city"), item.get("state_region"), item.get("country")), stated))
        meta = data["meta"]
        done = meta.get("is_last", True) or not meta.get("next_page")
        return boards.result(jobs, meta.get("total"), done, None if done else meta["next_page"])
    except Exception as e:
        return boards.failed(e)


def add_descriptions(jobs, deadline=None):
    boards.add_descriptions(jobs, deadline or time.monotonic() + TIME_LIMIT, _description, NAME)


def _description(job):
    org, job_id = job["url"].rstrip("/").split("/")[-2:]
    return boards.get(f"https://api.polymer.co/v1/hire/organizations/{org}/jobs/{job_id}").json()["description"]
