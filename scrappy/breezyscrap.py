from . import boards

NAME = "BREEZY"
TENANTS_FILE = "data/breezy.json"
load_tenants = boards.load_slugs


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        jobs = []
        for j in boards.get(f"https://{token}.breezy.hr/json").json():
            place = j.get("location") or {}
            jobs.append(boards.make_job(
                token, j["name"], j["url"], j.get("published_date"), place.get("name") or "",
                "remote" if place.get("is_remote") else None))
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return boards.failed(e)
