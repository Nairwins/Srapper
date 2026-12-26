import re
import time

from . import boards

NAME = "JOBVITE"
TENANTS_FILE = "data/jobvite.json"
TIME_LIMIT = 2 * 60 * 60
load_tenants = boards.load_slugs

ROW = re.compile(r'class="jv-job-list-name">(.*?)</td>(?:\s*<td class="jv-job-list-location">(.*?)</td>)?', re.S)


def fetch_jobs(tenant_info, offset=0):
    token = tenant_info["token"]
    try:
        page = boards.get(f"https://jobs.jobvite.com/{token}/jobs").text
        if "jv-page-jobs" not in page:
            raise ValueError("not a job board")
        jobs = []
        for name, place in ROW.findall(page):
            link = re.search(r'href="(/[^"]+/job/[^"?]+)', name)
            if not link:
                continue
            location = re.sub(r"\s+,", ",", boards.plain(place))
            if re.match(r"\d+ Locations", location):
                location = ""
            jobs.append(boards.make_job(token, boards.plain(name),
                                        f"https://jobs.jobvite.com{link.group(1)}", location=location))
        return boards.result(jobs, len(jobs))
    except Exception as e:
        return boards.failed(e)


def add_descriptions(jobs, deadline=None):
    boards.add_descriptions(jobs, deadline or time.monotonic() + TIME_LIMIT, boards.posting_text, NAME)
