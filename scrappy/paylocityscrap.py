import json
import re

from . import boards

NAME = "PAYLOCITY"
TENANTS_FILE = "data/paylocity.yml"
BASE_URL = "https://recruiting.paylocity.com/Recruiting/Jobs"
TIME_LIMIT = 4 * 60 * 60  # listing and descriptions together
ENTRY = re.compile(r"^- company: (.+?)\n\s+board: ([0-9a-fA-F-]{36})", re.M)


def load_tenants(tenants_file=None):
    with open(tenants_file or TENANTS_FILE, "r", encoding="utf-8") as f:
        entries = ENTRY.findall(f.read())
    tenants = []
    for company, board in entries:
        company = company.strip().strip('"')
        label = re.sub(r"[^\w .&'-]+", "_", company)[:80]  # used in a file name
        tenants.append({"key": board, "label": label, "company": company, "site": board})
    return tenants


def fetch_jobs(tenant_info, offset=0):
    try:
        answer = boards.get(f"{BASE_URL}/All/{tenant_info['key']}")
        if "JobNotFound" in answer.url:
            raise boards.Gone("not a job board")
        page = answer.text
        start = re.search(r"window\.pageData\s*=\s*", page)
        rows = json.JSONDecoder().raw_decode(page, start.end())[0]["Jobs"]
        jobs = []
        for j in rows:
            place = j.get("JobLocation") or {}
            location = boards.join(place.get("City"), place.get("State"), place.get("Country")) or j.get("LocationName") or ""
            jobs.append(boards.make_job(
                tenant_info["company"], j["JobTitle"], f"{BASE_URL}/Details/{j['JobId']}",
                j.get("PublishedDate"), location, "remote" if j.get("IsRemote") else None,
                j.get("Description") or ""))
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return boards.failed_strict(e)


def _description(job):
    return boards.page_description(job["url"])


def add_descriptions(jobs, deadline):
    boards.add_descriptions(jobs, deadline, _description, NAME)
