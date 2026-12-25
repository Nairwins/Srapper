from . import boards

NAME = "RIPPLING"
TENANTS_FILE = "data/rippling.json"
load_tenants = boards.load_slugs


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        rows = boards.get(f"https://api.rippling.com/platform/api/ats/v1/board/{token}/jobs").json()
        jobs = [boards.make_job(token, j["name"], j["url"],
                                location=(j.get("workLocation") or {}).get("label") or "")
                for j in rows]
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return boards.failed(e)
