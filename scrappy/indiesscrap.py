"""Work With Indies is one job board for many studios, not one board per company."""
import re
import time

from . import boards

NAME = "WORKWITHINDIES"
TENANTS_FILE = "data/workwithindies.json"
TIME_LIMIT = 2 * 60 * 60
load_tenants = boards.load_slugs

CARD = re.compile(r'<a [^>]*href="(/careers/[^"]+)" class="job-card w-inline-block">(.*?)class="job-link-mobile"', re.S)


def fetch_jobs(tenant_info, offset=0):
    try:
        cards = CARD.findall(boards.get("https://www.workwithindies.com/").text)
        if not cards:  # one board only: an empty page means it changed, not that it is gone
            raise RuntimeError("no job cards on the page")
        jobs = []
        for path, card in cards:
            bold = [boards.plain(t) for t in re.findall(r'class="job-card-text bold">(.*?)</div>', card, re.S)]
            title = re.search(r'class="text-block-28">(.*?)</div>', card, re.S)
            if len(bold) < 2 or not title:
                continue
            anywhere = bold[-1].lower() == "anywhere"
            jobs.append(boards.make_job(
                bold[0], boards.plain(title.group(1)), f"https://www.workwithindies.com{path}",
                location="" if anywhere else bold[-1], stated="remote" if anywhere else None))
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return boards.failed(e)


def add_descriptions(jobs, deadline=None):
    boards.add_descriptions(jobs, deadline or time.monotonic() + TIME_LIMIT, boards.posting_text, NAME)
