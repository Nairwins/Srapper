import html
import json
import re
import time

from . import boards

NAME = "YCOMBINATOR"
TENANTS_FILE = "data/ycombinator.json"
TIME_LIMIT = 2 * 60 * 60
load_tenants = boards.load_slugs


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        page = boards.get(f"https://www.ycombinator.com/companies/{token}/jobs").text
        found = re.search(r'data-page="([^"]*)"', page)
        if not found:
            raise ValueError("not a job board")
        jobs = []
        for item in json.loads(html.unescape(found.group(1)))["props"]["jobPostings"]:
            location = item.get("location") or ""
            jobs.append(boards.make_job(
                item.get("companyName") or token, item.get("title") or "",
                f"https://www.ycombinator.com{item['url']}", location=location,
                text=" ".join(item.get("skills") or [])))
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return boards.failed(e)


def add_descriptions(jobs, deadline=None):
    boards.add_descriptions(jobs, deadline or time.monotonic() + TIME_LIMIT, boards.posting_text, NAME)
