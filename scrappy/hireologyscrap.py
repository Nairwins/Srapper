from urllib.parse import quote

from . import boards
from .codes.geoiso import CANADA, US

NAME = "HIREOLOGY"
TENANTS_FILE = "data/hireology.json"
load_tenants = boards.load_named
PAGE = 500


def fetch_jobs(tenant_info, offset=0):
    slug = quote(tenant_info["token"], safe="")
    try:
        data = boards.get(f"https://api.hireology.com/v2/public/careers/{slug}",
                          page=offset // PAGE + 1, page_size=PAGE).json()
        rows, total = data["data"], data["count"]
        jobs = []
        for j in rows:
            if (j.get("status") or "").lower() != "open":
                continue
            company = (j.get("organization") or {}).get("name")  # a group's board lists its members' jobs
            job = boards.make_job(
                " ".join((company or tenant_info["label"]).split()), " ".join(j["name"].split()),
                j.get("career_site_url") or f"https://careers.hireology.com/{slug}/{j['id']}/description",
                j.get("created_at"), "", "remote" if j.get("remote") else None,
                boards.plain(j.get("job_description")))
            places = []
            for place in j.get("locations") or []:
                state = (place.get("state") or "").strip().upper()
                entry = {"country": "US" if state in US else "CA" if state in CANADA else None,
                         "city": (place.get("city") or "").strip(), "state": None if state in US or state in CANADA else state}
                entry = {k: v for k, v in entry.items() if v}
                if entry and entry not in places:
                    places.append(entry)
            if places:
                job["locations"] = places
            jobs.append(job)
        done = not rows or offset + PAGE >= total
        return boards.result(jobs, total, done, None if done else offset + PAGE)
    except Exception as e:
        return boards.failed_strict(e)
