import re

from . import boards

NAME = "CLEARCOMPANY"
TENANTS_FILE = "data/clearcompany.json"
load_tenants = boards.load_named
SITE_ID = re.compile(r"""data-site-id\s*=\s*["']([0-9a-f-]{36})["']""", re.I)
PAGE = 100
SEEN = {}  # job id -> the site that listed it first: a group's site repeats its brands' jobs


def fetch_jobs(tenant_info, offset=0):
    home = f"https://apply.clearcompany.com/{tenant_info['token']}"
    try:
        if "site_id" not in tenant_info:
            found = SITE_ID.search(boards.get(home).text)
            if not found:
                raise RuntimeError("the page names no job list")
            tenant_info["site_id"] = found.group(1)
        data = boards.get(f"https://careers-api.clearcompany.com/v1/{tenant_info['site_id']}",
                          pageIndex=offset // PAGE, pageSize=PAGE).json()
        rows, total = data["results"], int(data["totalCount"])
        jobs = []
        for j in rows:
            if SEEN.setdefault(j["id"], tenant_info["token"]) != tenant_info["token"]:
                continue
            places = j.get("locations") or []
            job = boards.make_job(tenant_info["label"], boards.plain(j["positionTitle"]), f"{home}?jobId={j['id']}",
                                  j.get("postedDate"), j.get("location") or "",
                                  "remote" if any(p.get("isRemote") for p in places) else None,
                                  boards.plain(j.get("description")))
            entries = [{k: p[f] for k, f in (("country", "country"), ("city", "city"), ("state", "subdivision"))
                        if p.get(f)} for p in places]
            if any(entries):
                job["locations"] = [e for e in entries if e]
            jobs.append(job)
        done = len(rows) < PAGE or offset + PAGE >= total
        return boards.result(jobs, total, done, None if done else offset + PAGE)
    except Exception as e:
        return boards.failed_strict(e)
