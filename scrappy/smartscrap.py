from . import boards

NAME = "SMARTRECRUITERS"
TENANTS_FILE = "data/smartrecruiters.json"
load_tenants = boards.load_slugs


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        data = boards.get(f"https://api.smartrecruiters.com/v1/companies/{token}/postings",
                          limit=100, offset=offset).json()
        rows = data.get("content") or []
        jobs = []
        for j in rows:
            place = j.get("location") or {}
            job = boards.make_job(token, j["name"], f"https://jobs.smartrecruiters.com/{token}/{j['id']}",
                                  j.get("releasedDate"), boards.join(place.get("city"), place.get("region")),
                                  "remote" if place.get("remote") else None)
            if place.get("country"):  # a two letter code
                entry = {"country": place["country"].upper()}
                if place.get("city"):
                    entry["city"] = place["city"]
                job["locations"] = [entry]
            jobs.append(job)
        total = data.get("totalFound") or 0
        done = not rows or offset + 100 >= total
        return boards.result(jobs, total, done, None if done else offset + 100)
    except Exception as e:
        return boards.failed(e)
