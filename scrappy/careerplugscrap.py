import json
import re
from datetime import datetime

from . import boards, net
from .codes.geoiso import CANADA, US

NAME = "CAREERPLUG"
TENANTS_FILE = "data/careerplug.json"
load_tenants = boards.load_named
ONLY_JOB = re.compile(r"/jobs/(\d+)/?$")
ROW = re.compile(r'<a[^>]*href="/jobs/(\d+)"[^>]*>')
TITLE = re.compile(r'class="name"[^>]*>(.*?)</span>', re.S)
CELL = r'class="%s\b[^"]*"[^>]*>(.*?)</div>'
PLACE = re.compile(r"([A-Z]{2})-(.+?)\s*(?:-\s*(?:\d{5}(?:-\d{4})?|[A-Z]\d[A-Z] ?\d[A-Z]\d).*)?$")
HEADLINE = re.compile(r'<h1[^>]*\bheadline\b[^>]*>(.*?)</h1>', re.S)
NEXT = re.compile(r'<a[^>]*\bnext_page\b')
SEEN = {}  # job id -> the site that listed it first: a brand's site repeats its franchisees' jobs


def _cell(row, name):
    found = re.search(CELL % name, row, re.S)
    if not found:
        return ""
    return boards.plain(re.sub(r"<span[^>]*job-row-title.*?</span>", "", found.group(1), flags=re.S))


def _postings(page):
    """{job id: JobPosting} the page carries for search engines."""
    found = {}
    for block in boards.LD_JSON.findall(page):
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            continue
        items = [e.get("item") or {} for e in data.get("itemListElement") or []] if isinstance(data, dict) else []
        for item in items + [data]:
            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                found[str((item.get("identifier") or {}).get("value"))] = item
    return found


def _job(tenant_info, number, title, place, posted, posting):
    address = (posting.get("jobLocation") or {}).get("address") or {}
    state, city = address.get("addressRegion"), address.get("addressLocality")
    match = PLACE.match(place)
    if match and not city:
        state, city = match.groups()
    job = boards.make_job(
        tenant_info["label"], title, f"https://{tenant_info['token']}.careerplug.com/jobs/{number}",
        posting.get("datePosted") or posted, place or boards.join(city, state),
        text=boards.plain(posting.get("description")))
    country = address.get("addressCountry") or ("US" if state in US else "CA" if state in CANADA else None)
    if country:
        job["locations"] = [{"country": country, **({"city": city.strip()} if city else {})}]
    return job


def _listed_date(text):
    try:
        return datetime.strptime(text, "%m-%d-%y").isoformat()
    except ValueError:
        return None


def fetch_jobs(tenant_info, offset=0):
    site = f"https://{tenant_info['token']}.careerplug.com"
    number = offset or 1
    try:
        answer = net.get(f"{site}/jobs", params={"page": number} if number > 1 else None, allow_redirects=False)
        if answer.is_redirect:
            target = answer.headers["Location"]
            only = ONLY_JOB.search(target)
            if not only:  # an unknown account goes to the platform's own front page
                raise (boards.Gone if "//app.careerplug.com" in target else RuntimeError)(f"sent to {target}")
            page = net.get(f"{site}/jobs/{only.group(1)}").text  # a list of one job is that job's page
            headline = HEADLINE.search(page)
            if SEEN.setdefault(only.group(1), tenant_info["token"]) != tenant_info["token"]:
                return boards.result([])
            posting = _postings(page).get(only.group(1)) or {}
            title = boards.plain(posting.get("title") or (headline and headline.group(1)))
            if not title:
                raise RuntimeError("no job details on the page")
            return boards.result([_job(tenant_info, only.group(1), title, _cell(page, "job-location"), None, posting)], 1)
        page = answer.text
        table = page.find('id="job_table"')
        if table < 0:
            if 'id="job_filters"' in page:  # nothing open
                return boards.result([])
            raise RuntimeError("no job list on the page")
        postings, jobs = _postings(page), {}
        parts = ROW.split(page[table:])
        for job_id, row in zip(parts[1::2], parts[2::2]):
            title = TITLE.search(row)
            if title and SEEN.setdefault(job_id, tenant_info["token"]) == tenant_info["token"]:
                jobs.setdefault(job_id, _job(
                    tenant_info, job_id, boards.plain(title.group(1)), _cell(row, "job-location"),
                    _listed_date(_cell(row, "job-post-date")), postings.get(job_id) or {}))
        more = bool(parts[1:] and NEXT.search(page))
        return boards.result(list(jobs.values()), None, not more, number + 1 if more else None)
    except Exception as e:
        return boards.failed_strict(e)
