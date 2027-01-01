"""Recruiterbox / Trakstar Hire public feed. It gives no dates. The job pages (hire.trakstar.com)
are closed to robots: only linked, never read."""
import requests

from . import boards

NAME = "RECRUITERBOX"
TENANTS_FILE = "data/recruiterbox.json"  # "client|Company"
load_tenants = boards.load_ids


def fetch_jobs(tenant_info, offset=0):
    client, = tenant_info["token"]
    try:
        data = boards.get("https://jsapi.recruiterbox.com/v1/openings",
                          client_name=client, offset=offset, limit=100).json()
        rows = data["objects"]
        jobs = []
        for row in rows:
            place = {k: v.strip() for k, v in (row.get("location") or {}).items()
                     if k in ("city", "state", "country") and v and v.strip()}
            job = boards.make_job(tenant_info["label"], row["title"].strip(), row["hosted_url"], None,
                                  place.get("city") or "", "remote" if row.get("allows_remote") else None,
                                  boards.plain(row.get("description")))
            if place:
                job["locations"] = [place]
            jobs.append(job)
        total = data["meta"]["total"]
        offset += len(rows)
        done = not rows or offset >= total
        return boards.result(jobs, total, done, None if done else offset)
    except requests.HTTPError as e:
        if e.response.status_code == 400 and "Invalid client name" in e.response.text:
            return {**boards.failed(e), "error_type": "not_found"}
        return boards.failed(e)
    except Exception as e:
        return boards.failed(e)
