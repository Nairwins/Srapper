import re
import time

from . import boards

NAME = "JOBVITE"
TENANTS_FILE = "data/jobvite.json"
TIME_LIMIT = 2 * 60 * 60
load_tenants = boards.load_slugs

ROW = re.compile(r'class="jv-job-list-name">(.*?)</td>(?:\s*<td class="jv-job-list-location">(.*?)</td>)?', re.S)
# newer designs: the link is around the name and the place
ITEM = re.compile(r'(<a href="/[^"]+/job/[^>]+>)(?:(?!</a>).)*?jv-job-list-name">(.*?)</div>((?:(?!</a>).)*)</a>', re.S)

LINK = re.compile(r'(<a\b[^>]*href="/[^"]+/job/(\w+)[^>]*>(?:\s|<(?!/a>)[^>]*>)*[^<]+)', re.S)  # up to the first text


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
        rows = ROW.findall(page) or [(link + name, place.rsplit("<span", 1)[-1].partition(">")[2])
                                     for link, name, place in ITEM.findall(page)]
        known = set(re.findall(r'/job/(\w+)', " ".join(name for name, _ in rows)))
        rows += [(link, "") for link, job in LINK.findall(page) if job not in known]  # any other design
        for name, place in rows:
            link = re.search(r'href="(/[^"]+/job/[^"?]+)', name)
            if not link:
                continue
            location = re.sub(r"\s+,", ",", boards.plain(place))
            if re.match(r"\d+ Locations", location):
                location = ""
            jobs.append(boards.make_job(token, boards.plain(name),
                                        f"https://jobs.jobvite.com{link.group(1)}", location=location))
        shown = re.search(r"jv-pagination-text[^>]*>\s*\d+\s*-\s*(\d+)\s+of\s+(\d+)", page)
        last, total = map(int, shown.groups()) if shown else (len(jobs), len(jobs))
        if total and not jobs:
            raise RuntimeError("unknown page design")
        done = last >= total
        return boards.result(jobs, total, done, None if done else number + 1)
    except Exception as e:
        return boards.failed_strict(e)


def add_descriptions(jobs, deadline=None):
    boards.add_descriptions(jobs, deadline or time.monotonic() + TIME_LIMIT, boards.posting_text, NAME)
