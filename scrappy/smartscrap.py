from . import boards

NAME = "SMARTRECRUITERS"
TENANTS_FILE = "data/smartrecruiters.json"
load_tenants = boards.load_slugs
TIME_LIMIT = 2 * 60 * 60  # listing and descriptions together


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
                                  "remote" if place.get("remote") else "hybrid" if place.get("hybrid") else None)
            if place.get("country"):  # a two letter code
                entry = {"country": place["country"].upper()}
                if place.get("city"):
                    entry["city"] = place["city"]
                job["locations"] = [entry]
            jobs.append(job)
        total = data.get("totalFound") or 0
        if not total and not offset:  # unknown companies answer 200 with nothing
            return {**boards.failed("no postings"), "error_type": "not_found"}
        done = not rows or offset + 100 >= total
        return boards.result(jobs, total, done, None if done else offset + 100)
    except Exception as e:
        return boards.failed(e)


def _description(job):
    posting = job["url"].rsplit("/", 1)[1]
    data = boards.get(f"https://api.smartrecruiters.com/v1/companies/{job['company']}/postings/{posting}").json()
    return " ".join(s.get("text") or "" for s in data["jobAd"]["sections"].values()
                    if s.get("title") != "Company Description")


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, _description, NAME)
