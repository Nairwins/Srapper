from . import boards

NAME = "JOBSCORE"
TENANTS_FILE = "data/jobscore.json"  # "slug|Company"
load_tenants = boards.load_ids


def fetch_jobs(tenant_info, offset=0):
    slug, = tenant_info["token"]
    try:
        jobs = []
        for row in boards.get(f"https://careers.jobscore.com/jobs/{slug}/feed.json").json()["jobs"]:
            stated = (row.get("remote") or "").split("|")[0].strip().lower()
            place = {k: row[k] for k in ("country", "state", "city") if row.get(k)}
            job = boards.make_job(
                tenant_info["label"], " ".join(row["title"].split()), row["detail_url"].split("?")[0],
                row.get("opened_date") or row.get("created_on"), row.get("location") or "",
                "hybrid" if "hybrid" in stated else "remote" if stated == "yes" or "remote" in stated else None,
                boards.plain(row.get("description")))
            if place:
                job["locations"] = [place]
            jobs.append(job)
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return boards.failed(e)
