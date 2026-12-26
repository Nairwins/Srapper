import json
import re
import time

from . import boards

NAME = "JOIN"
TENANTS_FILE = "data/join.json"
TIME_LIMIT = 2 * 60 * 60
load_tenants = boards.load_slugs

DATA = re.compile(r'id="island-page-data"[^>]*>(.*?)</script>', re.S)


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    page = offset or 1
    try:
        found = DATA.search(boards.get(f"https://join.com/companies/{token}", page=page).text)
        if not found:
            raise ValueError("not a job board")
        data = json.loads(found.group(1))["pageData"]
        company = data["company"]
        jobs = []
        for item in data["jobs"]["items"]:
            city = item.get("city") or {}
            jobs.append(boards.make_job(
                company.get("name") or token, item.get("title") or "",
                f"https://join.com/companies/{company['domain']}/{item['idParam']}",
                location=boards.join(city.get("cityName"), city.get("countryName")),
                stated={"REMOTE": "remote", "HYBRID": "hybrid"}.get(item.get("workplaceType"))))
        pages = data["jobs"]["pagination"]
        done = page >= pages.get("pageCount", 1)
        return boards.result(jobs, pages.get("total"), done, None if done else page + 1)
    except Exception as e:
        return boards.failed(e)


def add_descriptions(jobs, deadline=None):
    boards.add_descriptions(jobs, deadline or time.monotonic() + TIME_LIMIT, boards.posting_text, NAME)
