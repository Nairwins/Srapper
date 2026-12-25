from . import boards

NAME = "PINPOINT"
TENANTS_FILE = "data/pinpoint.json"
load_tenants = boards.load_slugs


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        jobs = []
        for j in boards.get(f"https://{token}.pinpointhq.com/postings.json").json()["data"]:
            place = j.get("location") or {}
            text = " ".join(j.get(k) or "" for k in
                            ("description", "key_responsibilities", "skills_knowledge_expertise"))
            jobs.append(boards.make_job(
                token, j["title"], j["url"], None,
                boards.join(place.get("city"), place.get("province")) or place.get("name") or "",
                j.get("workplace_type"), text))
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return boards.failed(e)
