import re
import time

from . import boards

NAME = "HRMOS"
TENANTS_FILE = "data/hrmos.json"
TIME_LIMIT = 2 * 60 * 60
load_tenants = boards.load_slugs


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    page_number = offset or 1
    try:
        page = boards.get(f"https://hrmos.co/pages/{token}/jobs", page=page_number).text
        if "jsi-joblist" not in page:
            raise ValueError("not a job board")
        jobs = []
        for card in page.split("jsc-joblist-cassette\">")[1:]:
            link = re.search(r'href="(https://hrmos\.co/pages/[^"]+/jobs/[^"]+)"', card)
            title = re.search(r"<h2>(.*?)</h2>", card, re.S)
            if not link or not title:
                continue
            place = re.search(r'sg-tag-location">(.*?)</li>', card, re.S)
            location = boards.join(boards.plain(place.group(1)), "Japan") if place else ""
            jobs.append(boards.make_job(token, boards.plain(title.group(1)), link.group(1), location=location))
        done = f"?page={page_number + 1}\"" not in page
        return boards.result(jobs, None, done, None if done else page_number + 1)
    except Exception as e:
        return boards.failed(e)


def add_descriptions(jobs, deadline=None):
    boards.add_descriptions(jobs, deadline or time.monotonic() + TIME_LIMIT, boards.posting_text, NAME)
