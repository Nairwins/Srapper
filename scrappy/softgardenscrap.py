import html
import re

import requests

from . import boards, named

NAME = "SOFTGARDEN"
TENANTS_FILE = "data/softgarden.json"  # "tenant|Company", or "tenant.softgarden.io|Company" for the older boards
TIME_LIMIT = 2 * 60 * 60
load_tenants = boards.load_named
GONE = ("No such client for domain", "Cannot read properties of null (reading 'companyId')")


def _feed(tenant, company):
    try:
        data = boards.get(f"https://{tenant}.career.softgarden.de/jobs.feed.json").json()
    except requests.HTTPError as e:
        if e.response.status_code == 400 and any(m in e.response.text for m in GONE):
            raise boards.Gone("no such career site")
        raise
    for row in data["dataFeedElement"]:
        j = row["item"]
        job = boards.make_job(company, " ".join(j["title"].split()), re.split("[?#]", j.get("url") or j["@id"])[0],
                              j.get("datePosted"),
                              "", "remote" if "TELECOMMUTE" in str(j.get("jobLocationType")) else None,
                              boards.plain(html.unescape(j.get("description") or "")))
        named.set_places(job, named.posting_places(j))
        yield job


def _board(host, company):
    page = boards.get(f"https://{host}/vacancies").text
    if "complete_job_id_list" not in page:
        raise RuntimeError("not a job list")
    for card in re.split(r'<div[^>]*class="matchElement[^"]*"[^>]*id="job_id_', page)[1:]:
        title = re.search(r"<a\b[^>]*>(.*?)</a>", card, re.S)
        places = re.findall(r'location-view-item[^>]*>(.*?)</span>', card, re.S)
        job = boards.make_job(company, boards.plain(title.group(1)), f"https://{host}/job/{re.match(r'[0-9]+', card)[0]}")
        named.set_places(job, [(boards.plain(p).strip(" ,"), None, None) for p in places])
        yield job


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        jobs = list((_board if "." in token else _feed)(token, tenant_info["label"]))
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return named.failed(e, offset)


def add_descriptions(jobs, deadline):
    # the feed has the text; the older boards have it, the date and the country on the job page
    boards.add_descriptions([j for j in jobs if ".softgarden.io/" in j["url"]], deadline, named.from_posting, NAME)
