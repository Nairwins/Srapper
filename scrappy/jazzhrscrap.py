import re
import time

from . import boards

NAME = "JAZZHR"
TENANTS_FILE = "data/jazzhr.json"
TIME_LIMIT = 4 * 60 * 60
load_tenants = boards.load_slugs

ITEM = re.compile(r"<h3 class=['\"]list-group-item-heading['\"]>(.*?)</h3>(.*?)</li>\s*</ul>", re.S)


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        answer = boards.get(f"https://{token}.applytojob.com/apply")
        page = answer.text
        if ".applytojob.com/" not in answer.url or "account is no longer active" in page:
            raise boards.Gone("not a job board")
        if "resumator" not in page:
            raise RuntimeError("unknown page")
        jobs = []
        for heading, details in ITEM.findall(page):
            link = re.search(r'href="([^"]+/apply/[^"]+)"', heading)
            if not link:
                continue
            place = re.search(r"fa-map-marker['\"]></i>(.*?)</li>", details + "</li>", re.S)
            jobs.append(boards.make_job(token, boards.plain(heading), link.group(1),
                                        location=boards.plain(place.group(1)) if place else ""))
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return boards.failed_strict(e)


def _text(job):
    """Nearly half of the job pages carry a JobPosting block that is not valid JSON: read the page itself."""
    page = boards.get(job["url"]).text
    posted = re.search(r'"datePosted"\s*:\s*"([^"]+)"', page)
    if job.get("date") is None and posted:
        job["date"] = boards.days_since(posted.group(1))
    text = re.search(r'(?:id|class)="job-description"[^>]*>(.*?)(?:<form|id="job-application|<footer|</body)', page, re.S)
    if not text:
        raise ValueError("no description on the page")
    return boards.plain(text.group(1))


def add_descriptions(jobs, deadline=None):
    boards.add_descriptions(jobs, deadline or time.monotonic() + TIME_LIMIT, _text, NAME)
