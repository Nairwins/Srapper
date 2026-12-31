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
    number = offset or 0
    try:
        # /jobs cuts long categories short, the search lists everything
        answer = boards.get(f"https://jobs.jobvite.com/{token}/search", p=number)
        page = answer.text
        if "//jobs.jobvite.com/" not in answer.url:  # a closed board leads to a help page or the new site
            raise boards.Gone("not a job board")
        if "jv-page-body" not in page:
            raise RuntimeError("unknown page")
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
        shown = re.search(r"jv-pagination-text[^>]*>\s*\d+\s*-\s*(\d+)\s+of\s+(\d+)", page)
        last, total = map(int, shown.groups()) if shown else (0, len(jobs))
        done = not jobs or last >= total
        return boards.result(jobs, total, done, None if done else number + 1)
    except Exception as e:
        return boards.failed_strict(e)


def add_descriptions(jobs, deadline=None):
    boards.add_descriptions(jobs, deadline or time.monotonic() + TIME_LIMIT, boards.posting_text, NAME)
