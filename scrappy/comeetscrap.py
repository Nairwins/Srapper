"""Comeet career pages: every job, with its text, is data in the page."""
import json
import re

from . import boards, net

NAME = "COMEET"
TENANTS_FILE = "data/comeet.json"  # "company|uid|Company"
load_tenants = boards.load_ids
DATA = re.compile(r"\bCOMPANY_POSITIONS_DATA\s*=\s*")


def fetch_jobs(tenant_info, offset=0):
    company, uid = tenant_info["token"]
    try:
        answer = net.get(f"https://www.comeet.com/jobs/{company}/{uid}", allow_redirects=False)
        if answer.is_redirect:  # an unknown company goes to the home page
            raise ValueError("no such company")
        start = DATA.search(answer.text)
        if not start:
            raise RuntimeError("no job data on the page")
        rows, _ = json.JSONDecoder().raw_decode(answer.text, start.end())
        jobs = {}
        for row in rows:
            url = row.get("url_comeet_hosted_page") or row.get("url_active_page")
            if row.get("is_internal") or not url or not row.get("name"):
                continue
            place = row.get("location") or {}
            entry = {k: place[k] for k in ("country", "city") if place.get(k)}
            if url in jobs:  # one job in several places
                jobs[url].setdefault("locations", []).append(entry)
                continue
            text = " ".join(boards.plain(d.get("value")) for d in
                            (row.get("custom_fields") or {}).get("details") or [] if isinstance(d.get("value"), str))
            job = boards.make_job(tenant_info["label"], " ".join(row["name"].split()), url, row.get("time_updated"),
                                  place.get("name") or "",
                                  row.get("workplace_type") or ("remote" if place.get("is_remote") else None), text)
            if entry:
                job["locations"] = [entry]
            jobs[url] = job
        return boards.result(list(jobs.values()), len(jobs))
    except Exception as e:
        return boards.failed(e)
